"""Replay validated, committed simulator operations in a fresh local worker."""

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .archive import CAPTURES, image_path, read_recording, require
from .recording import Recorder, write_json
from .sdk import PhysBooth
from .pose import Rokoko
from .rendering import PRESETS

# Never let the archive select a local executable, callback, output or library root.
CONFIG_FIELDS = {
    "actor",
    "scene",
    "camera",
    "simulation",
    "equipment",
    "task",
    "initial_state",
    "initial_placement",
    "device",
    "threads",
    "correction",
    "retargeter",
    "lighting_condition",
    "preview_preset",
    "final_preset",
    "seed",
    "width",
    "samples",
    "final_samples",
    "observation",
}


def _check_config(manifest):
    cfg = manifest["config"].copy()
    start = "camera_name" if "camera_name" in cfg else "initial_viewport"
    require(set(cfg) == CONFIG_FIELDS | {start}, "Invalid recorded configuration")
    require(
        isinstance(manifest.get("hashes"), dict) and "scene_selection" in manifest["hashes"],
        "Missing recorded scene selection",
    )
    require(
        isinstance(cfg["correction"], dict)
        and set(cfg["correction"]) == {"anatomical", "collision", "contact"}
        and all(type(v) is bool for v in cfg["correction"].values()),
        "Invalid correction settings",
    )
    require(cfg["retargeter"] in (None, "rokoko"), "Invalid retargeter")
    cfg["retargeter"] = Rokoko() if cfg["retargeter"] else None
    require(cfg["lighting_condition"] in (None, "day", "night"), "Invalid lighting condition")
    for key in ("preview_preset", "final_preset"):
        require(isinstance(cfg[key], str) and cfg[key] in PRESETS, "Invalid render preset")
    for key in ("task", "simulation"):
        require(isinstance(cfg[key], dict), "Expected inline settings")
    require(cfg["initial_placement"] in ("deferred", "standing"), "Invalid initial placement")
    require(isinstance(cfg["initial_state"], list), "Expected inline actions")
    require(
        cfg["equipment"] is None or isinstance(cfg["equipment"], dict),
        "Expected inline equipment",
    )
    require(
        cfg["actor"] is None or isinstance(cfg["actor"], str),
        "Invalid actor identifier",
    )
    for key in ("scene", "camera", start):
        require(isinstance(cfg[key], str), "Invalid asset identifier")
    return cfg


def _execute(env, operations):
    handles = {}
    # reset already initialized the scene and returned observation one.
    for e in operations[2:]:
        op = e["op"]
        if op in ("apply", "step"):
            getattr(env, op)(e["actions"])
        elif op in ("observe", "shoot"):
            getattr(env, op)()
        elif op == "set_task":
            env.set_task(e["new_task"])
        elif op == "save":
            handles[e["checkpoint"]] = env.save_state()
        elif op == "restore":
            env.restore_state(handles[e["checkpoint"]])
        elif op == "release":
            env.release_state(handles.pop(e["checkpoint"]))
        else:
            raise ValueError("Unknown replay operation")


def _matches(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_matches(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_matches(x, y) for x, y in zip(a, b))
    if type(a) in (float, int) and type(b) in (float, int):
        return math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-5)
    return type(a) is type(b) and a == b


def _camera_matches(a, b):
    # A diagnostic EV readout is sampled from a render. Keep the normal
    # comparison for exposure controls, flash settings and every other field.
    key = "meter_deviation_ev"
    if key not in a or key not in b:
        return _matches(a, b)
    left, right = a[key], b[key]
    if type(left) not in (int, float) or type(right) not in (int, float):
        return _matches(a, b)
    return math.isclose(left, right, rel_tol=1e-5, abs_tol=1e-4) and _matches(
        {k: v for k, v in a.items() if k != key},
        {k: v for k, v in b.items() if k != key},
    )


