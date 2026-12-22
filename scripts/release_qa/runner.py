"""Local Blender release smoke tests. Only the worker process has a QA observer."""

import hashlib
import json
import shutil
import sys
import time
import traceback
from dataclasses import asdict
from pathlib import Path

import physbooth
from physbooth import PhysBooth

from .cases import exercise


def write(path, data):
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(data, indent=1, allow_nan=False))
    tmp.replace(path)


def image(obs, d, name):
    import numpy as np

    im = obs.image.convert("RGB")
    im.save(d / (name + ".jpg"), quality=94, subsampling=0)
    p = np.array(im, dtype=float)
    y = p @ [0.2126, 0.7152, 0.0722]
    return dict(
        camera=obs.camera,
        width=im.width,
        height=im.height,
        mean=y.mean(),
        std=y.std(),
        black=(y < 4).mean(),
        white=(y > 251).mean(),
        magenta=((p[:, :, 0] > 180) & (p[:, :, 1] < 45) & (p[:, :, 2] > 170)).mean(),
    )


def launcher(path, blender, *, entry="probe.py"):
    """Replace only the SDK's worker entry point, keeping the Blender CLI and socket."""
    binary = shutil.which(blender)
    if not binary:
        raise FileNotFoundError("Set PHYSBOOTH_BLENDER to the Blender binary")
    worker = str(Path(physbooth.__file__).resolve().with_name("worker.py"))
    probe = str(Path(__file__).resolve().with_name(entry))
    binary = str(Path(binary).resolve())
    path.write_text(f"""#!{sys.executable}
import os,sys
args=sys.argv[1:]
i=args.index('--python')+1
if args[i]!={worker!r}:raise RuntimeError("Unexpected Blender worker")
os.environ["PHYSBOOTH_QA_SDK"]={str(Path(worker).parents[1])!r}
args[i]={probe!r}
os.execv({binary!r},[{binary!r}]+args)
""")
    path.chmod(0o700)


def fingerprint():
    sha = hashlib.sha256()
    for root in (Path(physbooth.__file__).parent, Path(__file__).parent):
        for f in sorted(root.rglob("*")):
            if "scene_audit" in f.parts:
                continue
            if f.suffix in (".py", ".json") and f.name not in (
                "report.py",
                "checks.py",
            ):
                sha.update(str(f.relative_to(root)).encode())
                sha.update(f.read_bytes())
    return sha.hexdigest()


def signature(job, opts):
    src = Path(opts["assets"])
    files = [
        Path(opts["blender"]),
        src / "scenes" / (job.scene + ".blend"),
        src / "human" / "YBot.blend",
    ]
    files.extend(
        src / "scenes" / part / (job.scene + ".json")
        for part in ("collision", "manifests")
    )
    return dict(
        case=asdict(job),
        options=opts,
        assets={
            str(f): [f.stat().st_size, f.stat().st_mtime_ns] if f.exists() else None
            for f in files
        },
    )


def ready(d, sig):
    if d.is_symlink() or not (d / "result.json").is_file():
        raise ValueError(f"Not a QA case directory: {d}")
    res = json.loads((d / "result.json").read_text())
    if res.get("name") != d.name:
        raise ValueError(f"Not a matching QA case: {d}")
    from .cases import Case
    from .checks import inspect_case

    return (
        res.get("signature") == sig
        and res["status"] == "ok"
        and inspect_case(d, Case(**sig["case"]))["status"] in ("pass", "review")
    )


def run(job, out, opts, blender, resume):
    d = out / job.name
    sig = signature(job, opts)
    if d.exists():
        if not resume:
            raise FileExistsError(
                f"{d} exists. Use --resume or a new output directory."
            )
        if ready(d, sig):
            return
        archive = out / "previous"
        archive.mkdir(exist_ok=True)
        d.rename(archive / (d.name + "-" + str(time.time_ns())))
    d.mkdir()
    t = time.monotonic()
    rec = dict(
        **asdict(job), started=time.time(), frames={}, status="running", signature=sig
    )

    def save():
        rec.update(seconds=round(time.monotonic() - t, 2))
        write(d / "result.json", rec)

    def capture(name, obs):
        rec["frames"][name] = image(obs, d, name)
        save()

    print("START", job.name, flush=True)
    save()
    try:
        with PhysBooth(
            scene=job.scene,
            actor="YBot",
            initial_placement="standing",
            equipment=job.kit(),
            task="joint",
            assets=opts["assets"],
            width=opts["width"],
            samples=3,
            final_samples=6,
            preview_preset="draft",
            final_preset="draft",
            device=opts["device"],
            threads=opts["threads"],
            seed=job.seed,
            timeout=360,
            blender=blender,
            work_root=d,
        ) as env:
            try:
                first = env.reset()
                rec.update(
                    reset_s=round(time.monotonic() - t, 2),
                    cap=env.planner.capabilities["camera"],
                    device=env.planner.capabilities["device"],
                )
                capture("reset", first)
                if job.kind == "actions":
                    exercise(env, rec, save, capture)
                capture("shoot", env.planner.shoot())
                rec.update(usage=env.usage, status="ok")
            finally:
                for log in d.glob("physbooth-*/worker.log"):
                    shutil.copy2(log, d / "worker.log")
    except Exception as err:
        rec.update(
            status="error",
            code=getattr(err, "code", type(err).__name__),
            error=traceback.format_exc()[-2000:],
        )
    save()
    print(
        "END", job.name, rec["status"], rec["seconds"], rec.get("code", ""), flush=True
    )
