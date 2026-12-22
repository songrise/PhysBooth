"""Validate a closed recording before trusting its operation order or image paths."""

import json
from pathlib import Path

from .protocol import VERSION, validate
from . import __version__
from .recording import SCHEMA, SUPPORT_VERSION, file_hash
from .tasks import Task

OPS = {
    "initialize",
    "set_task",
    "apply",
    "step",
    "observe",
    "shoot",
    "save",
    "release",
    "restore",
}
CAPTURES = {"observe", "step", "shoot"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def image_path(root, event):
    """Only allow the recorder's fixed path layout, including in the offline viewer."""
    filename = event["image"]
    capture = f"{event['seq']:06d}"
    require(
        filename in {f"captures/{capture}/image.{fmt}" for fmt in ("png", "jpg")},
        "Invalid capture path",
    )
    path = (root / filename).resolve(strict=True)
    require(path.is_relative_to(root.resolve()), "Capture outside recording")
    return path


def read_recording(source):
    root = Path(source)
    summary = _read(root / "summary.json")
    manifest = _read(root / "manifest.json")
    require(
        manifest.get("schema") == SCHEMA
        and manifest.get("sdk") in (__version__, "0.3.0")  # 0.3.1 adds optional provenance only
        and manifest.get("protocol") == VERSION
        and manifest.get("support_version") == SUPPORT_VERSION,
        "Unsupported recording format. Record a new session with the current SDK.",
    )
    for key, file in (
        ("manifest_sha256", "manifest.json"),
        ("events_sha256", "events.jsonl"),
    ):
        require(
            summary.get(key) == file_hash(root / file),
            f"Checksum mismatch for {file}",
        )
    require(manifest["session_id"] == summary["session_id"], "Session mismatch")
    with (root / "events.jsonl").open(encoding="utf-8") as f:
        events = [json.loads(line) for line in f]
    require(
        len(events) == summary["events"]
        and events
        and events[0]["event"] == "session.started"
        and events[-1]["event"] == "session.closed",
        "Incomplete recording",
    )
    pending = state = stage = None
    live = {}
    released = {}
    ops = []
    skipped = []
    generation = 0
    last = 0
    for index, e in enumerate(events, 1):
        require(
            e["session_id"] == manifest["session_id"]
            and e["schema"] == SCHEMA
            and e["index"] == index,
            "Event sequence mismatch",
        )
        op, status = e["event"].split(".")
        if op == "session":
            require(
                status in ("started", "prepared", "launched", "closed"),
                "Failed session",
            )
            if status == "prepared":
                require(e["hashes"] == manifest["hashes"], "Inconsistent assets")
                require(e.get("scene_version") == manifest.get("scene_version"),
                        "Inconsistent recorded scene version")
            continue
        seq = e["seq"]
        if op == "staging":
            require(not pending and type(seq) is int, "Invalid staging envelope")
            if status == "started":
                require(
                    stage is None and seq > last and e["state_before"] == state,
                    "Invalid staging start",
                )
                stage = e
                last = seq
            else:
                require(
                    stage
                    and stage["seq"] == seq
                    and status in ("completed", "failed")
                    and e["state_before"] == stage["state_before"]
                    and e["state_after"] == state,
                    "Unmatched staging event",
                )
                if status == "completed":
                    require(
                        ops
                        and ops[-1]["op"] == "apply"
                        and ops[-1].get("stage_seq") == seq
                        and ops[-1]["seq"] == e["apply_seq"],
                        "Missing staged pose",
                    )
                else:
                    require(
                        state == stage["state_before"] and not e.get("fatal"),
                        "Unconfirmed staging failure",
                    )
                stage = None
            continue
        if stage:
            require(op == "apply", "Unexpected operation during staging")
        require(
            op in OPS and op == e["op"] and type(seq) is int and seq > last,
            f"Unsupported operation at event {index}",
        )
        require(e["state_before"] == state, f"Disconnected branch at request {seq}")
        if status == "requested":
            require(not pending, "Unresolved request")
            pending = e
            continue
        if status == "rejected":
            # These are host rejections, before a packet is sent. A released
            # checkpoint must refer to the same validated release and branch.
            code = e.get("code")
            cp = e.get("checkpoint")
            checkpoint_rejection = op in ("restore", "release") and (
                (code == "CHECKPOINT_UNKNOWN" and cp is None and e.get("target_state") is None)
                or (code == "CHECKPOINT_EXPIRED" and isinstance(cp, str)
                    and cp in released and e.get("target_state") == released[cp])
            )
            parameter_rejection = op in ("apply", "step") and code in (
                "OUT_OF_RANGE", "INVALID_PARAMETER", "UNSUPPORTED_VALUE",
            )
            require(
                not pending and not e.get("fatal") and not e.get("rolled_back")
                and (code == "INVALID_REQUEST" or parameter_rejection or checkpoint_rejection),
                "Unclear rejection",
            )
            skipped.append(seq)
            last = seq
            continue
        require(
            pending and pending["seq"] == seq and pending["op"] == op, "Missing request"
        )
        req, pending = pending, None
        last = seq
        if status == "failed" and not e.get("fatal"):
            # Session.dispatch rejects an old-generation handle before load().
            # Confirm it from the validated history, never from the error alone.
            checkpoint = req.get("checkpoint")
            rejected_restore = (
                op == "restore" and e.get("code") == "CHECKPOINT_TASK_MISMATCH"
                and isinstance(checkpoint, str) and checkpoint in live
                and req.get("target_state") == live[checkpoint][0]
                and live[checkpoint][1] != generation
            )
            if (op in ("step", "apply", "set_task") and e.get("rolled_back") is True) or rejected_restore:
                skipped.append(seq)
                continue
        require(
            status == "completed",
            f"Unconfirmed outcome at request {seq}. Replay stopped.",
        )
        for key in ("actions", "checkpoint", "target_state", "new_task"):
            if key in req:
                require(req[key] == e[key], f"Mismatched {key} at request {seq}")
        if op in ("step", "apply"):
            validate(e["actions"])
        if op == "initialize":
            require(not ops, "Unexpected reinitialization")
            require(
                (e["blender"], e["device"])
                == (manifest["blender"], manifest["device"]),
                "Runtime mismatch",
            )
        if op == "set_task":
            require(isinstance(e["new_task"], dict), "Expected inline task")
            Task.parse(e["new_task"])
            generation += 1
        if op == "save":
            require(e["checkpoint"] == f"C{seq:06d}", "Invalid checkpoint")
            live[e["checkpoint"]] = (state, generation)
        elif op in ("restore", "release"):
            cp = e["checkpoint"]
            require(
                cp in live and e["target_state"] == live[cp][0], "Unknown checkpoint"
            )
            if op == "restore":
                require(live[cp][1] == generation, "Restore across task switch")
                state = live[cp][0]
            else:
                released[cp] = live.pop(cp)[0]
        elif op != "apply" or e["actions"]:
            state = f"S{seq:06d}"
        require(e["state_after"] == state, "Invalid state transition")
        if op in CAPTURES:
            require(
                e["capture_id"] == f"{seq:06d}" and len(e["rgb_sha256"]) == 64,
                "Invalid capture reference",
            )
            if "image" in e:
                path = image_path(root, e)
                require(file_hash(path) == e.get("file_sha256"), "Capture checksum mismatch")
        ops.append(e)
    require(
        not pending
        and not stage
        and [e["op"] for e in ops[:2]] == ["initialize", "observe"],
        "Incomplete reset or unresolved request",
    )
    require(
        sum(e["op"] in CAPTURES for e in ops) == summary["captures"],
        "Capture count mismatch",
    )
    return manifest, ops, skipped
