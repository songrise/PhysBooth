"""Opt-in developer plans. Run from checkout with local Blender and licensed assets.

PYTHONPATH=src python tests/portrait_plans.py NEW_DIR [--plan classroom|shop]
Set PHYSBOOTH_BLENDER, PHYSBOOTH_SMPLX_DATA and PHYSBOOTH_WORK_ROOT as needed.
The classroom requires Rokoko. No model requests or access to Blender from plans.
"""

import argparse
import json
import math
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageDraw
from physbooth import PhysBooth, Recorder, Rokoko, SMPLXPose, replay

CASES = {
    "classroom": dict(scene="american_classroom", initial_viewport="near_windows",
                      lighting_condition="day", actor="ariel_floral_pixie",
                      retargeter=Rokoko()),
    "shop": dict(scene="record_shop", initial_viewport="piano_corner",
                 lighting_condition="night", actor="YBot"),
}


def classroom(p, task, capture):
    body = [(0., 0., 0.)] * 21
    body[11] = (0.10, -0.14, 0.)
    body[14] = (0.08, -0.16, 0.05)
    body[15:19] = [(0., 0., -1.46), (0., 0., 1.46),
                   (0., -0.52, 0.), (0., 0.66, 0.)]
    p.actor.set_pose(SMPLXPose(body_pose=body), support="standing")
    p.actor.set_pose({"yaw_deg": -12})
    capture("staging")

    task("composition_only")
    c = p.camera
    c.zoom(65)
    c.look_at("head", (0.44, 0.68))
    capture("wide")
    wide = p.save_state()
    c.orbit("right", 12, "head")
    c.zoom(85)
    c.look_at("head", (0.56, 0.65))
    capture("tight")
    p.restore_state(wide)
    p.release_state(wide)
    capture("restored")

    task("camera_only")
    c.set_mode("A")
    c.set_auto_focus(True)
    c.set_aperture(3.2)
    c.set_iso(800)
    p.apply([dict(action="adjust_exposure_compensation", params={"ev_compensation": -1.33})])
    c.meter_human("head", adjust_exposure=True)
    c.set_ae_lock(True)
    capture("locked")
    c.look_at("head", (0.59, 0.67))
    capture("reframed")

    task("lighting_exposure")
    p.lighting.set_reflector("bounce", width=0.75, height=1.0,
                             azimuth=52, elevation=8, distance=1.0)
    capture("reflector")


def shop(p, task, capture):
    p.actor.set_pose({"yaw_deg": 20, "joints": {
        "left_shoulder": [0, 0, -58], "right_shoulder": [0, 0, 58],
        "left_elbow": [-45, 0, 0], "right_elbow": [-25, 0, 0]}})
    capture("staging")
    task("composition_only")
    c = p.camera
    c.truck(0.25)
    c.orbit("left", 10, "head")
    c.zoom(35)
    c.look_at("head", (0.47, 0.66))
    capture("composition")
    task("lighting_exposure")
    c.set_mode("M")
    c.set_iso(400)
    c.set_shutter_speed("1/15")
    c.set_aperture(4)
    capture("ambient")
    lights = p.lighting
    lights.preset("three_point", energy=40)
    capture("three_point")
    lights.adjust_group(brightness_delta_ev=-1)
    lights.remove("fill")
    capture("two_lights")
    c.set_flash(enabled=True, sync="front", output_level="1/32", ttl_enabled=False)
    capture("manual")
    c.set_flash(sync="rear", ttl_enabled=True)
    capture("ttl")
    c.set_exposure_motion(enabled=True, roll_delta_deg=8, zoom_delta_mm=2)
    capture("motion")
    capture("repeat")


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


@contextmanager
def monitor(path):
    # Device-wide samples, including unrelated processes if the GPU is shared.
    with path.open("w") as f:
        proc = None
        if shutil.which("nvidia-smi"):
            proc = subprocess.Popen([
                "nvidia-smi", "--query-gpu=timestamp,index,memory.used",
                "--format=csv,noheader,nounits", "--loop-ms=300"], stdout=f,
                start_new_session=True)
        try:
            yield
        finally:
            if proc:
                proc.terminate()
                proc.wait()


