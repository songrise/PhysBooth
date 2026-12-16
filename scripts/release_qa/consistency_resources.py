"""Linux QA sampler. Read only the SDK process and its Blender child."""

import json
import os
from pathlib import Path
import subprocess
import threading
import time


def process(pid):
    root = Path("/proc") / str(pid)
    status = {}
    for line in (root / "status").read_text().splitlines():
        key, _, val = line.partition(":")
        if key in ("VmRSS", "VmHWM"):
            status[key] = round(int(val.split()[0]) / 1024, 3)
    fields = (root / "stat").read_text().rsplit(")", 1)[1].split()
    return dict(
        rss_mib=status.get("VmRSS"),
        peak_rss_mib=status.get("VmHWM"),
        fds=len(list((root / "fd").iterdir())),
        threads=int(fields[17]),
        cpu_s=(int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"),
    )


def gpu_mib(pid):
    try:
        rows = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,used_memory",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        ).splitlines()
        match = [
            int(row.split(",")[1])
            for row in rows
            if row.split(",")[0].strip() == str(pid)
        ]
        return sum(match) if match else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def workspace(folder):
    total = log = 0
    for root, _, names in os.walk(folder):
        for name in names:
            try:
                size = (Path(root) / name).lstat().st_blocks * 512
            except FileNotFoundError:
                continue
            if name == "worker.log":
                log += size
            else:
                total += size
    return dict(work_mib=round(total / 2**20, 3), log_mib=round(log / 2**20, 3))


class Monitor:
    def __init__(self, out, device):
        self.out = out
        self.gpu = device == "gpu"
        self.stop = threading.Event()
        self.env = None
        self.step = -1
        self.worker = None
        self.folder = None
        self.thread = threading.Thread(target=self.poll, daemon=True)

    def __enter__(self):
        self.start = time.monotonic()
        self.thread.start()
        return self

    def sample(self, boundary=False):
        proc = self.env._process if self.env else None
        if not proc or proc.poll() is not None or not self.env._temp:
            return None
        self.worker = proc
        self.folder = Path(self.env._temp.name)
        point = dict(
            step=self.step,
            t=round(time.monotonic() - self.start, 3),
            pid=proc.pid,
            sdk=process(os.getpid()),
            blender=process(proc.pid),
            **workspace(self.folder),
        )
        if self.gpu and not boundary:
            point["gpu_mib"] = gpu_mib(proc.pid)
        return point

    def poll(self):
        with (self.out / "samples.jsonl").open("w") as stream:
            while not self.stop.is_set():
                try:
                    point = self.sample()
                    if point:
                        print(json.dumps(point), file=stream, flush=True)
                except OSError:
                    pass  # May race normal worker shutdown.
                self.stop.wait(0.25)

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()
        info = dict(
            worker_exited=self.worker is not None and self.worker.poll() is not None,
            workspace_removed=self.folder is not None and not self.folder.exists(),
        )
        (self.out / "cleanup.json").write_text(json.dumps(info))


def summarize(out, sdk, raw):
    """Separate in-flight samples from post-step readings and kernel high-water marks."""
    boundaries = [row["resources"] for row in sdk]
    with (out / "samples.jsonl").open() as stream:
        sampled = [json.loads(line) for line in stream]
    first, last = boundaries[0], boundaries[-1]
    points = boundaries + sampled

    def stats(values):
        return dict(first=values[0], last=values[-1], peak=max(values))

    result = dict(
        samples=len(sampled),
        elapsed_s=round(last["t"] - first["t"], 3),
        cleanup=json.loads((out / "cleanup.json").read_text()),
    )
    for owner in ("sdk", "blender"):
        rss = stats([p[owner]["rss_mib"] for p in boundaries])
        rss["peak"] = max(
            p[owner]["peak_rss_mib"]
            for p in points
            if p[owner]["peak_rss_mib"] is not None
        )
        result[owner] = dict(
            rss_mib=rss,
            fds=stats([p[owner]["fds"] for p in boundaries]),
            cpu_s=round(last[owner]["cpu_s"] - first[owner]["cpu_s"], 3),
        )
    for key in ("work_mib", "log_mib"):
        result[key] = stats([p[key] for p in boundaries])
        result[key]["peak"] = max(p[key] for p in points)
    gpu = [
        p["gpu_mib"]
        for p in sampled
        if p.get("gpu_mib") is not None
        and first["t"] <= p["t"] < last["t"]
        and p["step"] < last["step"]
    ]
    # The worker can have started tearing down CUDA by the final asynchronous poll.
    # Use complete interior steps for the trend and all samples for the peak.
    all_gpu = [p["gpu_mib"] for p in sampled if p.get("gpu_mib") is not None]
    result["gpu_mib"] = stats(gpu) if gpu else None
    if result["gpu_mib"]:
        result["gpu_mib"]["peak"] = max(all_gpu)
    result["ids"] = {
        k: stats([frame["ids"][k] for frame in raw]) for k in raw[0]["ids"]
    }
    return result
