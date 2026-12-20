# SPDX-License-Identifier: Apache-2.0
"""Host scene discovery and preflight. No Blender process or file mutations."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import re

from ._runtime import asset_root
from .protocol import number


class SceneError(ValueError):
    """A host-side scene selection or metadata error with a stable code."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ShotPreset:
    """Host-side starting choices. No camera transform, exposure or lighting edits."""

    scene: str
    actor: str
    initial_viewport: str = "default"
    initial_pose: str | None = None
    props: tuple[str, ...] = ()

    def __post_init__(self):
        if (not all(isinstance(v, str) and v.strip() for v in
                    (self.scene, self.actor, self.initial_viewport))
                or self.initial_pose is not None and not _identifier(self.initial_pose)
                or not isinstance(self.props, (list, tuple))
                or not all(map(_identifier, self.props))
                or len(set(self.props)) != len(self.props)):
            raise ValueError("Invalid shot preset identifiers or duplicate props")
        object.__setattr__(self, "props", tuple(self.props))


@dataclass(frozen=True)
class SceneOptions:
    """Planner-facing start choices. Only semantic names leave the host."""

    initial_viewports: tuple[str, ...]
    lighting_conditions: tuple[str, ...]
    initial_viewport: str | None
    lighting_condition: str | None
    initial_poses: tuple[str, ...] = ()
    props: tuple[str, ...] = ()
    pose_actors: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SceneInfo:
    id: str
    default_camera: str = "MainCamera"
    cameras: tuple[str, ...] = ("MainCamera",)
    default_lighting: str | None = None
    lighting_conditions: tuple[str, ...] = ()
    # Without an index, the conventional camera is a hint, not an allowlist.
    cameras_indexed: bool = False
    initial_viewports: tuple[str, ...] = ("default",)
    version: str | None = None

    @property
    def default_initial_viewport(self):
        return "default"


@dataclass(frozen=True)
class _Selection:
    info: SceneInfo
    path: Path | None
    camera: str
    lighting: str | None
    rules: list | None
    initial_viewport: str | None
    support_xyz: tuple[float, float, float] | None = None

    poses: dict = field(default_factory=dict)
    props: dict = field(default_factory=dict)

    @property
    def options(self):
        return SceneOptions(
            self.info.initial_viewports, self.info.lighting_conditions, self.initial_viewport, self.lighting,
            initial_poses=tuple(self.poses),
            props=tuple(self.props),
            pose_actors={k: v["actor"] for k, v in self.poses.items()},
        )


