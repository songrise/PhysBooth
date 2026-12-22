"""One independent, script-disabled Blender process per scene."""

import hashlib
import json
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import physbooth
from physbooth import SceneCatalog, SceneError

from ..runner import write
from .checks import status

HERE = Path(__file__).resolve().parent


def signature(assets, scene, binary):
    root = assets / "scenes"
    blend = root / (scene + ".blend")
    metadata = [
        root / folder / (scene + ".json") for folder in ("collision", "manifests")
    ]
    digest = hashlib.sha256()
    for src in [
        HERE / "probe.py",
        HERE / "checks.py",
        *sorted(Path(physbooth.__file__).parent.rglob("*.py")),
        *metadata,
    ]:
        digest.update(src.name.encode())
        digest.update(src.read_bytes() if src.is_file() else b"-")
    return dict(
        code=digest.hexdigest(), inputs={str(p): stamp(p) for p in (binary, blend)}
    )


def stamp(path):
    if not path.is_file():
        return None
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def read(path, name):
    data = json.loads(path.read_text())
    if data["scene"] != name or data["status"] != status(data["issues"]):
        raise ValueError("Inconsistent scene audit")
    for issue in data["issues"].values():
        if (
            issue["severity"] not in {"info", "review", "error"}
            or not isinstance(issue["examples"], list)
            or type(issue["count"]) is not int
            or issue["count"] < 1
        ):
            raise ValueError("Invalid findings")
    if data["status"] != "fail" or "cameras" in data:
        if not (
            isinstance(data["cameras"], list)
            and data["cameras"]
            and all(row["view"] and row["camera"] for row in data["cameras"])
            and isinstance(data["lighting"], list)
            and all(v["condition"] in ("day", "night") for v in data["lighting"])
            and isinstance(data["geometry"]["counts"], dict)
            and isinstance(data["collections"], list)
            and isinstance(data["dependencies"]["files"], list)
            and data["signature"]["code"]
        ):
            raise ValueError("Incomplete scene audit")
    return data


def failed(name, code, detail):
    return dict(
        scene=name,
        status="fail",
        issues={code: dict(severity="error", count=1, examples=[detail])},
    )


def run_one(dst, name, assets, binary, resume):
    path = dst / (name + ".json")
    start = time.monotonic()
    try:
        SceneCatalog(assets).validate(name)
        sig = signature(assets, name, binary)
        if resume and path.exists():
            try:
                old = read(path, name)
                if (
                    old["status"] != "fail"
                    and old["signature"] == sig
                    and all(stamp(Path(p)) == s for p, s in old["external"].items())
                ):
                    print("CACHED", name, flush=True)
                    return
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
        print("AUDIT", name, flush=True)
        with tempfile.TemporaryDirectory(dir=dst) as scratch:
            result = Path(scratch) / "result.json"
            log = dst / (name + ".log")
            with log.open("w") as f:
                process = subprocess.run(
                    [
                        str(binary),
                        "-b",
                        "--factory-startup",
                        "--disable-autoexec",
                        "-t",
                        "6",
                        "--python-exit-code",
                        "1",
                        "--python",
                        str(HERE / "probe.py"),
                        "--",
                        str(assets),
                        name,
                        str(result),
                    ],
                    cwd=scratch,
                    env=dict(os.environ, TMPDIR=scratch,
                             PHYSBOOTH_QA_SDK=str(Path(physbooth.__file__).resolve().parents[1])),
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    timeout=300,
                )
            if process.returncode or not result.exists():
                raise ValueError(f"Blender exit {process.returncode}, see {log.name}")
            data = json.loads(result.read_text())
            if data["scene"] != name or signature(assets, name, binary) != sig:
                raise ValueError("Inputs changed during probe")
            data["signature"] = sig
            data["external"] = {
                item["path"]: stamp(Path(item["path"]))
                for item in data["dependencies"]["files"]
            }
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        data = failed(
            name, exc.code if isinstance(exc, SceneError) else "probe.failed", str(exc)
        )
    data["seconds"] = round(time.monotonic() - start, 2)
    write(path, data)
    print(data["status"].upper(), name, data["seconds"], flush=True)


def run(out, names, binary, workers, resume):
    dst = out / "scene_audit"
    dst.mkdir(exist_ok=True)
    assets = SceneCatalog().assets.resolve()
    with ThreadPoolExecutor(workers) as pool:
        list(
            pool.map(
                lambda name: run_one(dst, name, assets, Path(binary).resolve(), resume),
                names,
            )
        )
