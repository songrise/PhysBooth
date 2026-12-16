"""Offline checks. Keep uncertain image/geometry findings separate from hard errors."""

import json
import math
from dataclasses import asdict
from fractions import Fraction

from PIL import Image

from physbooth.optics import LENSES

from .cases import batches


def matches(actual, expected):
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and actual.keys() == expected.keys()
            and all(matches(actual[k], v) for k, v in expected.items())
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(matches(a, b) for a, b in zip(actual, expected))
        )
    if type(expected) in (float, int):
        return type(actual) in (float, int) and math.isclose(
            actual, expected, abs_tol=1e-4, rel_tol=1e-6
        )
    return type(actual) is type(expected) and actual == expected


def placement(probe, feet):
    warnings = []
    if len(feet) != 2:
        raise ValueError("missing foot probes")
    for side, foot in zip(("left", "right"), feet):
        if "gap_mm" not in foot:
            warnings.append(f"{side} sole: no support hit")
        elif abs(foot["gap_mm"]) > 20:
            warnings.append(
                f"{side} sole: {foot['gap_mm']:+.1f} mm to {foot['surface']}"
            )
    for part in ("head", "chest"):
        hit = probe[part].get("surface")
        if hit != "actor":
            warnings.append(f"{part}: {hit or 'outside frame'}")
    if probe["head"]["uv"][1] < 0.15 and probe["head"].get("surface") == "actor":
        warnings.append("head in bottom 15% of frame")
    return warnings


def framing_notes(probe):
    # A foreground object crossing the legs is often intentional. Surface it
    # separately, even when the central sightlines are clear.
    return [
        f"{key} behind {probe[key]['surface']}"
        for key in ("waist", "left_foot", "right_foot")
        if probe[key].get("surface") not in (None, "actor")
    ]


