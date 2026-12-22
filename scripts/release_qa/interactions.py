"""Developer-only real scene interaction sweep. No model requests."""

import argparse
import hashlib
import json
import math
import os
import shutil
import tempfile
import time
import traceback
from pathlib import Path

import physbooth
from physbooth import Equipment, PhysBooth, Recorder, Rokoko, SMPLXPose, SceneCatalog
from .consistency_resources import Monitor
from .release50 import G9, PILOT, combinations
from .runner import image, launcher, write


def jobs():
    for scene, view, condition, default in combinations():
        if default:
            yield dict(
                name="interaction_" + scene,
                kind="interaction",
                scene=scene,
                view=view,
                light=condition,
                actor="YBot",
            )
        else:
            yield dict(
                name=f"view_{scene}_{view}_{condition or 'authored'}",
                kind="view",
                scene=scene,
                view=view,
                light=condition,
                actor="YBot",
            )
    for i, name in enumerate(G9):
        yield dict(
            name="g9_" + name,
            kind="g9",
            scene=name,
            view="default",
            light=SceneCatalog().get(name).default_lighting,
            actor=("ariel_floral_pixie", "renata_cardigan_rosanna")[i % 2],
        )


def stamp(job, binary, device):
    lib = SceneCatalog().assets
    files = [
        binary,
        lib / "human" / (job["actor"] + ".blend"),
        lib / "scenes" / (job["scene"] + ".blend"),
    ]
    files += [
        lib / "scenes" / sub / (job["scene"] + ".json")
        for sub in ("manifests", "collision")
    ]
    if job["kind"] == "g9":
        files += [
            Path(os.environ["PHYSBOOTH_SMPLX_DATA"]) / name
            for name in ("smplx_model_20230302.blend", "smplx_handposes.npz")
        ]
        files += [Path(os.environ["PHYSBOOTH_ROKOKO_ADDON"]) / "__init__.py"]
    here = Path(__file__).parent
    h = hashlib.sha256()
    for f in [
        here / n
        for n in (
            "interactions.py",
            "interaction_probe.py",
            "release50.py",
            "runner.py",
        )
    ] + sorted(Path(physbooth.__file__).parent.rglob("*.py")):
        h.update(f.read_bytes())
    return dict(
        job=job,
        device=device,
        code=h.hexdigest(),
        assets={
            str(f.resolve()): [f.stat().st_size, f.stat().st_mtime_ns]
            if f.exists()
            else None
            for f in files
        },
    )


def apply_g9(job, p, act, frame, rec):
    # The two markers were checked against the actual default camera and seat tops.
    seats = {
        "afterhours_bar": ([0.60, 0.30], 0.776, 0.49),
        "attic_art_studio": ([1 / 3, 0.20], 0.685, 0.75),
    }
    body = [(0.0, 0.0, 0.0)] * 21
    body[15:19] = [
        (0.0, 0.0, -1.42),
        (0.0, 0.0, 1.42),
        (0.0, -0.52, 0.0),
        (0.0, 0.60, 0.0),
    ]
    marker = seats.get(job["scene"])
    if marker:
        uv, z, yaw = marker
        body[0] = body[1] = (-math.pi / 2, 0.0, 0.0)
        body[3] = body[4] = (math.pi / 2, 0.0, 0.0)
        pose = SMPLXPose(
            body_pose=body,
            translation=(0.0, 0.0, z + 0.12),
            global_orient=(0.0, 0.0, yaw),
        )
        act(
            "pose",
            p.actor.set_pose,
            dict(smplx=pose.to_dict(), target_uv=uv),
            support="seated",
        )
    else:
        act("locate", p.actor.set_pose, dict(yaw_deg=-10))
        frame("standing")
        # Reuse measured azimuth only in this host-side deterministic QA fixture.
        yaw = rec["stand_yaw"]
        act(
            "pose",
            p.actor.set_pose,
            SMPLXPose(body_pose=body, global_orient=(0.0, 0.0, yaw)),
            support="standing",
        )
    act("gaze", p.actor.look_at_camera)


