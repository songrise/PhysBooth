"""Verify SDK recordings against same-frame, read-only Blender probes."""

import json
import re
import math
from pathlib import Path

import numpy as np
from PIL import Image
from physbooth import SceneCatalog
from physbooth.archive import read_recording
from .checks import matches
from .interactions import stamp

STEPS = "reset staged composed locked reframed ambient lit dim front motion repeat shoot".split()
SEATED = {"attic_art_studio", "afterhours_bar"}


def steps(job):
    if job["kind"] == "view":
        return ["reset", "shoot"]
    if job["kind"] == "g9" and job["scene"] not in SEATED:
        return ["reset", "standing", *STEPS[1:]]
    return STEPS.copy()


def matrix(m):
    a = np.asarray(m, dtype=float).copy()
    scales = np.linalg.norm(a[:3, :3], axis=0)
    if a.shape != (4, 4) or min(scales) < 1e-8 or not np.isfinite(a).all():
        raise ValueError("Invalid camera transform")
    a[:3, :3] /= scales
    return a


def peaks(folder):
    vals = {}
    with (folder / "samples.jsonl").open() as stream:
        for line in stream:
            sample = json.loads(line)
            for k, v in (
                ("gpu_mib", sample.get("gpu_mib")),
                ("work_mib", sample["work_mib"]),
                *(
                    (owner + "_" + key, (sample.get(owner) or {}).get(key))
                    for owner in ("blender", "sdk")
                    for key in ("peak_rss_mib", "cpu_s")
                ),
            ):
                if v is not None:
                    vals[k] = max(vals.get(k, 0), v)
    return vals