def sequence(data, probes, check, warn):
    steps = data["steps"]
    check([s["actions"] for s in steps], list(batches(data)), "seeded actions")
    for step in steps:
        check(
            [r["action"] for r in step["results"]],
            [a["action"] for a in step["actions"]],
            "receipts",
        )
        for result in step["results"]:
            if (
                result.get("applied") is False
                or result.get("movement_limited")
                or result.get("placement_limited")
            ):
                warn.append(f"{result['action']}: limited or not applied")
    manual, move, effects, flash = (
        {a["action"]: a["params"] for a in step["actions"]} for step in steps
    )
    c1, c2, c3, c4 = [data["frames"][f"step{i}"]["camera"] for i in range(1, 5)]
    origin, first, moved, lit, fired, restored = probes
    for cam in [c1, c2, c3, c4]:
        check(cam["camera_mode"], "M", "manual mode")
        check(
            cam["shutter_seconds"],
            float(Fraction(manual["set_shutter_speed"]["speed"])),
            "shutter",
        )
        check(cam["iso"], manual["set_iso"]["iso"], "ISO")
        if "set_aperture" in manual:
            check(cam["f_stop"], manual["set_aperture"]["f_stop"], "aperture")
    for cam in [c1, c2, c3]:
        check(
            cam["white_balance"],
            dict(mode="manual", **manual["set_white_balance"]),
            "manual WB",
        )
        check(cam["focus_mode"], "MF", "manual focus mode")
    requested = manual["set_focus_distance"]["distance_m"]
    minimum = LENSES[data["lens"]].min_focus_m
    check(first["actual_focus"], max(requested, minimum), "manual focus")
    receipt = next(
        r for r in steps[0]["results"] if r["action"] == "set_focus_distance"
    )
    check(receipt.get("focus_limited", False), requested < minimum, "focus limitation")
    check(c2["focus_distance"], c1["focus_distance"], "MF after move")
    for key in ("axis", "pos", "actor", "rot"):
        check(first[key], origin[key], f"manual controls changed {key}")
        for p in [lit, fired]:
            check(p[key], moved[key], f"effects changed nominal {key}")
        check(restored[key], first[key], f"restore {key}")
    check(restored["state"], first["state"], "checkpoint state")
    check(moved["actor"], first["actor"], "actor location after yaw")
    yaw = math.radians(move["set_pose"]["pose"]["yaw_deg"])
    check(
        math.remainder(moved["rot"][2] - first["rot"][2] - yaw, 2 * math.pi),
        0.0,
        "actor yaw",
    )
    distance = abs(next(a["distance"] for a in move.values() if "distance" in a))
    if not any(r.get("movement_limited") for r in steps[1]["results"]):
        check(math.dist(moved["pos"], first["pos"]), distance, "camera movement")
    check(
        data["usage"]["camera_travel_m"],
        math.dist(first["pos"], moved["pos"]),
        "travel accounting",
    )
    check(
        math.dist(first["axis"], moved["axis"]),
        2 * math.sin(math.radians(move["pan"]["degree"]) / 2),
        "pan",
    )
    focal = move.get("zoom", {}).get("focal_length", c1["focal_length_mm"])
    for cam in (c2, c3, c4):
        check(cam["focal_length_mm"], focal, "nominal focal length")
    check(c3["nd_stops"], effects["set_nd_filter"]["stops"], "ND")
    check(c3["diffusion_filter"], effects["set_diffusion_filter"], "diffusion")
    for key, param in [("power", "energy"), ("temperature", "color_temperature")]:
        check(
            lit["state"]["lighting." + key]["key"],
            effects["set_light"][param],
            "key " + key,
        )
    check(fired["state"].get("lighting.deployment", {}), {}, "remove light")
    check(c4["white_balance"]["mode"], "auto", "AWB")
    check(c4["focus_mode"], "AF-C", "restore autofocus")
    check(c4["nd_stops"], 0, "remove ND")
    check(c4["diffusion_filter"], None, "remove diffusion")
    request = flash["set_camera_flash"]
    check(c4["flash"]["fired"], True, "flash fired")
    for k in ("sync", "enabled", "ttl_enabled"):
        check(c4["flash"][k], request[k], "flash " + k)
    meter = c4["flash_metering"]
    check(meter["available"], True, "preflash")
    check(meter["manual_output_level"], request["output_level"], "manual flash setting")
    check(meter["ttl_applied"], request["ttl_enabled"], "TTL")
    motion = flash["set_exposure_motion"]
    for k, v in motion.items():
        check(c4["exposure_motion"][k], v, "motion " + k)
    check(
        c4["exposure_motion"]["shutter_seconds"],
        c4["shutter_seconds"],
        "motion interval",
    )
    if "zoom_delta_mm" in motion:
        check(
            c4["focal_length_exposure_mm"],
            [focal - motion["zoom_delta_mm"], focal],
            "zoom interval",
        )
    for k, v in c1.items():
        if k != "meter_deviation_ev":
            check(data["frames"]["shoot"]["camera"].get(k), v, "restored " + k)