def _read(path, code):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SceneError(code, f"Cannot read {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise SceneError(code, f"Expected a JSON object in {path.name}")
    return data


def _camera_name(value):
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


# The Blender scene layout and JSON manifest format evolve independently.
SCENE_SCHEMA_VERSION = 1
_SCENE_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def _check_scene_identity(scene, scene_id, version):
    """Check the active Scene before any private camera or lighting changes."""
    expected = {
        "pb_scene_id": scene_id,
        "pb_scene_version": version,
        "pb_schema_version": SCENE_SCHEMA_VERSION,
    }
    if version is None:
        if not any(key in scene for key in expected):
            return  # Unversioned custom scenes remain supported.
        raise SceneError("SCENE_VERSION_MISMATCH", f"{scene_id}: missing manifest scene_version")
    for key, value in expected.items():
        actual = scene.get(key)
        if type(actual) is not type(value) or actual != value:
            raise SceneError(
                "SCENE_VERSION_MISMATCH",
                f"{scene_id}: expected {key}={value!r}, found {actual!r}. "
                "Install the matching blend and scene metadata.",
            )


def _manifest(scene, path):
    if not path.exists():
        return SceneInfo(scene), {}, {"default": "MainCamera"}
    code = "INVALID_SCENE_MANIFEST"
    data = _read(path, code)
    if (
        data.get("id") != scene
        or type(data.get("version", 1)) is not int
        or data.get("version", 1) != 1
        or set(data) - {
            "version", "id", "scene_version", "default_camera", "cameras", "lighting",
            "default_support_xyz", "initial_viewports",
        }
    ):
        raise SceneError(code, f"{scene}: expected a matching v1 scene manifest")
    version = data.get("scene_version")
    if "scene_version" in data and (
        not isinstance(version, str) or not _SCENE_VERSION.fullmatch(version)
    ):
        raise SceneError(code, f"{scene}: expected scene_version in MAJOR.MINOR.PATCH form")
    indexed = "cameras" in data or "initial_viewports" in data
    if "initial_viewports" in data:
        bindings = data["initial_viewports"]
        if (
            "default_camera" in data or "cameras" in data
            or not isinstance(bindings, dict)
            or "default" not in bindings
            or any(not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", k) for k in bindings)
        ):
            raise SceneError(
                code, f"{scene}: declare lowercase initial viewport IDs including default, "
                "without legacy camera fields"
            )
        camera = bindings["default"]
        bindings = {"default": camera, **bindings}
        cameras = list(bindings.values())
    else:
        camera = data.get("default_camera", "MainCamera")
        cameras = data.get("cameras", [camera])
        # Legacy camera inventories are for host diagnostics only.
        bindings = {"default": camera}
    if (
        not isinstance(cameras, list)
        or not all(map(_camera_name, cameras))
        or len(cameras) != len(set(cameras))
        or camera not in cameras
    ):
        raise SceneError(
            code, f"{scene}: cameras must be unique and include the default"
        )
    # Keep scene coordinates out of SceneInfo and planner-facing state.
    marks = data.get("default_support_xyz", {})
    if not isinstance(marks, dict) or any(
        not _camera_name(name)
        or (indexed and name not in cameras)
        or not isinstance(xyz, list)
        or len(xyz) != 3
        or not all(map(number, xyz))
        for name, xyz in marks.items()
    ):
        raise SceneError(code, f"{scene}: expected a finite xyz support mark per camera")
    lighting = data.get("lighting", {})
    if not isinstance(lighting, dict) or set(lighting) - {"default", "conditions", "binding"}:
        raise SceneError(code, f"{scene}: invalid lighting section")
    default = lighting.get("default")
    conditions = lighting.get("conditions", [])
    if (
        not isinstance(conditions, list)
        or any(c not in ("day", "night") for c in conditions)
        or len(conditions) != len(set(conditions))
        or (default not in conditions if conditions else default is not None)
    ):
        raise SceneError(
            code, f"{scene}: declare day or night and its matching default"
        )
    if len(conditions) == 2:
        if lighting.get("binding") != "pb_collections_v1":
            raise SceneError(
                "LIGHTING_SWITCH_UNAVAILABLE",
                f"{scene}: dual lighting requires the pb_collections_v1 binding",
            )
    elif "binding" in lighting:
        raise SceneError(code, f"{scene}: a lighting binding requires both day and night")
    info = SceneInfo(
        scene, camera, tuple(cameras), default, tuple(conditions), indexed, tuple(bindings),
        version=version,
    )
    return info, marks, bindings


def _collision_rules(scene, path):
    if not path.exists():
        return None
    code = "INVALID_COLLISION_RULES"
    data = _read(path, code)
    rules = data.get("collision_rules")
    # Some external libraries store the sidecar basename instead of its stem.
    if (
        data.get("scene_name", scene) not in (scene, path.name)
        or not isinstance(rules, list)
        or any(
            not isinstance(rule, dict)
            or not isinstance(rule.get("enabled", True), bool)
            or not isinstance(rule.get("blocks_support", False), bool)
            or (rule.get("blocks_support") and not rule.get("exclude_pattern"))
            or ("role" in rule and (
                rule["role"] not in ("solid", "nonphysical", "collision_only")
                or not rule.get("pattern") or rule.get("exclude_pattern")
            ))
            or any(
                not isinstance(rule.get(k, ""), str)
                for k in ("pattern", "exclude_pattern")
            )
            for rule in rules
        )
    ):
        raise SceneError(code, f"{scene}: invalid or mismatched collision rules")
    return rules


def _identifier(key):
    return isinstance(key, str) and bool(re.fullmatch(r"[a-z][a-z0-9_]*", key))


def _xyz(value):
    return isinstance(value, list) and len(value) == 3 and all(map(number, value))


def _joints(values):
    from .pose import MIXAMO_BONES

    return isinstance(values, dict) and all(
        key in MIXAMO_BONES and _xyz(v) for key, v in values.items()
    )


def _valid_pose(pose):
    return (isinstance(pose, dict)
            and set(pose) == {"actor", "location", "yaw_deg", "joints"}
            and pose["actor"] == "XBot" and _xyz(pose["location"])
            and number(pose["yaw_deg"]) and _joints(pose["joints"]))


def _valid_binding(binding):
    from .pose import MIXAMO_BONES

    return (isinstance(binding, dict)
            and not set(binding) - {"joint", "joints", "offset_m", "rotation_deg"}
            and isinstance(binding.get("joint"), str) and binding["joint"] in MIXAMO_BONES
            and _joints(binding.get("joints", {}))
            and _xyz(binding.get("offset_m")) and _xyz(binding.get("rotation_deg")))


def _prop_binding(path, actor, anchors, discover):
    """Resolve one asset against a character profile or a semantic scene anchor."""
    code = "INVALID_PROP_LIBRARY"
    data = _read(path, code)
    name, kind = path.stem, data.get("kind")
    if (not _identifier(name) or data.get("id") != name
            or type(data.get("version")) is not int or data["version"] != 1):
        raise SceneError(code, f"{path.name}: expected a matching v1 prop ID")
    if kind == "environmental":
        anchor = data.get("anchor")
        if set(data) != {"version", "id", "kind", "anchor"} or not _identifier(anchor):
            raise SceneError(code, f"{name}: invalid environment anchor")
        if anchor in anchors:
            return dict(kind=kind, anchor=anchor, location=anchors[anchor])
        return None
    bindings = data.get("bindings")
    if (kind not in ("handheld", "wearable") or set(data) != {"version", "id", "kind", "bindings"}
            or not isinstance(bindings, dict) or not bindings
            or any(key not in ("XBot", "YBot") or not _valid_binding(b) for key, b in bindings.items())):
        raise SceneError(code, f"{name}: invalid character binding")
    if discover:
        actor = next(iter(bindings))
    if actor in bindings:
        return dict(kind=kind, actor=actor, **bindings[actor])
    return None


def conflicting_props(names, bindings):
    """Only simultaneously selected props compete for grips or anchors."""
    occupied = set()
    for name in names:
        binding = bindings[name]
        slots = ({("anchor", binding["anchor"])} if "anchor" in binding else
                 {("joint", joint) for joint in (binding["joint"], *binding.get("joints", {}))})
        if occupied.intersection(slots):
            return True
        occupied.update(slots)
    return False


_INTERNAL_SCENES = frozenset({"imaging_lab"})


class SceneCatalog:
    """Read the installed library. The built-in studio needs no asset root."""

    def __init__(self, assets=None):
        self.assets = asset_root(assets)
        self._scenes = self.assets / "scenes"

    def list(self, *, include_studio=False):
        """List installed scenes by ID, including auxiliary SDK scenes."""
        installed = {
            p.stem
            for p in self._scenes.glob("*.blend")
            if p.is_file()
            and p.stem != "studio"
            and re.fullmatch(r"[a-zA-Z0-9_-]+", p.stem)
        }
        installed.update(
            name for name in _INTERNAL_SCENES
            if (self.assets / "internal" / "scenes" / f"{name}.blend").is_file()
        )
        names = sorted(installed)
        if include_studio:
            names.insert(0, "studio")
        return [self.get(name) for name in names]

    def get(self, scene):
        return self._metadata(scene)[0]

    def _scene_folder(self, scene):
        if scene in _INTERNAL_SCENES:
            internal = self.assets / "internal" / "scenes"
            if (internal / f"{scene}.blend").is_file():
                return internal
        return self._scenes

    def _metadata(self, scene):
        if not isinstance(scene, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", scene):
            raise SceneError(
                "INVALID_SCENE_ID", "Expected a scene identifier, not a path"
            )
        if scene == "studio":
            return SceneInfo(scene, cameras_indexed=True), {}, {"default": "MainCamera"}
        folder = self._scene_folder(scene)
        if not (folder / f"{scene}.blend").is_file():
            raise SceneError(
                "SCENE_NOT_FOUND", f"{scene}: no installed scene in {folder}"
            )
        return _manifest(scene, folder / "manifests" / f"{scene}.json")

    def options(self, scene, *, actor=None) -> SceneOptions:
        """Return semantic choices. Omit actor to discover all supported rigs."""
        info = self.get(scene)
        poses, props = self._staging(info, actor, discover=actor is None)
        return _Selection(
            info=info, path=None, camera=info.default_camera, lighting=info.default_lighting,
            rules=None, initial_viewport=info.default_initial_viewport, poses=poses, props=props,
        ).options

    def _library(self, info):
        path = self.assets / "poses" / f"{info.id}.json"
        if info.id == "studio" or not path.exists():
            return {"poses": {}, "shots": {}}
        code = "INVALID_POSE_LIBRARY"
        data = _read(path, code)
        if (type(data.get("version")) is not int or data["version"] != 1
                or data.get("scene") != info.id or data.get("scene_version") != info.version
                or not isinstance(data.get("poses"), dict) or "props" in data):
            raise SceneError(code, f"{info.id}: expected matching v1 pose library and scene version")
        for name, pose in data["poses"].items():
            if not _identifier(name) or not _valid_pose(pose):
                raise SceneError(code, f"{info.id}: invalid pose {name!r}")
        return data

    def _anchors(self, info):
        path = self.assets / "anchors" / f"{info.id}.json"
        if not path.exists():
            return {}
        code = "INVALID_SCENE_ANCHORS"
        data = _read(path, code)
        anchors = data.get("anchors")
        if (type(data.get("version")) is not int or data["version"] != 1
                or data.get("scene") != info.id or data.get("scene_version") != info.version
                or not isinstance(anchors, dict)
                or any(not _identifier(k) or not _xyz(v) for k, v in anchors.items())):
            raise SceneError(code, f"{info.id}: invalid anchors or mismatched scene version")
        return anchors

    def _staging(self, info, actor, *, discover=False):
        poses = self._library(info)["poses"] if actor or discover else {}
        available = {k: v for k, v in poses.items() if discover or v["actor"] == actor}
        anchors = self._anchors(info)
        props = {}
        for path in sorted((self.assets / "props").glob("*.json")):
            if not path.with_suffix(".json.gz").is_file():
                continue
            binding = _prop_binding(path, actor, anchors, discover)
            if binding is not None:
                props[path.stem] = binding
        return available, props

    def shot_presets(self, scene) -> dict[str, ShotPreset]:
        """Return authored combinations for the host, separate from planner options.

        A missing optional prop pack can be bypassed explicitly with props=[].
        """
        info = self.get(scene)
        data = self._library(info)
        result = {}
        shots = data.get("shots", {})
        if not isinstance(shots, dict):
            raise SceneError("INVALID_SHOT_PRESET", f"{scene}: expected a mapping of shot presets")
        for key, fields in shots.items():
            try:
                shot = ShotPreset(scene=scene, **fields)
            except (TypeError, ValueError) as exc:
                raise SceneError("INVALID_SHOT_PRESET", f"{scene}: invalid shot {key!r}") from exc
            if (not _identifier(key) or shot.initial_viewport not in info.initial_viewports
                    or (shot.initial_pose is not None and
                        data["poses"].get(shot.initial_pose, {}).get("actor") != shot.actor)):
                raise SceneError("INVALID_SHOT_PRESET", f"{scene}: unknown reference in {key!r}")
            result[key] = shot
        return result

    def validate(self, scene, *, initial_viewport=None, lighting_condition=None, camera_name=None):
        """Validate local files and requested choices without loading Blender."""
        return self._resolve(scene, camera_name, lighting_condition, initial_viewport).info

    def _resolve(self, scene, camera_name, lighting_condition, initial_viewport=None, *, actor=None):
        info, marks, bindings = self._metadata(scene)
        if camera_name is not None and initial_viewport is not None:
            raise SceneError("INVALID_INITIAL_VIEWPORT", "Choose initial_viewport or camera_name, not both")
        if camera_name is None:
            initial_viewport = info.default_initial_viewport if initial_viewport is None else initial_viewport
            if not isinstance(initial_viewport, str) or initial_viewport not in bindings:
                raise SceneError(
                    "UNSUPPORTED_INITIAL_VIEWPORT", f"{scene}: choose an initial viewport from {info.initial_viewports}"
                )
            camera = bindings[initial_viewport]
        else:
            camera = camera_name
            initial_viewport = next((k for k, v in bindings.items() if v == camera), None)
        if not _camera_name(camera):
            raise SceneError(
                "INVALID_CAMERA", f"{scene}: expected a nonempty camera name"
            )
        if info.cameras_indexed and camera not in info.cameras:
            raise SceneError(
                "CAMERA_NOT_FOUND", f"{scene}: choose a camera from {info.cameras}"
            )
        lighting = (
            info.default_lighting if lighting_condition is None else lighting_condition
        )
        if lighting is not None and lighting not in info.lighting_conditions:
            raise SceneError(
                "UNSUPPORTED_LIGHTING",
                f"{scene}: {lighting!r} unavailable. Declared conditions: {info.lighting_conditions}. "
                "Omit lighting_condition to use the saved scene.",
            )
        poses, props = self._staging(info, actor)
        if scene == "studio":
            return _Selection(info, None, camera, lighting, None, initial_viewport, poses=poses, props=props)
        folder = self._scene_folder(scene)
        path = folder / f"{scene}.blend"
        try:
            with path.open("rb") as f:
                if not f.read(1):
                    raise SceneError("SCENE_UNREADABLE", f"{scene}: empty blend file")
        except OSError as exc:
            raise SceneError("SCENE_UNREADABLE", f"{scene}: {exc}") from exc
        rules = _collision_rules(scene, folder / "collision" / f"{scene}.json")
        mark = tuple(map(float, marks[camera])) if camera in marks else None
        return _Selection(
            info, path.resolve(strict=True), camera, lighting, rules, initial_viewport,
            support_xyz=mark, poses=poses, props=props,
        )