def check_frames(job, rec, actual, issue):
    frames = rec["frames"]
    ref = actual["reset"]
    view = job["kind"] == "view"
    g9 = job["kind"] == "g9"
    seated = g9 and job["scene"] in SEATED
    start = "reset" if view else "staged"
    binding = SceneCatalog()._resolve(job["scene"], None, job["light"], job["view"])
    if ref["camera"] != binding.camera:
        issue("P0", "reset", "Wrong viewport binding")
    for name, row in actual.items():
        frame = frames[name]
        camera = frame["camera"]

        def check(valid, reason, level="P1"):
            if not valid:
                issue(level, name, reason)

        check(
            row["device"].lower() == rec["signature"]["device"],
            "Render device mismatch",
        )
        check(row["final"] == (name == "shoot"), "Capture type mismatch")
        check(
            row["camera"] == ref["camera"]
            and row["frame"] == ref["frame"]
            and row["depth"] == ref["depth"],
            "Leaked render or camera state",
        )
        check(
            # Buffers may keep a zero-energy flash rig until the next capture.
            [
                a
                for a in row["authored_lights"]
                if not (a[1] == 0 and re.fullmatch(r"_PhysBoothFlash_[0-9a-f]{12}", a[0]))
            ]
            == ref["authored_lights"],
            "Authored light changed",
            "P0",
        )
        check(
            np.allclose(
                matrix(row["matrix"]), matrix(row["wrapper"]), atol=1e-4, rtol=0
            ),
            "Camera transform differs from wrapper",
        )
        check(matches(row["lens"], camera["focal_length_mm"]), "Focal length mismatch")
        if row["placed"]:
            check(not row["override"], "Focus object overrides AF-C")
        elif row["override"]:
            issue(
                "P2", name, "Authored focus object in empty scene, check focus metadata"
            )
        check(
            frame["black"] < 0.90
            and frame["white"] < 0.90
            and frame["std"] > 1
            and frame["magenta"] < 0.01,
            "Inspect extreme exposure or color",
            "P2",
        )
        placed = view or name != "reset"
        check(
            row["placed"] == placed and bool(row["visible"]) == placed,
            "Actor visibility disagrees with placement",
            "P0",
        )
        expected = {"key", "bounce"} if name in ("lit", "dim") else set()
        check(set(row["devices"]) == expected, "Unexpected lighting inventory")
        if not placed:
            continue
        head = row["projections"]["head"]
        check(
            camera["focus_mode"] == "AF-C"
            and (
                camera.get("focus_limited")
                and camera["focus_distance"] is None
                or matches(row["focus"], camera["focus_distance"])
            ),
            "SDK focus differs from camera",
        )
        check(
            abs(row["focus"] - row["focus_depth"]) < 0.005,
            "Head depth differs from focus by over 5 mm",
            "P2",
        )
        for k in ("head", "chest"):
            p = row["projections"][k]
            check(
                p["surface"] == "actor",
                f"{k} obscured or out of frame ({p['surface']})",
                "P2",
            )
        for bone, surface in row["crossings"].items():
            check(False, f"{bone} crosses {surface}", "P2")
        if name == "composed" and row.get("path_crossing"):
            check(False, f"Check camera chord crossing {row['path_crossing']}", "P2")
        if name in (start, "shoot"):
            # The standing G9 fixture observes the imported mesh before retargeting.
            # Only shoot samples the final shoes. Never reuse the pre-pose soles.
            if not seated and (not g9 or name == "shoot"):
                for side, foot in zip(("left", "right"), row["feet"], strict=True):
                    gaps = [v["gap_mm"] for v in foot if "gap_mm" in v]
                    check(
                        bool(gaps) and abs(min(gaps)) <= 20,
                        f"{side} sole gap (mm) {gaps}",
                        "P2",
                    )
            if g9:
                check(
                    bool(row["proxy"]) and "driver_pelvis" in row,
                    "Missing hidden SMPL-X driver",
                )
        if name not in ("reset", "standing"):
            base = actual[start]
            check(
                all(matches(row[k], base[k]) for k in ("mount", "pose", "yaw")),
                "Subject moved after staging",
                "P0",
            )
        if name == "shoot":
            base = actual[start]
            check(
                all(
                    matches(row[k], base[k])
                    for k in ("matrix", "lens", "focus", "devices")
                ),
                "Restored camera or equipment differs from checkpoint",
            )
            c0 = frames[start]["camera"]
            check(
                all(
                    matches(camera.get(k), c0.get(k))
                    for k in c0
                    if k not in ("meter_deviation_ev", "shutter_seconds", "iso")
                )
                and not camera.get("exposure_motion", {}).get("enabled"),
                "Restored controls differ from checkpoint",
            )
            continue
        if name in ("reset", "standing", "staged"):
            continue
        target = [0.46, 0.67] if name in ("composed", "locked") else [0.56, 0.63]
        check(
            np.allclose(head["uv"][:2], target, atol=0.004),
            "Head missed framing target",
        )
        if name == "composed":
            check(camera["metering_method"] == "matrix", "Matrix metering inactive")
        if name in ("locked", "reframed"):
            check(
                camera["ael_active"] and camera["metering_method"] == "spot",
                "Spot lock inactive",
            )
            overlay = camera.get("meter_overlay", {})
            if overlay.get("visible"):
                check(
                    np.allclose(overlay["uv_point"], target, atol=0.008),
                    "Metering overlay off target",
                )
            elif head["surface"] == "actor":
                check(False, "Meter overlay hidden on visible head", "P2")
            check(
                all(
                    matches(camera[k], frames["locked"]["camera"][k])
                    for k in ("iso", "shutter_seconds", "f_stop", "meter_deviation_ev")
                ),
                "AEL reference changed",
            )
        if name in ("composed", "locked", "reframed"):
            continue
        check(
            camera["camera_mode"] == "M"
            and camera["iso"] == 400
            and matches(camera["shutter_seconds"], 1 / 30)
            and matches(camera["f_stop"], 4),
            "Manual controls changed",
        )
        check(
            all(
                matches(row[k], actual["reframed"][k])
                for k in ("matrix", "lens", "focus")
            ),
            "Nominal optics or pose drifted",
        )
        if expected:
            key = row["devices"]["key"]
            check(
                matches(key["energy"], 35 if name == "lit" else 12),
                "Unexpected key power",
            )
            check(key["head_cosine"] > 0.98, "Key misses subject", "P2")
            check(not key["obstruction"], f"Blocked key ({key['obstruction']})", "P2")
        rear = name in ("motion", "repeat")
        flash = camera["flash"]
        check(flash["fired"] == (rear or name == "front"), "Flash firing mismatch")
        if rear or name == "front":
            check(
                flash["sync"] == ("rear" if rear else "front")
                and flash["ttl_enabled"] == rear
                and camera["flash_metering"]["available"]
                and camera["flash_metering"]["ttl_applied"] == rear,
                "Sync or TTL mismatch",
            )
            check(
                rear or flash["output_level"] == "1/32", "Incorrect manual flash power"
            )
        if rear:
            m = camera["exposure_motion"]
            f = row["lens"]
            check(
                m["enabled"]
                and m["roll_delta_deg"] == 5
                and matches(camera["focal_length_exposure_mm"], [f - 1, f])
                and matches(m["shutter_seconds"], 1 / 30),
                "Incorrect motion interval",
            )
    for op, receipt in rec["receipts"].items():
        if receipt.get("applied") is False or any(
            v for k, v in receipt.items() if "limited" in k
        ):
            issue("P2", op, "Action limited or skipped")
    if not view:
        if frames["lit"]["mean"] < frames["dim"]["mean"] - 0.5:
            issue("P2", "dim", "Dimmer light led to brighter image")
        if rec["usage"]["metering_queries"] != 3:
            issue("P1", "shoot", "Unexpected meter query count")