def _compare(source, out, original, repeated):
    require(len(original) == len(repeated), "Replay operation count mismatch")
    states = {None: None}
    differences = []
    frames = []
    for old, new in zip(original, repeated):
        op = old["op"]
        require(
            op == new["op"] and states[old["state_before"]] == new["state_before"],
            "Replay branch mismatch",
        )
        require(
            states.setdefault(old["state_after"], new["state_after"])
            == new["state_after"],
            "Divergent restore",
        )
        for k in (
            "task", "usage", "actions", "receipts", "new_task", "contacts",
            "camera_movements", "light_placements",
        ):
            if not _matches(old.get(k), new.get(k)):
                differences.append(dict(seq=old["seq"], field=k))
        if op not in CAPTURES:
            continue
        require(old["size"] == new["size"], "Capture size mismatch")
        row = dict(
            source_id=old["capture_id"],
            replay_id=new["capture_id"],
            rgb_exact=old["rgb_sha256"] == new["rgb_sha256"],
            camera_match=_camera_matches(old["camera"], new["camera"]),
        )
        if old.get("image", "").endswith(".png"):
            with (
                Image.open(image_path(source, old)) as a,
                Image.open(image_path(out, new)) as b,
            ):
                delta = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
                row.update(
                    mean_abs_8bit=sum(ImageStat.Stat(delta).mean) / 3,
                    max_abs_8bit=max(t[1] for t in delta.getextrema()),
                )
        frames.append(row)
    return frames, differences


def replay(
    source,
    output_dir,
    *,
    assets=None,
    blender=None,
    work_root=None,
    timeout=600,
    strict_pixels=False,
):
    """Re-render a trusted local session. Only successful requests are executed.

    Return a comparison report. Enabling strict_pixels raises after writing the report
    if any original RGB hash differs. The source is never opened for writing.
    """
    source = Path(source).resolve()
    dest = Path(output_dir).resolve()
    require(
        not dest.is_relative_to(source), "Choose a new directory outside the recording"
    )
    if dest.exists():
        raise FileExistsError(dest)
    manifest, ops, skipped = read_recording(source)
    cfg = _check_config(manifest)
    source_info = manifest.get("asset_source") or {}
    revision = source_info.get("revision") if isinstance(source_info, dict) else None
    hint = ""
    if revision:
        import re
        if (isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision)
                and re.fullmatch("[a-z0-9_]+", cfg["scene"])):
            hint = (f" Restore with python -m physbooth setup scenes {cfg['scene']} "
                    f"--revision {revision} --assets ./historical-assets and replay with that root.")
    with PhysBooth(
        **cfg, assets=assets, blender=blender, work_root=work_root, timeout=timeout
    ) as env:
        require(env.scene_info.version == manifest.get("scene_version"),
                "Scene version mismatch. Install the recorded scene revision." + hint)
        env._expected_hashes = manifest["hashes"]
        rec = env.attach(Recorder(dest, images="all", profiling=True))
        try:
            env.reset()
        except ValueError as exc:
            if hint and "checksum mismatch" in str(exc):
                raise ValueError(str(exc) + hint) from exc
            raise
        if rec.error:
            raise rec.error
        require(
            env.capabilities["blender"] == manifest["blender"]
            and env.capabilities["device"] == manifest["device"],
            "Blender version or Cycles device changed",
        )
        _execute(env, ops)
    if rec.error:
        raise rec.error
    other, repeated, _ = read_recording(rec.path)
    frames, differences = _compare(source, rec.path, ops, repeated)
    report = dict(
        source_session=manifest["session_id"],
        replay_session=other["session_id"],
        operations=len(ops),
        skipped_requests=skipped,
        captures=frames,
        metadata_match=not differences and all(r["camera_match"] for r in frames),
        differences=differences,
        pixel_exact=all(r["rgb_exact"] for r in frames),
    )
    write_json(rec.path / "replay.json", report)
    require(
        not strict_pixels or report["pixel_exact"], "RGB mismatch. Inspect replay.json"
    )
    return report