def exercise(job, p, frame, rec):
    def act(label, fn, *args, **kw):
        rec["operation"] = label
        result = fn(*args, **kw)
        rec["receipts"][label] = result
        return result

    c = p.camera
    a = p.actor
    l = p.lighting
    if job["kind"] == "g9":
        apply_g9(job, p, act, frame, rec)
    else:
        act(
            "pose",
            a.set_pose,
            {
                "yaw_deg": -12,
                "joints": {
                    "left_shoulder": [0, 0, -65],
                    "right_shoulder": [0, 0, 69],
                    "left_elbow": [-32, 0, 0],
                    "right_elbow": [-22, 0, 0],
                    "head": [0, 0, 5],
                },
            },
        )
    stage = frame("staged")
    checkpoint = p.save_state()
    act("af", c.set_auto_focus, True)
    act("orbit", c.orbit, "right", 6, "head")
    act("truck", c.truck, 0.09)
    act("dolly", c.dolly, 0.12)
    f = stage.camera["focal_length_mm"]
    act("zoom", c.zoom, round(min(f * 1.14, 180), 2))
    act("frame", c.look_at, "head", (0.46, 0.67))
    act("matrix", c.meter_matrix)
    frame("composed")
    act("human", c.meter_human, "head")
    act("spot", c.meter_spot, [0.46, 0.67])
    frame("locked")
    act("reframe", c.look_at, "head", (0.56, 0.63))
    frame("reframed")
    act("unlock", c.set_ae_lock, False)
    act("manual", c.set_mode, "M")
    act("shutter", c.set_shutter_speed, "1/30")
    act("iso", c.set_iso, 400)
    act("aperture", c.set_aperture, 4)
    frame("ambient")
    act(
        "key",
        l.set_light,
        "key",
        light_type="AREA",
        distance=1.25,
        energy=35,
        azimuth=38,
        elevation=23,
        size=0.4,
    )
    act(
        "bounce",
        l.set_reflector,
        "bounce",
        width=0.55,
        height=0.7,
        distance=1.0,
        azimuth=-50,
        elevation=8,
    )
    frame("lit")
    act("power", l.set_light, "key", energy=12)
    frame("dim")
    act("remove_key", l.remove, "key")
    act("remove_bounce", l.remove, "bounce")
    act(
        "front",
        c.set_flash,
        enabled=True,
        sync="front",
        ttl_enabled=False,
        output_level="1/32",
    )
    frame("front")
    act("rear", c.set_flash, sync="rear", ttl_enabled=True)
    act(
        "motion", c.set_exposure_motion, enabled=True, roll_delta_deg=5, zoom_delta_mm=1
    )
    frame("motion")
    frame("repeat")
    rec["operation"] = "restore"
    p.restore_state(checkpoint)
    p.release_state(checkpoint)


