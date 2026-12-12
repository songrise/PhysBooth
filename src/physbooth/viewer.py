"""Make a self-contained, offline browser for a validated recording and its replay."""

import json
from base64 import b64encode
from io import BytesIO
from pathlib import Path

from PIL import Image

from .archive import CAPTURES, image_path, read_recording, require
from .playback import _compare
from .viewfinder import _draw_spot_overlay, status_bar


def _embed(source, event):
    if "image" not in event:
        return None
    with Image.open(image_path(source, event)) as img:
        img.thumbnail((1600, 1200), Image.Resampling.LANCZOS)
        buf = BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=94, subsampling=0)
    return "data:image/jpeg;base64," + b64encode(buf.getvalue()).decode("ascii")


def _png(img):
    buf = BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + b64encode(buf.getvalue()).decode("ascii")


def _overlay(event):
    camera = event["camera"]
    if not camera:
        return None
    w, h = event["size"]
    width = min(1440, max(640, w))
    out = {"header": _png(status_bar(camera, width))}
    if camera.get("meter_overlay", {}).get("visible"):
        with Image.new("RGBA", (width, min(2160, round(h * width / w)))) as layer:
            _draw_spot_overlay(layer, 0, camera)
            out["spot"] = _png(layer)
    return out


def _frames(source, ops):
    # Map each revision to its closest captured ancestor and the intervening commands.
    checkpoints = {}
    parent, actions = None, []
    labels = {}
    frames = []
    for op in ops:
        kind = op["op"]
        if kind == "save":
            checkpoints[op["checkpoint"]] = (parent, actions)
            labels[op["checkpoint"]] = f"C{len(labels) + 1:02d}"
        if kind == "restore":
            parent, actions = checkpoints[op["checkpoint"]]
            actions = [
                *actions,
                dict(action="restore", params={"checkpoint": labels[op["checkpoint"]]}),
            ]
        if kind == "set_task":
            actions = [*actions, dict(action="set_task", params={"name": op["task"]})]
        actions = actions + op.get("actions", [])
        if kind in CAPTURES:
            frame = dict(
                id=op["capture_id"],
                parent=parent,
                operations=actions,
                kind=op["kind"],
                camera=op["camera"],
                task=op["task"],
                ms=op["duration_ms"],
                size=op["size"],
                src=_embed(source, op),
                bar=_overlay(op),
                checkpoints=[],
            )
            parent, actions = len(frames), []
            frames.append(frame)
        elif kind == "save" and parent is not None and not actions:
            frames[parent]["checkpoints"].append(labels[op["checkpoint"]])
    return frames


def visualize(source, output, *, comparison=None):
    """Write an offline HTML file. Captions and verification come from the events."""
    source = Path(source).resolve()
    manifest, ops, skipped = read_recording(source)
    cfg = manifest["config"]
    frames = _frames(source, ops)
    data = dict(
        scene=cfg["scene"],
        actor=cfg["actor"],
        device=manifest["device"],
        version=manifest["sdk"],
        seed=cfg["seed"],
        frames=frames,
        skipped=len(skipped),
        restores=sum(e["op"] == "restore" for e in ops),
    )
    if comparison is not None:
        other = Path(comparison).resolve()
        m, actual, _ = read_recording(other)
        report = json.loads((other / "replay.json").read_text())
        require(
            report["source_session"] == manifest["session_id"]
            and report["replay_session"] == m["session_id"]
            and m["hashes"] == manifest["hashes"]
            and m["config"] == cfg,
            "Unrelated replay",
        )
        checks, diffs = _compare(source, other, ops, actual)
        data["metadata_match"] = not diffs and all(c["camera_match"] for c in checks)
        captures = [o for o in actual if o["op"] in CAPTURES]
        for frame, capture, check in zip(frames, captures, checks):
            frame["replay"] = (
                _embed(other, capture)
                if frame["src"] is None
                or not check["rgb_exact"]
                or manifest["image_format"] != "png"
                else frame["src"]
            )
            # Identical originals can share their JPEG in the offline page.
            if frame["replay"] is not None and frame["replay"] == frame["src"]:
                frame["replay"] = "same"
            if not check["camera_match"]:
                frame["replayBar"] = _overlay(capture)
            frame["check"] = check
            frame["replay_ms"] = capture["duration_ms"]
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    html = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    output = Path(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("x", encoding="utf-8") as f:
        f.write(html.replace("__PB_DATA__", payload))
    return output