def inspect_case(folder, job):
    errors, warnings = [], []
    row = dict(
        **asdict(job),
        errors=errors,
        warnings=warnings,
        status="pending",
        captures=0,
        actions=0,
        executed=False,
    )

    def check(actual, expected, label):
        if not matches(actual, expected):
            detail = f"{label}: {actual!r} != {expected!r}"[:180]
            if detail not in errors:
                errors.append(detail)

    path = folder / "result.json"
    if not path.exists():
        return row
    try:
        rec = json.loads(path.read_text())
        for k, v in asdict(job).items():
            check(rec[k], v, k)
        if rec["status"] == "running" and not errors:
            return row
        json.dumps(rec, allow_nan=False)
        frames = rec["frames"]
        row.update(
            seconds=rec["seconds"],
            captures=len(frames),
            actions=sum(len(s.get("results", [])) for s in rec.get("steps", [])),
        )
        if rec["status"] != "ok":
            error = rec.get("error", "unknown error").strip().splitlines()[-1]
            errors.append(
                rec.get("code")
                or ("DEFAULT_SUPPORT_FAILED" if "support mark" in error else error)
            )
            row["status"] = "fail"
            return row
        row["executed"] = True
        expected = (
            ["reset"]
            + (["step1", "step2", "step3", "step4"] if job.kind == "actions" else [])
            + ["shoot"]
        )
        check(list(frames), expected, "capture order")
        for key, value in [
            ("steps", len(expected) - 2),
            ("captures", len(expected)),
            ("checkpoints", 0),
        ]:
            check(rec["usage"][key], value, "usage " + key)
        probes = [
            json.loads(s) for s in (folder / "probes.jsonl").read_text().splitlines()
        ]
        check(len(probes), len(expected), "probe count")
        check((folder / "probe-errors.jsonl").exists(), False, "probe exception")
        feet = json.loads((folder / "support.json").read_text())["feet"]
        json.dumps([probes, feet], allow_nan=False)
        row.update(
            framing=framing_notes(probes[0]),
            feet=feet,
            head=probes[0]["head"]["uv"],
            device=rec["device"],
        )
        warnings.extend(placement(probes[0], feet))
        cap = rec["cap"]
        check(frames["reset"]["camera"]["focus_mode"], "AF-C", "initial focus")
        check(cap["body"], job.body, "kit body")
        check(cap["lens_profile"], job.lens, "kit lens")
        check("min_focus_m" in str(cap), False, "private lens parameters leaked")
        opts = rec.get("signature", {}).get("options", {})
        check(rec["device"].lower(), opts.get("device", "gpu"), "device")
        for name, probe in zip(expected, probes):
            frame = frames[name]
            with Image.open(folder / (name + ".jpg")) as image:
                image.load()
                check(
                    image.size, (frame["width"], frame["height"]), name + " dimensions"
                )
            check(frame["width"], opts.get("width", 384), name + " width")
            if frame["magenta"] > 0.005 or (
                name in ("reset", "shoot")
                and job.kind != "actions"
                and (frame["std"] < 2 or max(frame["black"], frame["white"]) > 0.98)
            ):
                warnings.append(name + " unusual pixel distribution")
            check(probe["device"], rec["device"], name + " renderer")
            check(probe["final"], name == "shoot", name + " capture type")
            cam = frame["camera"]
            check(cam["profile"], job.body, name + " body")
            check(cam["lens_profile"], job.lens, name + " lens")
            for key, limits in [
                ("f_stop", "aperture_range"),
                ("focal_length_mm", "focal_length_mm"),
            ]:
                low, high = cap[limits]
                check(low - 1e-4 <= cam[key] <= high + 1e-4, True, name + " " + key)
            check(
                0 < cam["shutter_seconds"] <= 0.250001 and cam["iso"] > 0,
                True,
                name + " exposure",
            )
            if cam.get("focus_limited"):
                check(cam["focus_distance"], None, name + " focus privacy")
                check(
                    probe["actual_focus"], LENSES[job.lens].min_focus_m, name + " MFD"
                )
            else:
                check(
                    cam["focus_distance"],
                    probe["actual_focus"],
                    name + " focus readout",
                )
            if cam["focus_mode"] == "AF-C":
                check(
                    probe["actual_focus"],
                    max(probe["head"]["uv"][2], LENSES[job.lens].min_focus_m),
                    name + " head tracking",
                )
        if job.kind == "actions":
            sequence(rec, probes, check, warnings)
        else:
            for key in ("pos", "axis", "actor", "rot"):
                check(probes[-1][key], probes[0][key], "shoot drift " + key)
            for key in (
                "focal_length_mm",
                "focus_mode",
                "camera_mode",
                "iso",
                "f_stop",
            ):
                check(
                    frames["shoot"]["camera"][key],
                    frames["reset"]["camera"][key],
                    "shoot drift " + key,
                )
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OSError,
        StopIteration,
    ) as exc:
        errors.append(f"Invalid evidence: {type(exc).__name__} {exc}")
    row["status"] = "fail" if errors else "review" if warnings else "pass"
    return row
