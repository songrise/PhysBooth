"""Optional host-side session recording. No dependency on Blender or a planner."""

import hashlib
import json
import logging
import re
import shutil
import time
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .profiling import Profiler
from .protocol import VERSION

SCHEMA = 2
SUPPORT_VERSION = 3
LOG = logging.getLogger("physbooth.session")
PRIVATE = re.compile(
    r"(?i)(?:\b(?:api[_-]?key|token|password|secret|authorization)\s*[:=]\s*.*|\b(?:sk-|Bearer\s+)[\w.-]{8,})"
)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def pixel_hash(image):
    return hashlib.sha256(image.tobytes()).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    pending = path.with_suffix(".part")
    pending.write_text(
        json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    pending.replace(path)


def append(path, value):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n")


def _log(event):
    op = event.get("op")
    name = event["event"]
    for placement in event.get("light_placements", ()):
        logging.getLogger("physbooth.lighting").info(
            "#%d %s placement %s", event["seq"], name, placement
        )
    if name.startswith("staging."):
        logger = logging.getLogger("physbooth.staging")
        logger.log(
            logging.WARNING if name == "staging.failed" else logging.INFO,
            "%s #%s · %d views · %s · %s · %.1f ms · %s",
            name,
            event["seq"],
            event["views"],
            event["lifting"],
            event.get("request_id", "-"),
            event.get("duration_ms", 0),
            event.get("phase", "-"),
        )
        return
    if name == "session.started":
        LOG.info("Starting %s · %s", event["session_id"], event["config"]["scene"])
    elif name == "session.closed":
        LOG.info("Closed %s · %s", event["session_id"], event["usage"])
    elif name == "session.failed" and event.get("diagnostic"):
        LOG.error("%s #%s · %s · %s", name, event["seq"], event["code"], event["diagnostic"])
    elif name.endswith((".failed", ".rejected", ".unknown")):
        LOG.log(
            logging.ERROR if event.get("fatal") else logging.WARNING,
            "%s #%s · %s · rollback=%s",
            name,
            event["seq"],
            event["code"],
            event.get("rolled_back"),
        )
    elif name.endswith(".requested"):
        LOG.debug("Request #%d %s", event["seq"], op)
    elif name.endswith(".completed"):
        if op == "initialize":
            logging.getLogger("physbooth.blender").info(
                "Blender %s · %s", event["blender"], event["device"]
            )
        for action in event.get("actions", []):
            key = action["action"]
            area = (
                "actor"
                if key in ("set_pose", "apply_pose_preset", "set_props", "set_subject_gaze_to_camera")
                else "lighting"
                if any(t in key for t in ("light", "reflector", "flag"))
                else "camera"
            )
            logger = logging.getLogger("physbooth." + area)
            logger.info("#%d %s", event["seq"], key)
            logger.debug("Arguments %s", action["params"])
        for move in event.get("camera_movements", ()):
            logging.getLogger("physbooth.camera").info(
                "#%d [%d] %s requested=%.6f m actual=%.6f m target_error=%.6f m limited=%s",
                event["seq"], move["action_index"], move["action"],
                move["requested_distance_m"], move["actual_distance_m"],
                move["target_error_m"], move["movement_limited"],
            )
        if "capture_id" in event:
            logging.getLogger("physbooth.capture").info(
                "%s %s · %.1f ms · %s",
                event["capture_id"],
                event["kind"],
                event["duration_ms"],
                event["size"],
            )
            logging.getLogger("physbooth.camera").debug("Readout %s", event["camera"])
        if "checkpoint" in event or op == "set_task":
            logging.getLogger("physbooth.state").info(
                "%s %s", op, event.get("checkpoint", event["task"])
            )


class EventStream:
    """One stream per reset. State IDs denote revisions, not hashes of Blender data."""

    def __init__(self, listeners, config):
        self.listeners = list(listeners)
        self.profiling = any(
            isinstance(item, Profiler)
            or (isinstance(item, Recorder) and item.profiling)
            for item in listeners
        )
        self.id = uuid.uuid4().hex
        self.task = config["task"]["name"]
        self.state = None
        self.handles = {}
        self.released = {}  # Opaque handle -> public checkpoint ID and target state.
        self.usage = {}
        self.started = time.monotonic()
        self.stage = None
        self.error = False
        self.index = 0
        self.emit(
            "session.started", seq=0, config=config, support_version=SUPPORT_VERSION
        )

    def emit(self, name, *, image=None, folder=None, **fields):
        self.index += 1
        event = dict(
            schema=SCHEMA,
            session_id=self.id,
            index=self.index,
            time=datetime.now(timezone.utc).isoformat(),
            event=name,
            task=self.task,
            **fields,
        )
        _log(event)
        for listener in self.listeners[:]:
            try:
                if isinstance(listener, Recorder):
                    listener._record(event, image, folder)
                else:
                    listener.on_event(deepcopy(event))
            except Exception as exc:
                self.listeners.remove(listener)
                if isinstance(listener, Recorder):
                    listener._failed(exc, self.id)
                LOG.error(
                    "Detached failing %s (%s). Simulation continues.",
                    type(listener).__name__,
                    type(exc).__name__,
                )

    def finish(self, op, seq, fields, reply, image, duration_ms, folder):
        old = self.state
        details = dict(fields)
        if "usage" in reply:
            self.usage = reply["usage"]
        if op == "initialize":
            details.update(
                blender=reply["result"]["blender"], device=reply["result"]["device"]
            )
        if op == "set_task":
            self.task = fields["new_task"]["name"]
        if op == "save":
            handle = reply["result"]
            self.handles[handle] = (f"C{seq:06d}", old)
            details["checkpoint"] = self.handles[handle][0]
        elif op == "restore":
            self.state = fields["target_state"]
        elif op not in ("release", "apply") or fields.get("actions"):
            self.state = f"S{seq:06d}"
        if reply.get("contacts"):
            details["contacts"] = reply["contacts"]
        if reply.get("light_placements"):
            details["light_placements"] = reply["light_placements"]
        if reply.get("camera_movements"):
            details["camera_movements"] = reply["camera_movements"]
        if reply.get("trace_error"):
            details["trace_error"] = True
        if image is not None:
            details.update(
                capture_id=f"{seq:06d}",
                kind="final" if op == "shoot" else "preview",
                camera=reply["camera"],
                size=list(image.size),
            )
        if op in ("apply", "step"):
            details["receipts"] = (
                reply.get("results", []) if op == "step" else reply["result"]
            )
        self.emit(
            op + ".completed",
            seq=seq,
            op=op,
            state_before=old,
            state_after=self.state,
            usage=self.usage,
            duration_ms=duration_ms,
            image=image,
            folder=folder,
            **details,
        )

    def close(self, folder, seq, exit_code):
        self.emit(
            "session.closed",
            seq=seq,
            usage=self.usage,
            worker_exit=exit_code,
            had_errors=self.error,
            duration_ms=round(1000 * (time.monotonic() - self.started), 3),
            folder=folder,
        )


class Recorder:
    """Durable, single-session event writer. Subsequent resets use fresh sibling directories."""

    def __init__(
        self,
        output_dir,
        *,
        images="final",
        image_format="png",
        diagnostics=False,
        worker_log="on_error",
        profiling=False,
    ):
        if images not in ("none", "final", "all") or image_format not in ("png", "jpg"):
            raise ValueError("Choose images=none|final|all and image_format=png|jpg")
        if (
            worker_log not in ("none", "on_error", "always")
            or type(diagnostics) is not bool
        ):
            raise ValueError("Invalid diagnostic options")
        if type(profiling) is not bool:
            raise ValueError("profiling must be boolean")
        self.profiling = profiling
        self._profiler = Profiler() if profiling else None
        self.output_dir = Path(output_dir).absolute()
        self.images, self.image_format = images, image_format
        self.diagnostics, self.worker_log = diagnostics, worker_log
        self.path = self.error = self._active = None

    def _failed(self, exc, session_id):
        self.error = exc
        if self._active == session_id:
            self._active = None

    def _start(self, event):
        if self._active:
            raise RuntimeError("Recorder is already in use")
        path = self.output_dir
        if path.exists():
            path = path.with_name(path.name + "-" + event["session_id"][:12])
        path.mkdir(parents=True, mode=0o700, exist_ok=False)
        self.path, self._active, self.error = path, event["session_id"], None
        self.manifest = dict(
            schema=SCHEMA,
            sdk=__version__,
            support_version=event["support_version"],
            protocol=VERSION,
            session_id=self._active,
            config=event["config"],
            started=event["time"],
            images=self.images,
            image_format=self.image_format,
        )
        self._stages = dict(attempts=0, failed=0, duration_ms=0.0)
        self._errors = 0
        self._captures = 0
        write_json(path / "manifest.json", self.manifest)

    def _record(self, event, image, folder):
        e = dict(event)
        name = e["event"]
        if name == "session.started":
            self._start(e)
            e.pop("config")
        path = self.path
        if self._profiler:
            self._profiler.on_event(e)
            if "profile" in e:
                append(
                    path / "profiling.jsonl",
                    dict(
                        seq=e["seq"],
                        event=name,
                        duration_ms=e["duration_ms"],
                        **e["profile"],
                    ),
                )
        e.pop("profile", None)
        if name == "session.prepared":
            self.manifest["hashes"] = e["hashes"]
            self.manifest["scene_version"] = e["scene_version"]
            if e.get("asset_source"):
                self.manifest["asset_source"] = e["asset_source"]
            write_json(path / "manifest.json", self.manifest)
        if name == "initialize.completed":
            self.manifest.update(blender=e["blender"], device=e["device"])
            write_json(path / "manifest.json", self.manifest)
        if image is not None:
            self._captures += 1
            root = path / "captures" / e["capture_id"]
            root.mkdir(parents=True)
            e["rgb_sha256"] = pixel_hash(image)
            if self.images in ("all", e["kind"]):
                photo = root / ("image." + self.image_format)
                if self.image_format == "png":
                    image.save(photo)
                else:
                    image.save(photo, quality=95, subsampling=0)
                e["image"] = photo.relative_to(path).as_posix()
                e["file_sha256"] = file_hash(photo)
            write_json(root / "metadata.json", e)
        append(path / "events.jsonl", e)
        diag = path / "diagnostics"
        if name in ("staging.completed", "staging.failed"):
            self._stages["attempts"] += 1
            self._stages["failed"] += int(name == "staging.failed")
            self._stages["duration_ms"] += e["duration_ms"]
        if "code" in e:
            if not e.get("child_error"):
                self._errors += 1
            diag.mkdir(exist_ok=True)
            append(diag / "errors.jsonl", e)
        if self.diagnostics and folder and name.endswith(".completed"):
            diag.mkdir(exist_ok=True)
            if image is not None:
                stem = "photo" if e["kind"] == "final" else "view"
                data = json.loads((folder / f"{stem}.png.capture.json").read_text())
                write_json(diag / (e["capture_id"] + ".json"), data)
            exposure = folder / "exposure.json"
            if exposure.exists() and not e.get("trace_error"):
                append(
                    diag / "exposure.jsonl",
                    dict(seq=e["seq"], **json.loads(exposure.read_text())),
                )
        if name == "session.closed":
            if self.diagnostics and folder and (folder / "staging").is_dir():
                shutil.copytree(
                    folder / "staging",
                    diag / "staging",
                    ignore=None
                    if self.images == "all"
                    else shutil.ignore_patterns("*.png"),
                )
            if folder and (
                self.worker_log == "always"
                or (self.worker_log == "on_error" and e["had_errors"])
            ):
                log = folder / "worker.log"
                if log.exists():
                    diag.mkdir(exist_ok=True)
                    with (
                        log.open(errors="replace") as src,
                        (diag / "worker.log").open("w") as dst,
                    ):
                        for line in src:
                            dst.write(
                                PRIVATE.sub("[redacted]", line).replace(
                                    str(folder), "<session>"
                                )
                            )
            write_json(
                path / "summary.json",
                dict(
                    session_id=self._active,
                    events=e["index"],
                    staging=self._stages,
                    manifest_sha256=file_hash(path / "manifest.json"),
                    events_sha256=file_hash(path / "events.jsonl"),
                    profiling=self._profiler.summary if self._profiler else None,
                    captures=self._captures,
                    errors=self._errors,
                    usage=e["usage"],
                    worker_exit=e["worker_exit"],
                    duration_ms=e["duration_ms"],
                ),
            )
            self._active = None
