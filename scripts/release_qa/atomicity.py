"""Exercise genuine mid-batch errors and post-render failures in a live worker."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil

import numpy as np
from physbooth import PhysBooth, SimulationError
from physbooth.playback import _camera_matches

from .consistency import action as a, pose
from .consistency_resources import Monitor, summarize
from .runner import launcher, write


def cases():
    zoom = a("zoom", focal_length=500)
    iso = a("set_iso", iso=800)
    pan = a("pan", direction="right", degree=6)
    turn = pose(20, -35)
    light = a("set_light", device_id="key", energy=60, size=0.7)
    bad_speed = a("set_shutter_speed", speed="1/100")
    add = a(
        "set_light",
        device_id="fill",
        distance=1.2,
        azimuth=-30,
        elevation=15,
        energy=18,
    )
    yield (
        "settings",
        "apply",
        [iso, a("set_white_balance", kelvin=3200), bad_speed],
        "UNSUPPORTED_SHUTTER_SPEED",
    )
    yield (
        "mode",
        "apply",
        [
            a("set_aperture", f_stop=5.6),
            a("set_camera_mode", mode="A"),
            a("set_shutter_speed", speed="1/15"),
        ],
        "EXPOSURE_MODE_CONFLICT",
    )
    yield "composition", "step", [pan, a("truck", distance=0.05), zoom], "OUT_OF_RANGE"
    yield (
        "meter",
        "apply",
        [
            a("camera_meter_spot", uv_point=[0.5, 0.5]),
            a("set_focus_distance", distance_m=1.1),
            zoom,
        ],
        "OUT_OF_RANGE",
    )
    yield (
        "flash",
        "apply",
        [
            a("set_camera_flash", enabled=True, sync="rear"),
            a("set_exposure_motion", enabled=True, roll_delta_deg=3),
            zoom,
        ],
        "OUT_OF_RANGE",
    )
    yield (
        "pose",
        "step",
        [turn, light, a("set_pose", pose={"joints": {"bad": [0, 0, 0]}})],
        "UNKNOWN_JOINT",
    )
    yield "add", "apply", [add, pan, zoom], "OUT_OF_RANGE"
    yield (
        "remove",
        "step",
        [a("remove_lighting_device", device_id="key"), turn, zoom],
        "OUT_OF_RANGE",
    )
    yield (
        "late_camera",
        "step",
        [pan, a("set_focus_distance", distance_m=1.4), iso],
        "EXECUTION_FAILED",
    )
    yield "late_mixed", "step", [turn, light, pan, iso], "EXECUTION_FAILED"


def status(env):
    return dict(
        usage=env.usage, task_usage=env.task_usage, devices=env.deployed_devices
    )


def differences(before, after, path=""):
    if isinstance(before, dict) and isinstance(after, dict):
        for k in before.keys() | after.keys():
            child = path + "." + k if path else k
            if k not in before or k not in after:
                yield child
            else:
                yield from differences(before[k], after[k], child)
    elif isinstance(before, list) and isinstance(after, list):
        if len(before) != len(after):
            yield path
        else:
            for i, (x, y) in enumerate(zip(before, after)):
                yield from differences(x, y, f"{path}[{i}]")
    elif type(before) in (float, int) and type(after) in (float, int):
        if not abs(before - after) <= 1e-5:
            yield path
    elif before != after:
        yield path


def trial(env, probe, reference, case):
    name, op, actions, code = case
    before = status(env)
    late = name.startswith("late_")
    expected = actions if late else actions[:-1]
    try:
        getattr(env, op)(actions)
    except SimulationError as error:
        receipt = error.to_dict()
    else:
        raise AssertionError(f"{name}: batch unexpectedly succeeded")
    info = json.loads(probe.readline())
    device_change = any(
        row["action"] in {"set_pose", "set_light", "remove_lighting_device"}
        for row in actions
    )
    checks = dict(
        error=receipt["code"] == code,
        rollback=receipt["rolled_back"],
        index=receipt["action_index"] == (None if late else len(expected)),
        prefix=info["executed"] == [item["action"] for item in expected],
        mutated=bool(info["changed"]),
        injected=info["injected"] == late,
        route=info["reopened"] == device_change,
    )
    state_diff = list(differences(info["before"], info["after"]))
    sdk_diff = list(differences(before, status(env)))
    next_obs = env.observe()
    camera_diff = (
        []
        if _camera_matches(reference.camera, next_obs.camera)
        else list(differences(reference.camera, next_obs.camera))
    )
    meter_ev = (
        next_obs.camera["meter_deviation_ev"] - reference.camera["meter_deviation_ev"]
    )
    pixels = np.abs(
        np.asarray(reference.image, dtype=float)
        - np.asarray(next_obs.image, dtype=float)
    )
    return dict(
        name=name,
        op=op,
        actions=actions,
        meter_ev=meter_ev,
        receipt=receipt,
        changed=sorted(set(info["changed"])),
        reopened=info["reopened"],
        failed=[key for key, v in checks.items() if not v],
        state_diff=state_diff,
        sdk_diff=sdk_diff,
        camera_diff=camera_diff,
        pixel_mae=float(pixels.mean()),
        pixel_max=float(pixels.max()),
    ), next_obs


def run(out, args):
    binary = out / "blender"
    launcher(binary, args.blender, entry="atomicity_probe.py")
    records = []
    trace = out / "transactions.jsonl"
    trace.touch()
    with (
        Monitor(out, args.device) as monitor,
        PhysBooth(
            actor="YBot",
            initial_placement="standing",
            equipment="studio",
            seed=21,
            width=96,
            samples=args.samples,
            device=args.device,
            blender=binary,
            work_root=out,
            threads=4,
        ) as env,
    ):
        monitor.env = env
        try:
            env.reset()
            env.apply(
                [
                    a("set_camera_mode", mode="M"),
                    a("set_iso", iso=400),
                    a("set_aperture", f_stop=4),
                    a("set_shutter_speed", speed="1/60"),
                    a(
                        "set_light",
                        device_id="key",
                        distance=1.5,
                        azimuth=40,
                        elevation=20,
                        energy=30,
                        size=0.4,
                    ),
                ]
            )
            reference = env.observe()
            previous = reference
            cp = env.save_state()
            monitor.step = 0
            records.append(dict(resources=monitor.sample(boundary=True)))
            with trace.open() as probe, (out / "trials.jsonl").open("w") as stream:
                for _ in range(args.cycles):
                    for case in cases():
                        monitor.step = len(records)
                        row, obs = trial(env, probe, previous, case)
                        row["baseline_meter_ev"] = (
                            obs.camera["meter_deviation_ev"]
                            - reference.camera["meter_deviation_ev"]
                        )
                        previous = obs
                        row.update(
                            step=monitor.step, resources=monitor.sample(boundary=True)
                        )
                        row["transaction_pass"] = not any(
                            row[k] for k in ("failed", "state_diff", "sdk_diff")
                        )
                        row["pass"] = row["transaction_pass"] and not row["camera_diff"]
                        records.append(row)
                        print(json.dumps(row), file=stream, flush=True)
                        if not row["pass"] and row["step"] <= 10:
                            print(
                                row["name"],
                                row["receipt"]["code"],
                                row["failed"],
                                row["state_diff"][:4],
                                row["sdk_diff"],
                                row["camera_diff"],
                                flush=True,
                            )
                    print("Completed", monitor.step, flush=True)
            env.restore_state(cp)
            cp_diff = list(differences(reference.camera, env.observe().camera))
            env.release_state(cp)
        finally:
            for path in out.glob("physbooth-*/worker.log"):
                shutil.copy2(path, out / "worker.log")
    raw = [json.loads(line)["after"] for line in trace.open()]
    resources = summarize(out, records, raw)
    trials = records[1:]
    bad = Counter(r["name"] for r in trials if not r["pass"])
    return dict(
        status="fail"
        if bad or cp_diff or not all(resources["cleanup"].values())
        else "pass",
        batches=len(trials),
        failed=dict(bad),
        checkpoint_diff=cp_diff,
        wrong_receipt_or_path=sum(bool(r["failed"]) for r in trials),
        state_mismatch=dict(Counter(k for r in trials for k in r["state_diff"])),
        sdk_mismatch=dict(Counter(k for r in trials for k in r["sdk_diff"])),
        next_camera_mismatch=dict(Counter(k for r in trials for k in r["camera_diff"])),
        transaction_pass=sum(r["transaction_pass"] for r in trials),
        max_abs_meter_delta=max(abs(r["meter_ev"]) for r in trials),
        file_rollbacks=sum(r["reopened"] for r in trials),
        max_pixel_mae=max(r["pixel_mae"] for r in trials),
        max_pixel_error=max(r["pixel_max"] for r in trials),
        resources=resources,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cycles", type=int, default=10)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    parser.add_argument(
        "--blender", default=os.environ.get("PHYSBOOTH_BLENDER", "blender")
    )
    args = parser.parse_args()
    if args.cycles < 1:
        parser.error("cycles must be positive")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    result = run(out, args)
    write(out / "result.json", result)
    print(json.dumps(result, indent=2))
    return int(result["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
