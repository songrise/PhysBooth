"""Developer-only, one real SDK step and one Blender observation per action."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import traceback

from physbooth import PhysBooth

from .consistency_resources import Monitor
from .runner import fingerprint, launcher, write


def action(name, **params):
    return dict(action=name, params=params)


def pose(yaw=0, bend=0):
    return action(
        "set_pose", pose=dict(yaw_deg=yaw, joints={"left_elbow": [bend, 0, 0]})
    )


def plans(cycles, seed, long):
    """Absolute controls return to their baseline. Relative controls unwind in reverse."""
    rng = random.Random(seed)
    for c in range(1 if long else cycles):
        pairs = []

        def turn(name, axis, opposite, degrees):
            if long and j % 2:
                axis, opposite = opposite, axis
            pairs.append(
                (
                    action(name, direction=axis, degree=degrees),
                    action(name, direction=opposite, degree=degrees),
                )
            )

        for j in range(2 * cycles if long else 1):
            turn("pan", "right", "left", round(rng.uniform(1, 4), 2))
            turn("tilt", "up", "down", round(rng.uniform(0.5, 2), 2))
            turn("roll", "clockwise", "counterclockwise", round(rng.uniform(0.5, 2), 2))
            for verb in ("truck", "dolly") if long else ("truck",):
                d = round(rng.uniform(0.01, 0.045), 4) * (-1 if j % 2 else 1)
                pairs.append((action(verb, distance=d), action(verb, distance=-d)))
        if not long:
            pairs.insert(0, (pose(12 if c % 2 == 0 else -17, -30), pose()))
            pairs.extend(
                [
                    (
                        action("zoom", focal_length=rng.choice([38, 46, 54])),
                        action("zoom", focal_length=42),
                    ),
                    (
                        action("set_iso", iso=rng.choice([200, 800])),
                        action("set_iso", iso=400),
                    ),
                    (
                        action("set_light", device_id="key", energy=60, size=0.6),
                        action("set_light", device_id="key", energy=30, size=0.4),
                    ),
                    (
                        action("control_light_group", brightness_delta_ev=0.5),
                        action("control_light_group", brightness_delta_ev=-0.5),
                    ),
                    (
                        action("set_light", device_id="key", enabled=False),
                        action("set_light", device_id="key", enabled=True),
                    ),
                ]
            )
        yield [a for a, _ in pairs] + [b for _, b in reversed(pairs)]


def collect(out, args):
    binary = out / "blender"
    launcher(binary, args.blender, entry="consistency_probe.py")
    init = [
        action("set_camera_mode", mode="M"),
        action("set_iso", iso=400),
        action("set_shutter_speed", speed="1/60"),
        action("set_aperture", f_stop=4),
        action("zoom", focal_length=42),
        pose(),
        action(
            "set_light",
            device_id="key",
            energy=30,
            size=0.4,
            distance=1.5,
            azimuth=40,
            elevation=20,
        ),
    ]
    with (
        Monitor(out, args.device) as monitor,
        PhysBooth(
            scene=args.scene,
            actor=args.actor,
            initial_placement="standing",
            equipment="studio",
            task="joint",
            seed=args.seed,
            width=args.width,
            samples=1,
            device=args.device,
            blender=binary,
            work_root=out,
            threads=4,
            timeout=360,
        ) as env,
    ):
        try:
            monitor.env = env
            env.reset()
            monitor.step = 0
            env.apply(init)
            with (out / "sdk.jsonl").open("w") as f:

                def record(i, act, obs):
                    item = dict(
                        step=i,
                        resources=monitor.sample(boundary=True),
                        action=act,
                        camera=obs.camera,
                        results=obs.results,
                        inventory=env.deployed_devices,
                        usage=env.usage,
                        pixels=hashlib.sha256(obs.image.tobytes()).hexdigest(),
                    )
                    print(json.dumps(item, allow_nan=False), file=f, flush=True)
                    if i % 20 in (0, 10):
                        obs.image.save(out / f"{i:04d}.jpg", quality=95)

                record(0, init, env.observe())
                i = 0
                for block in plans(args.cycles, args.seed, args.sequence == "inverse"):
                    for act in block:
                        i += 1
                        monitor.step = i
                        record(i, act, env.step([act]))
                        if i % 20 == 0:
                            print(f"Captured {i} steps", flush=True)
        finally:
            for path in out.glob("physbooth-*/worker.log"):
                shutil.copy2(path, out / "worker.log")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cycles", type=int, default=5, help="20 actions per cycle")
    parser.add_argument("--sequence", choices=("mixed", "inverse"), default="mixed")
    parser.add_argument("--scene", default="studio")
    parser.add_argument("--actor", choices=("YBot", "XBot"), default="YBot")
    parser.add_argument("--seed", type=int, default=21)
    parser.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    parser.add_argument("--width", type=int, default=96)
    parser.add_argument(
        "--blender", default=os.environ.get("PHYSBOOTH_BLENDER", "blender")
    )
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if not args.report_only:
        if args.cycles < 1:
            parser.error("cycles must be positive")
        out.mkdir(parents=True, exist_ok=False)
        write(
            out / "config.json",
            dict(
                **{
                    k: v
                    for k, v in vars(args).items()
                    if k not in ("output", "report_only")
                },
                fingerprint=fingerprint(),
            ),
        )
        try:
            collect(out, args)
        except Exception:
            write(
                out / "result.json", dict(status="error", error=traceback.format_exc())
            )
            raise
    from .consistency_checks import evaluate

    result = evaluate(out)
    write(out / "result.json", result)
    print(json.dumps(result, indent=2))
    return int(result["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
