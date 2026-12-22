# SPDX-License-Identifier: Apache-2.0
"""Synchronous host client. One Blender process per session, no network listener."""

import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from PIL import Image

from ._progress import blender_progress
from ._runtime import blender_executable
from .catalog import SceneCatalog, SceneError, SceneInfo, SceneOptions, ShotPreset, conflicting_props
from .controls import Actor, Camera, Lighting
from .errors import RequestError, SimulationError
from .equipment import PROFILES, Equipment
from .profiling import request_stats
from .protocol import VERSION, encode, receive, validate, validate_timeout
from .recording import EventStream, Recorder, digest
from .pose import PoseCorrection, Rokoko
from .rendering import resolve_samples
from .simulation import SimulationConfig
from .tasks import ObservationPolicy, Task, config


@dataclass(frozen=True)
class Observation:
    image: Image.Image
    camera: dict
    results: list
    scene_options: SceneOptions | None = None

    @property
    def viewfinder(self):
        """A display copy with camera status and visible spot target when permitted."""
        from .viewfinder import viewfinder

        return viewfinder(self.image, self.camera)


class _MissingBot(FileNotFoundError):
    code = "ACTOR_NOT_INSTALLED"

    def __init__(self, name, path):
        command = f"python -m physbooth setup {name.lower()}"
        self.diagnostic = f"{name} is not installed. Run {command} with the same asset root."
        root = shlex.quote(str(path.parent.parent))
        super().__init__(f"{name} is missing at {path}. Run {command} --assets {root}")


def _asset(root, group, name, extension=".blend"):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("An asset identifier is required")
    path = root / group / (name + extension)
    if not path.is_file():
        if group == "human" and name in ("XBot", "YBot"):
            raise _MissingBot(name, path)
        raise FileNotFoundError(path)
    return path.resolve(strict=True)


def _snapshot_asset(path, directory, name, hashes):
    # Resolve the *input* only. No Blender process opens a library scene in place.
    target = directory / name
    with path.open("rb") as source, target.open("xb") as output:
        if hashes is None:
            shutil.copyfileobj(source, output, length=4 << 20)
        else:
            sha = hashlib.sha256()
            while chunk := source.read(4 << 20):
                sha.update(chunk)
                output.write(chunk)
            hashes[name] = sha.hexdigest()
    return str(target)