def sheet(folder, frames):
    with Image.open(folder / "initial-vf.jpg") as img:
        w, h = img.size
    out = Image.new("RGB", (2*w, ((len(frames)+1)//2)*(h+26)), "#14222c")
    draw = ImageDraw.Draw(out)
    for i, label in enumerate(frames):
        x, y = i % 2 * w, i // 2 * (h+26)
        draw.text((x+10, y+5), f"{i+1:02}  {label.replace('_', ' ').upper()}")
        with Image.open(folder / f"{label}-vf.jpg") as photo:
            out.paste(photo, (x, y+26))
    out.save(folder / "steps.jpg", quality=93)


def check(case, frames):
    issues = []
    def same(a, b, *keys):
        for key in keys:
            x, y = frames[a].get(key), frames[b].get(key)
            if x is None or y is None or not (x == y or (
                    isinstance(x, float) and isinstance(y, float)
                    and math.isclose(x, y, rel_tol=1e-5, abs_tol=1e-5))):
                issues.append(f"{a}/{b} {key}: {x!r} vs {y!r}")

    if case == "classroom":
        same("wide", "restored", "focal_length_mm", "focus_distance")
        same("locked", "reframed", "iso", "shutter_seconds", "f_stop")
        for step in ("locked", "reframed"):
            if not frames[step].get("ael_active") or frames[step].get("metering_method") != "spot":
                issues.append(f"{step}: missing locked spot reference")
        targets = [frames[s].get("meter_overlay", {}).get("uv_point")
                   for s in ("locked", "reframed")]
        if not all(targets) or targets[1][0] - targets[0][0] < 0.10:
            issues.append(f"Check spot visibility and reprojection: {targets}")
    else:
        for step in ("motion", "repeat", "final"):
            same("ttl", step, "focal_length_mm", "shutter_seconds")
            cam = frames[step]
            if cam.get("focal_length_exposure_mm") != [33, 35] or (
                    cam.get("exposure_motion", {}).get("roll_delta_deg") != 8):
                issues.append(f"{step}: unexpected exposure trajectory")
        for step in ("manual", "ttl"):
            flash = frames[step]["flash"]
            meter = frames[step].get("flash_metering", {})
            if not (flash.get("fired") and meter.get("available")
                    and meter.get("ttl_applied") == (step == "ttl")
                    and flash.get("sync") == ("rear" if step == "ttl" else "front")):
                issues.append(f"{step}: unexpected flash metering or sync")
    return issues


def audit(case, folder, frames):
    """Host-only checks. Planner decisions never consume diagnostics."""
    issues = check(case, frames)
    record = folder / "recording"
    events = list(map(json.loads, (record / "events.jsonl").read_text().splitlines()))
    captures = [e for e in events if "capture_id" in e]
    if len(captures) != len(frames):
        raise AssertionError("Recording incomplete")
    timings = {}
    for label, event in zip(frames, captures):
        timings[label] = event["duration_ms"]
        if frames[label] != event["camera"]:
            issues.append(f"{label}: live/readback mismatch")
    save(folder / "capture-ms.json", timings)
    if case == "classroom":
        contacts = [c for e in events for c in e.get("contacts", [])]
        if not any(c["status"] == "fitted" and c["mode"] == "standing" for c in contacts):
            issues.append("Standing contact unconfirmed")
    else:
        limited = [e for e in events if any(item["placement_limited"]
                                            for item in e.get("light_placements", []))]
        if not limited:
            issues.append("No constrained light placement exercised")
        for event in limited:
            receipt = event["receipts"][0]
            if receipt != {"action": "apply_lighting_preset", "placement_limited": True}:
                issues.append("Unexpected lighting feedback")
        reference = None
        for label, event in zip(frames, captures):
            if label not in ("ttl", "motion", "repeat", "final"):
                continue
            diag = json.loads((record / "diagnostics" / f"{event['seq']:06d}.json").read_text())
            nominal = diag["flash_metering"]["signature"]["nominal_camera"]
            if label == "ttl":
                reference = nominal
            elif nominal != reference or diag["exposure_motion"]["nominal_matrix"] != reference["matrix_world"]:
                issues.append(f"{label}: nominal camera drift")
    return issues


def compare_replay(folder, frames, report):
    if report["metadata_match"] and len(report["captures"]) == len(frames):
        return []
    issues = [f"Replay operation mismatch: {item}" for item in report["differences"]]
    if len(report["captures"]) != len(frames):
        issues.append("Replay capture count mismatch")
    events = (folder / "replay" / "events.jsonl").read_text().splitlines()
    cameras = {e["capture_id"]: e["camera"] for e in map(json.loads, events)
               if "capture_id" in e}
    for label, row in zip(frames, report["captures"]):
        if not row["camera_match"]:
            before = frames[label]
            after = cameras[row["replay_id"]]
            for key in sorted(before.keys() | after.keys()):
                if before.get(key) != after.get(key):
                    issues.append(f"{label}: {key} {before.get(key)} -> {after.get(key)}")
    return issues or ["Replay metadata mismatch"]


def run(case, folder, device, record_only):
    folder.mkdir(parents=True, exist_ok=False)
    frames = {}
    with PhysBooth(**CASES[case], device=device, task="staging_only", width=800,
                   threads=6, seed=21, preview_preset="draft", samples=12,
                   final_preset="standard", final_samples=48, timeout=600) as host:
        rec = host.attach(Recorder(folder / "recording", images="all",
                                   profiling=True, diagnostics=True))
        p = host.planner

        def capture(name):
            print(time.strftime("%T"), case, name, flush=True)
            obs = host.reset() if name == "initial" else (
                p.shoot() if name == "final" else p.observe())
            frames[name] = obs.camera
            save(folder / "frames.json", frames)
            obs.viewfinder.save(folder / f"{name}-vf.jpg", quality=95)
            if name == "final":
                obs.image.save(folder / "final.jpg", quality=96)

        with monitor(folder / "device-mib.csv"):
            capture("initial")
            {"classroom": classroom, "shop": shop}[case](p, host.set_task, capture)
            capture("final")
            save(folder / "usage.json", p.usage)
    if rec.error:
        raise rec.error
    sheet(folder, frames)
    issues = audit(case, folder, frames)
    save(folder / "checks.json", issues)
    if not record_only:
        print(time.strftime("%T"), case, "replay", flush=True)
        report = replay(rec.path, folder / "replay")
        issues.extend(compare_replay(folder, frames, report))
        save(folder / "checks.json", issues)
    if issues:
        raise AssertionError(issues)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--plan", choices=CASES)
    cli.add_argument("--device", choices=["gpu", "cpu"], default="gpu")
    cli.add_argument("--record-only", action="store_true")
    args = cli.parse_args()
    failed = []
    for name in ([args.plan] if args.plan else CASES):
        try:
            run(name, args.destination / name, args.device, args.record_only)
        except AssertionError as exc:
            failed.append((name, str(exc)))
    if failed:
        raise SystemExit(f"Failed checks: {failed}")
