"""Compare SDK observations, evaluated Blender data and an independent command model."""

import json
import math
from collections import Counter

import numpy as np

from .consistency import plans
from .consistency_resources import summarize


def rotation(axis, degrees):
    i, j = (axis + 1) % 3, (axis + 2) % 3
    m = np.eye(4)
    a = math.radians(degrees)
    m[i, i] = m[j, j] = math.cos(a)
    m[i, j], m[j, i] = -math.sin(a), math.sin(a)
    return m


def angle(a, b):
    # Compare directions directly, without angle wrap or scaling of authored cameras.
    a, b = (np.array(m)[:3, :3] for m in (a, b))
    a, b = (m / np.linalg.norm(m, axis=0) for m in (a, b))
    return math.degrees(2 * math.asin(min(1.0, np.linalg.norm(a - b) / math.sqrt(8))))


def read(out, name):
    with (out / name).open() as stream:
        return [json.loads(line) for line in stream]


def evaluate(out):
    cfg = json.loads((out / "config.json").read_text())
    actions = [
        a
        for block in plans(cfg["cycles"], cfg["seed"], cfg["sequence"] == "inverse")
        for a in block
    ]
    sdk = read(out, "sdk.jsonl")
    raw = read(out, "blender.jsonl")[1:]  # reset precedes the controlled baseline
    if len(sdk) != len(actions) + 1 or len(raw) != len(sdk):
        return dict(
            status="error", expected=len(actions) + 1, sdk=len(sdk), blender=len(raw)
        )
    base = raw[0]
    camera = np.array(base["camera"])
    camera[:3, :3] /= np.linalg.norm(camera[:3, :3], axis=0)
    initial = camera.copy()
    actor = np.array(base["actor"])
    head_local = np.linalg.solve(actor, [*base["head"], 1])
    joints = dict(base["joints"])
    light = base["lights"]["key"]
    iso, focal, power, size, enabled = 400, 42, 30, 0.4, True
    deviation = {}
    counts = Counter()
    errors = []
    endpoints = []
    total = 0

    def check(field, actual, expected, tol=None):
        nonlocal total
        total += 1
        if tol is None:
            failed = actual != expected
        else:
            delta = float(np.max(np.abs(np.asarray(actual) - expected)))
            if not math.isfinite(delta):
                raise ValueError(f"Nonfinite {field} at step {i}")
            deviation[field] = max(deviation.get(field, 0.0), delta)
            failed = delta > tol
        if failed:
            counts[field] += 1
            if len(errors) < 15:
                errors.append(
                    dict(
                        step=i,
                        field=field,
                        **(
                            dict(actual=actual, expected=expected)
                            if tol is None
                            else dict(error=delta, limit=tol)
                        ),
                    )
                )

    for i, (frame, obs) in enumerate(zip(raw, sdk)):
        check("step", obs["step"], i)
        if "ids" in base:
            check("ids", frame["ids"], base["ids"])
            check("device", frame["device"], cfg["device"].upper())
            check("resource_step", obs["resources"]["step"], i)
        if i:
            act = actions[i - 1]
            check("command", obs["action"], act)
            name, p = act["action"], act["params"]
            check("receipt", [v["action"] for v in obs["results"]], [name])
            receipt = obs["results"][0]
            check(
                "limited",
                bool(
                    receipt.get("placement_limited") or receipt.get("movement_limited")
                ),
                False,
            )
            if name in ("pan", "tilt", "roll"):
                axis = {"pan": 1, "tilt": 0, "roll": 2}[name]
                sign = (
                    -1 if p["direction"] in ("right", "down", "counterclockwise") else 1
                )
                camera = camera @ rotation(axis, sign * p["degree"])
            elif name in ("truck", "dolly"):
                distance = p["distance"]
                camera[:3, 3] += distance * (
                    camera[:3, 0] if name == "truck" else -camera[:3, 2]
                )
            elif name == "set_pose":
                check("pose.applied", receipt.get("applied"), True)
                actor = np.array(base["actor"]) @ rotation(2, p["pose"]["yaw_deg"])
                joints["left_elbow"] = rotation(0, p["pose"]["joints"]["left_elbow"][0])
            elif name == "set_iso":
                iso = p["iso"]
            elif name == "zoom":
                focal = p["focal_length"]
            elif name == "set_light":
                power = p.get("energy", power)
                size = p.get("size", size)
                enabled = p.get("enabled", enabled)
            elif name == "control_light_group":
                power *= 2 ** p["brightness_delta_ev"]
            else:
                raise ValueError(name)
        for key in ("steps", "captures"):
            check("usage." + key, obs["usage"][key], sdk[0]["usage"][key] + i)
        for key in ("iso", "camera_mode", "focus_mode"):
            check("sdk." + key, obs["camera"][key], frame[key])
        for key in ("f_stop", "shutter_seconds", "focus_distance", "focal_length_mm"):
            check("sdk." + key, obs["camera"][key], frame[key], 1e-5)
        for key, val in frame["flash"].items():
            check("sdk.flash." + key, obs["camera"]["flash"][key], val)
        check(
            "sdk.devices",
            obs["inventory"],
            {
                key: {k: v[k] for k in ("type", "enabled")}
                for key, v in frame["lights"].items()
            },
        )
        check("mode", frame["camera_mode"], "M")
        check("iso", frame["iso"], iso)
        check("focal_mm", frame["focal_length_mm"], focal, 1e-5)
        check("f_stop", frame["f_stop"], 4, 1e-5)
        check("shutter_s", frame["shutter_seconds"], 1 / 60, 1e-7)
        check("focus", frame["focus_mode"], "AF-C")
        check("dof", frame["dof"], True)
        check("focus_override", frame["focus_override"], False)
        actual = np.array(frame["camera"])
        check("camera_m", actual[:3, 3], camera[:3, 3], 1e-4)
        check("rotation_deg", angle(actual, camera), 0, 1e-3)
        check("wrapper_deg", angle(frame["wrapper"], actual), 0, 1e-3)
        check("wrapper_m", np.array(frame["wrapper"])[:3, 3], actual[:3, 3], 1e-4)
        check("actor_matrix", frame["actor"], actor, 1e-5)
        check("head_m", frame["head"], (actor @ head_local)[:3], 1e-4)
        check("cached_head_m", frame["cached_head"], frame["head"], 1e-4)
        check("joint_names", sorted(frame["joints"]), sorted(joints))
        for key, value in joints.items():
            check("joint_matrix", frame["joints"][key], value, 1e-5)
        depth = np.dot(
            actual[:3, 3] - frame["head"], actual[:3, 2] / np.linalg.norm(actual[:3, 2])
        )
        check("af_depth_m", frame["focus_distance"], depth, 1e-4)
        check("inventory", sorted(frame["lights"]), ["key"])
        lamp = frame["lights"]["key"]
        check("lamp.enabled", lamp["enabled"], enabled)
        check("lamp.type", lamp["type"], "area")
        check("lamp.watts", lamp["energy"], power, 1e-4)
        check("lamp.size_m", lamp["size"], size, 1e-5)
        for k in ("transform", "color"):
            check("lamp." + k, lamp[k], light[k], 1e-5)
        if i and (i == len(actions) or cfg["sequence"] == "mixed" and i % 20 == 0):
            endpoints.append(
                dict(
                    step=i,
                    position_mm=float(
                        np.linalg.norm(actual[:3, 3] - initial[:3, 3]) * 1000
                    ),
                    rotation_deg=angle(actual, initial),
                    focus_mm=abs(frame["focus_distance"] - base["focus_distance"])
                    * 1000,
                    meter_ev=abs(
                        obs["camera"]["meter_deviation_ev"]
                        - sdk[0]["camera"]["meter_deviation_ev"]
                    ),
                    identical_pixels=obs["pixels"] == sdk[0]["pixels"],
                )
            )
    resources = None
    if "resources" in sdk[0]:
        resources = summarize(out, sdk, raw)
        for k, v in resources["cleanup"].items():
            check(k, v, True)
    return dict(
        resources=resources,
        status="fail" if counts else "pass",
        steps=len(actions),
        checks=total,
        failed=dict(counts),
        examples=errors,
        maximum_errors=deviation,
        endpoints=endpoints,
    )