def inspect(job, root):
    d = root / job["name"]
    result = dict(**job, status="pending", issues=[], captures=0)

    def issue(priority, step, message):
        result["issues"].append(dict(priority=priority, step=step, message=message))

    if not (d / "result.json").is_file():
        return result
    try:
        rec = json.loads((d / "result.json").read_text())
        result.update(
            seconds=rec["seconds"],
            captures=len(rec["frames"]),
            operation=rec["operation"],
        )
        if rec["status"] == "running":
            result["status"] = "running"
            return result
        if rec["status"] != "ok":
            issue("P1", rec["operation"], str(rec.get("code", "Operation failed")))
        else:
            names = steps(job)
            sig = rec["signature"]
            if sig["job"] != job or list(rec["frames"]) != names:
                raise ValueError("Job or capture sequence mismatch")
            if sig != stamp(job, Path(next(iter(sig["assets"]))), sig["device"]):
                issue(
                    "P1",
                    "inputs",
                    "Current build or assets differ from recorded fingerprint",
                )
            manifest, ops, skipped = read_recording(d / "record")
            config = manifest["config"]
            if job["kind"] == "g9":
                contacts = [contact for op in ops for contact in op.get("contacts", [])]
                result["contacts"] = contacts
                mode = "seated" if job["scene"] in SEATED else "standing"
                if not any(
                    c["mode"] == mode and c["status"] == "fitted" for c in contacts
                ):
                    issue("P2", "pose", f"Check {mode} contact")
            if skipped or any(
                config[k] != job[j]
                for k, j in (
                    ("actor", "actor"),
                    ("scene", "scene"),
                    ("initial_viewport", "view"),
                    ("lighting_condition", "light"),
                )
            ):
                raise ValueError("Skipped operations or recording identity mismatch")
            if (
                rec["usage"]["captures"] != len(names)
                or rec["usage"]["checkpoints"]
                or ops[-1]["op"] != "shoot"
            ):
                raise ValueError("Invalid capture or checkpoint counts")
            if json.loads((d / "cleanup.json").read_text()) != dict(
                worker_exited=True, workspace_removed=True
            ):
                issue("P1", "cleanup", "Worker or workspace remained")
            result["device"] = sig["device"]
            result["peaks"] = peaks(d)
            if not result["peaks"]:
                issue("P2", "monitor", "No resource readings")
            rows = list(map(json.loads, (d / "actual.jsonl").read_text().splitlines()))
            actual = dict(zip(names, rows, strict=True))
            for name, row in actual.items():
                if "error" in row:
                    raise ValueError(name + " probe: " + row["error"].splitlines()[-1])
                frame = rec["frames"][name]
                if not all(
                    math.isfinite(frame[k])
                    for k in ("mean", "std", "black", "white", "magenta")
                ):
                    raise ValueError("Nonfinite image statistics")
                with Image.open(d / (name + ".jpg")) as im:
                    if im.size != (frame["width"], frame["height"]):
                        raise ValueError("Image size differs from recording")
                    im.load()
            if job["kind"] == "g9":
                if not rec["receipts"]["gaze"].get("applied"):
                    result["gaze_skip_reason"] = rec["receipts"]["gaze"].get("reason")
            check_frames(job, rec, actual, issue)
    except Exception as exc:
        issue("P1", "evidence", f"{type(exc).__name__}: {exc}")
    result["status"] = (
        "fail"
        if any(i["priority"] != "P2" for i in result["issues"])
        else "review"
        if result["issues"]
        else "pass"
    )
    return result