class PhysBooth:
    """Local, trusted host session. reset() starts a fresh private scene."""

    def __init__(
        self,
        scene="studio",
        *,
        actor="mannequin",
        initial_placement="deferred",
        initial_pose=None,
        props=(),
        camera="sony_a7",
        equipment=None,
        simulation=None,
        task="joint",
        observation="photographic",
        initial_state=None,
        device="cpu",
        seed=0,
        width=640,
        preview_preset="standard",
        final_preset="high",
        samples=None,
        final_samples=None,
        initial_viewport=None,
        camera_name=None,
        lighting_condition=None,
        assets=None,
        blender=None,
        work_root=None,
        timeout=300,
        threads=4,
        handheld_blur=None,
        motion_blur=None,
        staging=None,
        correction=None,
        retargeter=None,
        stage_provider=None,
        pose_provider=None,
    ):
        if timeout is not None:
            validate_timeout(timeout)
        samples = resolve_samples(preview_preset, samples, final=False)
        final_samples = resolve_samples(final_preset, final_samples, final=True)
        for key, value, lo, hi in (
            ("width", width, 64, 8192),
            ("samples", samples, 1, 4096),
            ("final_samples", final_samples, 1, 4096),
            ("threads", threads, 1, 256),
            ("seed", seed, 0, 2147483647),
        ):
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(f"{key} must be an integer in [{lo}, {hi}]")
        if device not in {"cpu", "gpu", "cuda"}:
            raise ValueError("device must be cpu, gpu or cuda")
        if camera not in PROFILES:
            raise ValueError(f"Unknown camera body {camera!r}. Choose from {PROFILES}")
        self._simulation = SimulationConfig.parse(
            simulation, handheld_blur=handheld_blur, motion_blur=motion_blur
        )
        self.equipment = Equipment.parse(equipment)
        kit = self.equipment.resolve(camera)
        kit["settings"] = self._simulation.capture_settings(kit["settings"])
        if kit["settings"]["noise"] != self._simulation.noise:
            # Record the effective hardware behavior for inspection and replay.
            self._simulation = replace(self._simulation, noise=kit["settings"]["noise"])
        if not self._simulation.isp:
            if "white_balance" in kit["initial"]:
                raise ValueError("Initial white balance requires simulation.isp=True")
            kit["camera"].pop("white_balance", None)
        if initial_placement not in ("deferred", "standing"):
            raise ValueError("initial_placement must be 'deferred' or 'standing'")
        if initial_placement == "standing" and actor is None:
            raise ValueError("initial_placement='standing' requires an actor")
        self._task = Task.parse(task)
        obs = ObservationPolicy(observation)
        if initial_state is None:
            initial_state = []
        elif not isinstance(initial_state, list):
            initial_state = config(initial_state, "initial_state")["actions"]
        if initial_pose is not None:
            if actor is None or initial_placement != "deferred":
                raise ValueError("initial_pose requires an actor and deferred placement")
            # One canonical action for initialization, live control and replay.
            initial_state = [
                {"action": "apply_pose_preset", "params": {"preset": initial_pose, "props": props}},
                *initial_state,
            ]
        elif not isinstance(props, (list, tuple)) or props:
            initial_state = [{"action": "set_props", "params": {"props": props}}, *initial_state]
        validate(initial_state)
        if staging is not None:
            from .staging import Staging

            if (
                not isinstance(staging, Staging)
                or stage_provider is not None
                or pose_provider is not None
            ):
                raise ValueError("Use Staging or legacy callbacks separately")
            if actor != "smplx" and retargeter is None:
                raise ValueError("Staging requires actor='smplx' or a retargeter")
        if retargeter is not None and (
            not isinstance(retargeter, Rokoko) or actor in (None, "smplx", "mannequin")
        ):
            raise ValueError("Rokoko requires a mapped target character")
        if isinstance(correction, dict):
            correction = PoseCorrection(**correction)
        if correction is None:
            correction = PoseCorrection()
        if not isinstance(correction, PoseCorrection):
            raise TypeError("Expected PoseCorrection")
        self._staging = staging._session() if staging is not None else None
        self._config = dict(
            initial_placement=initial_placement,
            correction=asdict(correction),
            retargeter="rokoko" if retargeter is not None else None,
            equipment=kit,
            observation=obs.value,
            initial_state=json.loads(json.dumps(initial_state, allow_nan=False)),
            camera_name="MainCamera" if camera_name is None else camera_name,
            seed=seed,
            width=width,
            preview_preset=preview_preset,
            final_preset=final_preset,
            samples=samples,
            final_samples=final_samples,
            device="cpu" if device == "cpu" else "gpu",
            threads=threads,
        )
        self._catalog = SceneCatalog(assets)
        self._assets = self._catalog.assets
        self._requested_initial_viewport = initial_viewport
        self._requested_camera = camera_name
        self._requested_lighting = lighting_condition
        self._selection = None
        self._scene, self._actor = scene, actor
        self._blender = blender or os.environ.get("PHYSBOOTH_BLENDER")
        self._root = Path(
            work_root or os.getenv("PHYSBOOTH_WORK_ROOT") or tempfile.gettempdir()
        ).resolve()
        self._lock = threading.RLock()
        self._timeout = timeout
        self._process = self._stream = self._socket = self._temp = None
        self.stage_provider, self.pose_provider = stage_provider, pose_provider
        self.camera, self.lighting, self.actor = (
            Camera(self),
            Lighting(self),
            Actor(self),
        )
        self._camera = camera
        self._listeners = []
        self._expected_hashes = None
        self._events = None
        self._seq = 0
        self.capabilities = {}
        self.planner = PlannerView(self)

    @property
    def simulation(self) -> SimulationConfig:
        return self._simulation

    @classmethod
    def from_preset(cls, shot: ShotPreset, **overrides):
        """Resolve one host recipe. Explicit settings, including empty props, win."""
        if not isinstance(shot, ShotPreset):
            raise TypeError("Expected a ShotPreset")
        return cls(**(asdict(shot) | overrides))

    @classmethod
    def from_config(cls, source, **host_options):
        """Load one declarative experiment. Paths to executables and callbacks stay host-only."""
        spec = config(source, "experiment")
        allowed = {
            "scene",
            "camera",
            "actor",
            "camera_name",
            "initial_viewport",
            "initial_placement",
            "initial_pose",
            "props",
            "lighting_condition",
            "equipment",
            "simulation",
            "task",
            "observation",
            "initial_state",
            "seed",
            "preview_preset",
            "final_preset",
            "samples",
            "final_samples",
        }
        if set(spec) - allowed:
            raise ValueError(f"Unknown experiment fields: {set(spec) - allowed}")
        return cls(**{**spec, **host_options})

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def attach(self, listener):
        """Attach a host-only Recorder or an object with on_event(dict) before reset."""
        with self._lock:
            if self._events is not None:
                raise RuntimeError("Attach before reset()")
            if not isinstance(listener, Recorder) and not callable(
                getattr(listener, "on_event", None)
            ):
                raise TypeError("Expected Recorder or on_event(event)")
            if listener in self._listeners:
                raise ValueError("Already attached")
            self._listeners.append(listener)
            return listener

    def _resolve_scene(self):
        selected = self._catalog._resolve(
            self._scene, self._requested_camera, self._requested_lighting,
            initial_viewport=self._requested_initial_viewport, actor=self._actor,
        )
        for record in self._config["initial_state"]:
            if record["action"] not in ("apply_pose_preset", "set_props"):
                continue
            args = record["params"]
            if record["action"] == "apply_pose_preset" and args["preset"] not in selected.poses:
                raise SceneError("POSE_UNAVAILABLE",
                                 f"Choose a pose for {self._scene}/{self._actor} from {tuple(selected.poses)}")
            if set(args.get("props", ())) - selected.props.keys():
                raise SceneError("PROP_UNAVAILABLE",
                                 f"Choose installed props for this scene and actor from {tuple(selected.props)}")
            if conflicting_props(args.get("props", ()), selected.props):
                raise SceneError("PROP_CONFLICT", "Selected props require the same joint or anchor.")
        return selected

    @property
    def scene_info(self) -> SceneInfo:
        """Host metadata, pinned for the life of an active worker."""
        return (self._selection or self._resolve_scene()).info

    @property
    def scene_options(self) -> SceneOptions:
        """Semantic initial choices, pinned until the session closes."""
        return (self._selection or self._resolve_scene()).options

    @property
    def initial_viewport(self):
        return self.scene_options.initial_viewport

    @property
    def lighting_condition(self):
        return (self._selection or self._resolve_scene()).lighting

    def validate(self, *, blender=False) -> SceneInfo:
        """Check scene selection and assets. Optionally bind a private scene without a capture."""
        with self._lock:
            if self._process is not None:
                raise RuntimeError("Validate before reset() or after close()")
            selection = self._resolve_scene()
            if self._actor not in (None, "mannequin", "smplx"):
                _asset(self._assets, "human", self._actor)
            if not blender:
                return selection.info
            self._selection = selection
            try:
                self._seq = 0
                self._events = EventStream([], self._description())
                self._start()
                cameras = self._call("inspect_scene")
                if selection.info.cameras_indexed:
                    missing = set(selection.info.cameras) - set(cameras)
                    if missing:
                        raise SceneError(
                            "CAMERA_NOT_FOUND",
                            f"Unusable declared cameras: {sorted(missing)}",
                        )
                    return selection.info
                return replace(
                    selection.info, cameras=tuple(cameras), cameras_indexed=True
                )
            finally:
                self.close()

    def _description(self):
        eq = self.equipment
        equipment = (
            None
            if eq.unrestricted
            else dict(
                camera=eq.camera, lens=eq.lens, filters=eq.filters,
                flash=eq.flash, lights=eq.inventory()
            )
        )
        # Only explicit host camera overrides use a raw Blender name.
        if self._requested_camera is not None:
            start = {"camera_name": self._requested_camera}
        else:
            start = {"initial_viewport": self._requested_initial_viewport or "default"}
        return dict(
            scene=self._scene,
            actor=self._actor,
            camera=self._camera,
            task=self._task.to_dict(),
            simulation=asdict(self.simulation),
            equipment=equipment,
            **{
                k: v
                for k, v in self._config.items()
                if k not in ("equipment", "camera_name")
            },
            **start,
            lighting_condition=self._selection.lighting
            if self._selection
            else self._requested_lighting,
        )

    def _prepare(self, folder):
        from ._asset_state import library_lock

        with library_lock(self._assets):
            if self._selection.info.id != "studio" and self._selection != self._resolve_scene():
                raise ValueError("Scene metadata changed during setup. Reset the session.")
            return self._prepare_locked(folder)

    def _prepare_locked(self, folder):
        selected = self._selection
        config = dict(
            self._config,
            task=self._task.to_dict(),
            camera_name=selected.camera,
            lighting_condition=selected.lighting,
            dual_lighting_default=(
                selected.info.default_lighting if len(selected.info.lighting_conditions) == 2 else None
            ),
        )
        config["diagnostics"] = any(
            isinstance(x, Recorder) and x.diagnostics for x in self._events.listeners
        )
        self._stage_diagnostics = config["diagnostics"]
        self._stage_images = any(
            isinstance(x, Recorder) and x.diagnostics and x.images == "all"
            for x in self._events.listeners
        )
        config["profiling"] = self._events.profiling
        hashes = (
            {} if self._events.listeners or self._expected_hashes is not None else None
        )
        # Fail before copying a potentially large scene into the session.
        actor = None
        if self._actor not in (None, "mannequin", "smplx"):
            actor = _asset(self._assets, "human", self._actor)
        if selected.path is not None:
            config["scene_file"] = _snapshot_asset(
                selected.path, folder, "input.blend", hashes
            )
            config["scene_origin"] = str(selected.path.parent)
            config["scene_id"] = selected.info.id
            config["scene_version"] = selected.info.version
            if selected.rules is not None:
                config["collision_rules"] = selected.rules
        if selected.support_xyz is not None:
            config["default_support_xyz"] = selected.support_xyz
        if selected.poses or selected.props:
            config["pose_presets"] = selected.poses
            config["prop_bindings"] = selected.props
            if hashes is not None:
                hashes["pose_presets"] = digest(selected.poses)
                hashes["prop_bindings"] = digest(selected.props)
            config["prop_files"] = {
                key: _snapshot_asset(_asset(self._assets, "props", key, ".json.gz"),
                                     folder, f"prop-{key}.json.gz", hashes)
                for key in selected.props
            }
        config["actor"] = self._actor
        config["allow_staging_views"] = self._staging is not None
        if actor is not None:
            config["actor_file"] = _snapshot_asset(
                actor, folder, "subject.blend", hashes
            )
        if hashes is not None:
            from . import _lens_psf, _lens_shading

            lens_id = config["equipment"]["settings"]["lens"]["profile"]
            hashes["lens_shading"] = digest(_lens_shading.calibration_signature(lens_id))
            hashes["lens_psf"] = digest(_lens_psf.calibration_signature(lens_id))
            hashes["equipment"] = digest(config["equipment"])
            hashes["collision_rules"] = digest(config.get("collision_rules"))
            selection = dict(
                info=asdict(selected.info),
                camera=selected.camera,
                lighting=selected.lighting,
            )
            if selected.info.version is None:
                # Preserve existing digests for the studio and unversioned scenes.
                selection["info"].pop("version")
            if selected.support_xyz is not None:
                selection["default_support_xyz"] = selected.support_xyz
            hashes["scene_selection"] = digest(selection)
            if self._expected_hashes is not None and hashes != self._expected_hashes:
                if hashes["lens_shading"] != self._expected_hashes.get("lens_shading"):
                    raise ValueError("Lens shading calibration mismatch. Replay with the original SDK checkout.")
                if hashes["lens_psf"] != self._expected_hashes.get("lens_psf"):
                    raise ValueError("Lens PSF calibration mismatch. Replay with the original SDK checkout.")
                raise ValueError(
                    "Asset, scene selection, collision rules or equipment checksum mismatch"
                )
            from ._asset_state import provenance

            self._events.emit(
                "session.prepared", seq=0, hashes=hashes, scene_version=selected.info.version,
                asset_source=provenance(self._assets, selected.info.id, hashes),
            )
        (folder / "session.json").write_text(json.dumps(config, allow_nan=False))

    def _start(self):
        binary = blender_executable(self._blender)
        self._root.mkdir(parents=True, exist_ok=True)
        self._temp = tempfile.TemporaryDirectory(dir=self._root, prefix="physbooth-")
        folder = Path(self._temp.name)
        self._prepare(folder)
        client, child = socket.socketpair()
        self._socket = client
        with child, (folder / "worker.log").open("wb") as log:
            client.settimeout(self._timeout)
            self._stream = client.makefile("rb")
            threads = str(self._config["threads"])
            env = {
                key: value
                for key, value in os.environ.items()
                if key
                in {
                    "PATH",
                    "HOME",
                    "LANG",
                    "LD_LIBRARY_PATH",
                    "CUDA_VISIBLE_DEVICES",
                    "NVIDIA_VISIBLE_DEVICES",
                    "CUDA_CACHE_PATH",
                    "OPTIX_CACHE_PATH",
                    "XDG_CACHE_HOME",
                    "PHYSBOOTH_SMPLX_DATA",
                    "PHYSBOOTH_ROKOKO_ADDON",
                }
            }
            env.update(
                TMPDIR=str(folder),
                TEMP=str(folder),
                TMP=str(folder),
                BLENDER_USER_CONFIG=str(folder / "config"),
                PYTHONDONTWRITEBYTECODE="1",
                PHYSBOOTH_BLENDER_THREADS=threads,
                PHYSBOOTH_BLENDER_DEVICE=self._config["device"],
                OPENBLAS_NUM_THREADS="1",
                OMP_NUM_THREADS=threads,
            )
            worker = Path(__file__).resolve().with_name("worker.py")
            cmd = [
                str(Path(binary).resolve()),
                "--background",
                "--factory-startup",
                "-Y",
                "-t",
                threads,
                "--python-exit-code",
                "1",
                "--python",
                str(worker),
                "--",
                str(child.fileno()),
            ]
            self._process = subprocess.Popen(
                cmd,
                cwd=folder,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                pass_fds=(child.fileno(),),
            )

    def _call(self, op, **fields):
        with self._lock:
            if self._process is None:
                if op in ("apply", "step"):
                    validate(fields["actions"])
                raise SimulationError("Call reset() before interacting with a session")
            events = self._events
            self._seq += 1
            seq = self._seq
            stage = events.stage if op in ("staging_views", "apply") else None
            tracked = op not in ("schemas", "status", "staging_views", "inspect_scene")
            started = time.monotonic()

            exchange = image_ms = 0.0
            worker_stats = {}

            def timing():
                ms = elapsed()
                if events.profiling and stage is not None:
                    parent = (
                        "staging.render_views"
                        if op == "staging_views"
                        else "staging.apply"
                    )
                    stage.workers.append(
                        (parent, request_stats(worker_stats, ms, exchange, image_ms))
                    )
                    return dict(duration_ms=ms)
                if events.profiling:
                    return dict(
                        duration_ms=ms,
                        profile=request_stats(worker_stats, ms, exchange, image_ms),
                    )
                return dict(duration_ms=ms)

            def elapsed():
                return round(1000 * (time.monotonic() - started), 3)

            def failure(code, kind="failed", fatal=False, rolled_back=False, **diagnostics):
                events.error = True
                if not tracked and not fatal:
                    if stage is not None:
                        timing()
                    return
                events.emit(
                    op + "." + kind,
                    seq=seq,
                    op=op,
                    code=code,
                    fatal=fatal,
                    rolled_back=rolled_back,
                    **diagnostics,
                    state_before=events.state,
                    **timing(),
                )
                if fatal:
                    if stage is not None:
                        stage.fatal = True  # finalize the stage first
                    else:
                        self.close()

            details = {}
            if stage is not None and op == "apply":
                stage.details["apply_seq"] = seq
                details["stage_seq"] = stage.seq
            try:
                if op in ("apply", "step"):
                    validate(fields["actions"])
                    details["actions"] = fields["actions"]
                if op == "set_task":
                    details["new_task"] = fields["task"]
                if "handle" in fields:
                    handle = fields["handle"]
                    if type(handle) is not str or not re.fullmatch(
                        "[0-9a-f]{32}", handle
                    ):
                        raise RequestError(
                            "Expected a checkpoint handle from save_state()", parameter="handle"
                        )
                    if handle not in events.handles:
                        released = events.released.get(handle)
                        code = "CHECKPOINT_EXPIRED" if released else "CHECKPOINT_UNKNOWN"
                        why = "Checkpoint already released" if released else "Unknown session checkpoint"
                        info = dict(operation=op, parameter="handle")
                        if released:
                            details.update(checkpoint=released[0], target_state=released[1])
                        failure(code, "rejected", diagnostic=why, details=info, **details)
                        raise SimulationError(why, code=code, seq=seq, details=info)
                    cp, target = events.handles[handle]
                    details.update(checkpoint=cp, target_state=target)
                packet = encode(dict(version=VERSION, seq=seq, op=op, **fields))
            except RequestError as exc:
                exc.seq = seq
                failure(exc.code, "rejected", diagnostic=str(exc),
                        action_index=exc.action_index, details=exc.details)
                raise
            except (ValueError, TypeError):
                failure("INVALID_REQUEST", "rejected")
                raise
            if tracked:
                events.emit(
                    op + ".requested",
                    seq=seq,
                    op=op,
                    state_before=events.state,
                    **details,
                )
            try:
                sending = time.monotonic()
                with blender_progress(
                    Path(self._temp.name), self._scene, self._config["device"], op, seq
                ):
                    self._socket.sendall(packet)
                    message = receive(self._stream)
                exchange = (time.monotonic() - sending) * 1000
                worker_stats = message.pop("profile", {})
                if (
                    message.get("seq") != seq
                    or message.get("version") != VERSION
                    or type(message.get("ok")) is not bool
                ):
                    raise ConnectionError("Mismatched response")
            except Exception:
                exchange = (time.monotonic() - sending) * 1000
                failure("SESSION_LOST", "unknown", fatal=True)
                raise SimulationError(
                    "Session lost. Action outcome unknown.",
                    code="SESSION_LOST",
                    seq=seq,
                ) from None
            if not message["ok"]:
                code = message["error"]
                rollback = message.get("rolled_back", False)
                diagnostics = {}
                if message.get("light_placements"):
                    diagnostics["light_placements"] = message["light_placements"]
                if "details" in message:
                    diagnostics.update(
                        action_index=message.get("action_index"), diagnostic=message["diagnostic"],
                        details=message["details"],
                    )
                failure(code, fatal=message.get("fatal", False), rolled_back=rollback, **diagnostics)
                why = (
                    "Invalid action or unavailable operation"
                    if code == "INVALID_ACTION"
                    else "Simulation execution failed"
                )
                if "diagnostic" in diagnostics:
                    why = diagnostics["diagnostic"]
                    if diagnostics["action_index"] is not None:
                        why = f"actions[{diagnostics['action_index']}] {why}"
                if code == "LIGHT_PLACEMENT_BLOCKED":
                    why = "No clear position for portable lighting"
                if op in ("initialize", "inspect_scene"):
                    why = f"{self._scene} ({self._selection.camera}): {message.get('diagnostic', why)}"
                raise SimulationError(
                    f"{why} ({op} #{seq})", code=code, seq=seq, rolled_back=rollback,
                    action_index=diagnostics.get("action_index"), details=diagnostics.get("details"),
                )
            image = None
            if "image" in message:
                try:
                    read_started = time.monotonic()
                    with Image.open(Path(self._temp.name) / message["image"]) as img:
                        image = img.convert("RGB")
                    image_ms = 1000 * (time.monotonic() - read_started)
                except Exception:
                    failure("IMAGE_DELIVERY_FAILED", fatal=True)
                    raise SimulationError(
                        "Capture executed but delivery failed.",
                        code="IMAGE_DELIVERY_FAILED",
                        seq=seq,
                    ) from None
            if not tracked and stage is not None:
                timing()
            if tracked:
                metrics = timing()
                duration = metrics.pop("duration_ms")
                events.finish(
                    op,
                    seq,
                    dict(details, **metrics),
                    message,
                    image,
                    duration,
                    Path(self._temp.name),
                )
                if op == "release":
                    events.released[handle] = events.handles.pop(handle)
            if image is not None:
                return Observation(
                    image, message["camera"], message.get("results", []), self.scene_options
                )
            return message.get("result")

    def reset(self):
        with self._lock:
            self.close()
            self._seq = 0
            try:
                start = time.monotonic()
                self._selection = self._resolve_scene()
                self._events = EventStream(self._listeners, self._description())
                self._start()
                if self._events.profiling:
                    ms = 1000 * (time.monotonic() - start)
                    self._events.emit(
                        "session.launched",
                        seq=0,
                        duration_ms=ms,
                        profile={"host_ms": {"sdk.prepare": ms}},
                    )
                self.capabilities = self._call("initialize")
                return self.observe()
            except BaseException as exc:
                if isinstance(exc, SceneError) and not self._events and self._listeners:
                    self._events = EventStream(self._listeners, self._description())
                if self._events and not self._events.error:
                    self._events.error = True
                    self._events.emit(
                        "session.failed",
                        seq=self._seq,
                        code=getattr(exc, "code", "STARTUP_FAILED"),
                        fatal=True,
                        **({"diagnostic": exc.diagnostic} if isinstance(exc, _MissingBot) else {}),
                    )
                self.close()
                raise

    def set_task(self, task):
        """Host control. Preserve the live scene and session counters."""
        next_task = Task.parse(task)
        with self._lock:
            if self._process is not None:
                self.capabilities = self._call("set_task", task=next_task.to_dict())
            self._task = next_task
            return self.capabilities

    def action_schemas(self):
        """Return a fresh, state-specific schema after reset()."""
        return self._call("schemas")

    def available_actions(self):
        return list(self.action_schemas())

    @property
    def usage(self):
        """Snapshot of session counters, including the number of live checkpoints."""
        return self._call("status")["usage"]

    @property
    def task_usage(self):
        """Counters since task activation, with checkpoints counted across tasks."""
        return self._call("status")["task_usage"]

    @property
    def deployed_devices(self):
        return self._call("status")["deployed"]

    def observe(self):
        return self._call("observe")

    def shoot(self):
        return self._call("shoot")

    def apply(self, actions):
        return self._call("apply", actions=actions)

    def step(self, actions):
        return self._call("step", actions=actions)

    def save_state(self):
        return self._call("save")

    def restore_state(self, handle):
        return self._call("restore", handle=handle)

    def release_state(self, handle):
        return self._call("release", handle=handle)

    def close(self):
        with self._lock:
            if self._staging is not None:
                self._staging._close()
            if self._stream:
                self._stream.close()
                self._stream = None
            if self._socket:
                self._socket.close()
                self._socket = None
            proc, self._process = self._process, None
            if proc:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            if self._events:
                self._events.close(
                    Path(self._temp.name) if self._temp else None,
                    self._seq,
                    proc.returncode if proc else None,
                )
                self._events = None
            if self._temp:
                self._temp.cleanup()
                self._temp = None
            self.capabilities = {}
            self._selection = None


class PlannerView:
    """Narrow controller surface for cooperating Python code, not a Python security sandbox."""

    def __init__(self, env):
        self._env = env
        self.camera, self.lighting, self.actor = env.camera, env.lighting, env.actor

    def __getattr__(self, key):
        if key in ("usage", "task_usage"):
            # Differencing host travel counters would disclose individual moves.
            counts = getattr(self._env, key)
            return {k: v for k, v in counts.items() if k != "camera_travel_m"}
        if key in {
            "capabilities",
            "scene_options",
            "observe",
            "shoot",
            "apply",
            "step",
            "available_actions",
            "action_schemas",
            "deployed_devices",
            "save_state",
            "restore_state",
            "release_state",
        }:
            return getattr(self._env, key)
        raise AttributeError(key)
