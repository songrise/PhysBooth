"""Process-local leases for optional native SMPLest-X workers. No ML imports."""

import atexit
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from .profiling import active_stage, span

_lock = threading.RLock()
_workers = {}


def _configuration(device):
    root = (
        Path(os.getenv("PHYSBOOTH_ROOT", Path(__file__).resolve().parents[2]))
        .expanduser()
        .resolve()
    )
    python = (
        Path(os.getenv("PHYSBOOTH_LIFTING_PYTHON", root / ".lifting-env/bin/python"))
        .expanduser()
        .absolute()
    )
    weights = (
        Path(os.getenv("PHYSBOOTH_LIFTING_WEIGHTS", root / "assets/weights"))
        .expanduser()
        .resolve()
    )
    visible = os.getenv("CUDA_VISIBLE_DEVICES")
    index = int(device.split(":")[1])
    if visible is not None:
        devices = visible.split(",")
        if index >= len(devices) or devices[index].strip() in ("", "-1"):
            raise ValueError(f"{device} unavailable under CUDA_VISIBLE_DEVICES")
        gpu = devices[index].strip()
    else:
        gpu = str(index)
    if not (root / "services/lifting/server.py").is_file() or not python.is_file():
        raise RuntimeError(
            "Managed SMPLest-X requires a PhysBooth checkout with scripts/setup_lifting.sh. Set PHYSBOOTH_ROOT and PHYSBOOTH_LIFTING_PYTHON or pass endpoint=."
        )
    return (os.getpid(), root, python, weights, gpu)


class _Worker:
    def __init__(self, key, timeout):
        self.key = key
        self.users = 0
        self.proc = None
        _, root, python, weights, gpu = key
        base = Path(os.getenv("PHYSBOOTH_WORK_ROOT", tempfile.gettempdir())).resolve()
        base.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="physbooth-lift-", dir=base)
        work = Path(self.tmp.name)
        ready = work / "port"
        log = work / "service.log"
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in {
                "PYTHONPATH",
                "PYTHONHOME",
                "OPENAI_API_KEY",
                "OPENAI_BASE_URL",
                "VIRTUAL_ENV",
            }
        }
        env.update(
            CUDA_VISIBLE_DEVICES=gpu,
            PHYSBOOTH_LIFTING_WEIGHTS=str(weights),
            PYTHONNOUSERSITE="1",
            PYTHONDONTWRITEBYTECODE="1",
            TMPDIR=str(work),
            XDG_CACHE_HOME=str(work / "cache"),
            MPLCONFIGDIR=str(work / "mpl"),
            YOLO_CONFIG_DIR=str(work / "yolo"),
            CUDA_CACHE_PATH=str(work / "cuda"),
        )
        env.setdefault("OMP_NUM_THREADS", "3")
        try:
            with log.open("wb") as stream:
                self.proc = subprocess.Popen(
                    [
                        str(python),
                        "-m",
                        "services.lifting.server",
                        "--port",
                        "0",
                        "--ready-file",
                        str(ready),
                    ],
                    cwd=root,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                )
            deadline = time.monotonic() + timeout
            while not ready.is_file():
                if self.proc.poll() is not None or time.monotonic() >= deadline:
                    reason = (
                        "timed out"
                        if self.proc.returncode is None
                        else f"exited ({self.proc.returncode})"
                    )
                    tail = log.read_text(errors="replace")[-1800:]
                    raise RuntimeError(f"Managed SMPLest-X startup {reason}. {tail}")
                time.sleep(0.1)
            self.url = f"http://127.0.0.1:{int(ready.read_text())}"
        except BaseException:
            self.stop()
            raise

    def stop(self):
        if self.proc is not None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.tmp.cleanup()


class Lease:
    """One lease per SDK environment, acquired lazily before its first proposal."""

    def __init__(self, device, timeout):
        self.device = device
        self.timeout = timeout
        self.worker = None

    def url(self):
        with _lock:
            trace = active_stage.get()
            if trace:
                trace.details.setdefault("cold_start", False)
            if self.worker is None:
                key = _configuration(self.device)
                if trace:
                    trace.details["cold_start"] = key not in _workers
                if key not in _workers:
                    with (
                        trace.phase("lifting.startup")
                        if trace
                        else span("lifting.startup")
                    ):
                        _workers[key] = _Worker(key, self.timeout)
                self.worker = _workers[key]
                self.worker.users += 1
            if self.worker.key[0] != os.getpid() or self.worker.proc.poll() is not None:
                raise RuntimeError(
                    "Managed worker unavailable. Close its clients and start a new session."
                )
            return self.worker.url

    def close(self):
        with _lock:
            worker, self.worker = self.worker, None
            if worker is None or worker.key[0] != os.getpid():
                return
            worker.users -= 1
            if worker.users == 0:
                del _workers[worker.key]
                worker.stop()


@atexit.register
def _shutdown():
    for key, worker in list(_workers.items()):
        if key[0] == os.getpid():
            worker.stop()
