"""Synchronous host client. One Blender process per session, no network listener."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import threading

from PIL import Image

from .controls import Actor, Camera, Lighting
from .equipment import Equipment, PROFILES
from .simulation import SimulationConfig
from .tasks import Task, ObservationPolicy, config
from .protocol import VERSION, encode, receive, validate


class SimulationError(RuntimeError):
    def __init__(self, message, *, rolled_back=False):
        super().__init__(message)
        self.rolled_back = rolled_back


@dataclass(frozen=True)
class Observation:
    image: Image.Image
    camera: dict
    results: list


def _asset(root, group, name, extension=".blend"):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("An asset identifier is required")
    path = root / group / (name + extension)
    if not path.is_file():
        raise FileNotFoundError(path)
    return path.resolve(strict=True)


def _snapshot_asset(path, directory, name):
    # Resolve the *input* only. No Blender process opens a library scene in place.
    target = directory / name
    with path.open("rb") as source, target.open("xb") as output:
        shutil.copyfileobj(source, output, length=4 << 20)
    return str(target)


class PhysBooth:
    """Local, trusted host session. reset() starts a fresh private scene."""

    def __init__(
        self,
        scene="studio",
        *,
        actor="mannequin",
        camera="sony_a7_matrix",
        equipment=None,
        simulation=None,
        task="joint",
        observation="photographic",
        initial_state=None,
        device="cpu",
        seed=0,
        width=640,
        samples=8,
        final_samples=32,
        camera_name="MainCamera",
        assets=None,
        blender=None,
        work_root=None,
        timeout=300,
        threads=4,
        handheld_blur=None,
        motion_blur=None,
        stage_provider=None,
        pose_provider=None,
    ):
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
            raise ValueError("Unknown camera profile")
        self._simulation = SimulationConfig.parse(
            simulation, handheld_blur=handheld_blur, motion_blur=motion_blur
        )
        self.equipment = Equipment.parse(equipment)
        kit = self.equipment.resolve(camera)
        kit["settings"] = self._simulation.capture_settings(kit["settings"])
        self._task = Task.parse(task)
        obs = ObservationPolicy(observation)
        if initial_state is None:
            initial_state = []
        elif not isinstance(initial_state, list):
            initial_state = config(initial_state, "initial_state")["actions"]
        validate(initial_state)
        self._config = dict(
            equipment=kit,
            observation=obs.value,
            initial_state=json.loads(json.dumps(initial_state, allow_nan=False)),
            camera_name=camera_name,
            seed=seed,
            width=width,
            samples=samples,
            final_samples=final_samples,
            device="cpu" if device == "cpu" else "gpu",
            threads=threads,
        )
        self._assets = Path(
            assets or os.environ.get("PHYSBOOTH_ASSETS", "assets-local")
        ).absolute()
        self._scene, self._actor = scene, actor
        self._blender = blender or os.environ.get("PHYSBOOTH_BLENDER", "blender")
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
        self._seq = 0
        self.capabilities = {}
        self.planner = PlannerView(self)

    @property
    def simulation(self) -> SimulationConfig:
        return self._simulation

    @classmethod
    def from_config(cls, source, **host_options):
        """Load one declarative experiment. Paths to executables and callbacks stay host-only."""
        spec = config(source, "experiment")
        allowed = {
            "scene",
            "camera",
            "actor",
            "camera_name",
            "equipment",
            "simulation",
            "task",
            "observation",
            "initial_state",
            "seed",
        }
        if set(spec) - allowed:
            raise ValueError(f"Unknown experiment fields: {set(spec) - allowed}")
        return cls(**{**spec, **host_options})

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _prepare(self, folder):
        config = dict(self._config, task=self._task.to_dict())
        if self._scene != "studio":
            scene = _asset(self._assets, "scenes", self._scene)
            config["scene_file"] = _snapshot_asset(scene, folder, "input.blend")
            config["scene_origin"] = str(scene.parent)
            rules = self._assets / "scenes/collision" / (self._scene + ".json")
            if rules.is_file():
                config["collision_rules"] = json.loads(rules.read_text())[
                    "collision_rules"
                ]
        config["actor"] = self._actor
        if self._actor not in (None, "mannequin", "smplx"):
            actor = _asset(self._assets, "human", self._actor)
            config["actor_file"] = _snapshot_asset(actor, folder, "subject.blend")
        (folder / "session.json").write_text(json.dumps(config, allow_nan=False))

    def _start(self):
        binary = shutil.which(str(self._blender))
        if not binary:
            raise FileNotFoundError("Set PHYSBOOTH_BLENDER to Blender 4.5")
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
                raise SimulationError("Call reset() before interacting with a session")
            self._seq += 1
            packet = encode(dict(version=VERSION, seq=self._seq, op=op, **fields))
            try:
                self._socket.sendall(packet)
                message = receive(self._stream)
                if message.get("seq") != self._seq or message.get("version") != VERSION:
                    raise ConnectionError("Mismatched response")
            except Exception as exc:
                tail = self._log_tail()
                self.close()
                raise SimulationError(
                    f"Session lost, action outcome unknown. {exc}\n{tail}"
                ) from exc
            if not message["ok"]:
                if message.get("fatal"):
                    self.close()
                raise SimulationError(
                    message["error"], rolled_back=message.get("rolled_back", False)
                )
            if "image" in message:
                with Image.open(Path(self._temp.name) / message["image"]) as img:
                    image = img.convert("RGB")
                return Observation(image, message["camera"], message.get("results", []))
            return message.get("result")

    def _log_tail(self):
        file = Path(self._temp.name) / "worker.log"
        with file.open("rb") as stream:
            stream.seek(max(0, file.stat().st_size - 1800))
            return stream.read().decode(errors="replace")

    def reset(self):
        with self._lock:
            self.close()
            try:
                self._start()
                self.capabilities = self._call("initialize")
                return self.observe()
            except BaseException:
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
        validate(actions)
        return self._call("apply", actions=actions)

    def step(self, actions):
        validate(actions)
        return self._call("step", actions=actions)

    def save_state(self):
        return self._call("save")

    def restore_state(self, handle):
        return self._call("restore", handle=handle)

    def release_state(self, handle):
        return self._call("release", handle=handle)

    def close(self):
        with self._lock:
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
            if self._temp:
                self._temp.cleanup()
                self._temp = None
            self.capabilities = {}


class PlannerView:
    """Narrow controller surface for cooperating Python code, not a Python security sandbox."""

    def __init__(self, env):
        self._env = env
        self.camera, self.lighting, self.actor = env.camera, env.lighting, env.actor

    def __getattr__(self, key):
        if key in {
            "capabilities",
            "observe",
            "shoot",
            "apply",
            "step",
            "available_actions",
            "action_schemas",
            "usage",
            "task_usage",
            "deployed_devices",
            "save_state",
            "restore_state",
            "release_state",
        }:
            return getattr(self._env, key)
        raise AttributeError(key)