def run(job, out, device, binary, resume):
    d = out / job["name"]
    sig = stamp(job, binary, device)
    if d.exists():
        if not resume or d.is_symlink():
            raise FileExistsError(d)
        old = json.loads((d / "result.json").read_text())
        if (
            old["signature"] == sig
            and old["status"] == "ok"
            and all((d / (f + ".jpg")).is_file() for f in old["frames"])
            and (d / "actual.jsonl").exists()
        ):
            return
        (out / "previous").mkdir(exist_ok=True)
        d.rename(out / "previous" / (d.name + "-" + str(time.time_ns())))
    d.mkdir()
    start = time.monotonic()
    rec = dict(
        **job,
        signature=sig,
        frames={},
        receipts={},
        status="running",
        operation="reset",
        started=time.time(),
    )

    def save():
        rec["seconds"] = round(time.monotonic() - start, 3)
        write(d / "result.json", rec)

    print("START", d.name, flush=True)
    save()
    view = job["kind"] == "view"
    g9 = job["kind"] == "g9"
    try:
        with tempfile.TemporaryDirectory(dir=d) as tmp:
            wrapper = Path(tmp) / "blender"
            launcher(wrapper, binary, entry="interaction_probe.py")
            kit = Equipment(
                camera="sony_a7",
                lens="generic_zoom",
                filters="all",
                lights=[
                    dict(id="key", type="area"),
                    dict(id="bounce", type="reflector", size_m=[0.55, 0.7]),
                ],
            )
            with (
                Monitor(d, device) as monitor,
                PhysBooth(
                    scene=job["scene"],
                    actor=job["actor"],
                    equipment=kit,
                    initial_viewport=job["view"],
                    lighting_condition=job["light"],
                    initial_placement="standing" if view else "deferred",
                    retargeter=Rokoko() if g9 else None,
                    device=device,
                    task="joint",
                    seed=617,
                    threads=6,
                    timeout=600,
                    width=768 if g9 else 384,
                    samples=12 if g9 else 3,
                    final_samples=64 if g9 else 6,
                    preview_preset="draft",
                    final_preset="standard" if g9 else "draft",
                    blender=wrapper,
                    work_root=d,
                ) as env,
            ):
                monitor.env = env
                p = env.planner
                writer = env.attach(
                    Recorder(
                        d / "record", images="all", diagnostics=True, profiling=True
                    )
                )

                def frame(name):
                    rec["operation"] = name
                    monitor.step = len(rec["frames"])
                    obs = (
                        env.reset()
                        if name == "reset"
                        else p.shoot()
                        if name == "shoot"
                        else p.observe()
                    )
                    rec["frames"][name] = dict(
                        **image(obs, d, name),
                        elapsed=round(time.monotonic() - start, 3),
                    )
                    if name == "standing":
                        rec["stand_yaw"] = json.loads(
                            (d / "actual.jsonl").read_text().splitlines()[-1]
                        )["yaw"]
                    if name in ("locked", "reframed", "motion"):
                        obs.viewfinder.save(d / (name + "-vf.jpg"), quality=93)
                    save()
                    return obs

                try:
                    frame("reset")
                    if not view:
                        exercise(job, p, frame, rec)
                    frame("shoot")
                    rec["usage"] = env.usage
                finally:
                    for log in d.glob("physbooth-*/worker.log"):
                        shutil.copy2(log, d / "worker.log")
            if writer.error:
                raise writer.error
        if stamp(job, binary, device) != sig:
            raise ValueError("Inputs changed during session")
        rec["status"] = "ok"
    except Exception as exc:
        rec.update(
            status="error",
            error=traceback.format_exc()[-2400:],
            code=getattr(exc, "code", type(exc).__name__),
        )
    save()
    print(
        "END",
        d.name,
        rec["status"],
        rec["seconds"],
        rec["operation"],
        rec.get("code", ""),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--group", choices=["pilot", "interaction", "view", "g9", "all"], default="all"
    )
    parser.add_argument("--scene", action="append")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--device", choices=["gpu", "cpu"], default="gpu")
    args = parser.parse_args()
    binary = Path(
        shutil.which(os.environ.get("PHYSBOOTH_BLENDER", "blender"))
    ).resolve()
    selected = [
        j
        for j in jobs()
        if (
            args.group in ("all", j["kind"])
            or (
                args.group == "pilot"
                and j["scene"] in PILOT
                and j["kind"] == "interaction"
            )
        )
        and (not args.scene or j["scene"] in args.scene)
    ]
    if not selected or set(args.scene or []) - {j["scene"] for j in selected}:
        parser.error("unknown selection")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.group == "pilot":
        selected.sort(key=lambda job: PILOT.index(job["scene"]))
    for job in selected:
        run(job, args.output.resolve(), args.device, binary, args.resume)
    return int(
        any(
            json.loads((args.output / j["name"] / "result.json").read_text())["status"]
            != "ok"
            for j in selected
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
