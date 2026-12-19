"""Host scene discovery and preflight. No Blender process or file mutations."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re

from .protocol import number


class SceneError(ValueError):
    """A host-side scene selection or metadata error with a stable code."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SceneOptions:
    """Planner-facing start choices. Only semantic names leave the host."""

    initial_viewports: tuple[str, ...]
    lighting_conditions: tuple[str, ...]
    initial_viewport: str | None
    lighting_condition: str | None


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

    @property
    def options(self):
        return SceneOptions(
            self.info.initial_viewports, self.info.lighting_conditions, self.initial_viewport, self.lighting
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
            "version", "id", "default_camera", "cameras", "lighting",
            "default_support_xyz", "initial_viewports",
        }
    ):
        raise SceneError(code, f"{scene}: expected a matching v1 scene manifest")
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
        scene, camera, tuple(cameras), default, tuple(conditions), indexed, tuple(bindings)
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


class SceneCatalog:
    """Read the installed library. The built-in studio needs no asset root."""

    def __init__(self, assets=None):
        self.assets = Path(
            assets or os.environ.get("PHYSBOOTH_ASSETS", "assets-local")
        ).absolute()
        self._scenes = self.assets / "scenes"

    def list(self, *, include_studio=False):
        """List modeled scenes in ID order. The studio is available separately."""
        names = sorted(
            p.stem
            for p in self._scenes.glob("*.blend")
            if p.is_file()
            and p.stem != "studio"
            and re.fullmatch(r"[a-zA-Z0-9_-]+", p.stem)
        )
        if include_studio:
            names.insert(0, "studio")
        return [self.get(name) for name in names]

    def get(self, scene):
        return self._metadata(scene)[0]

    def _metadata(self, scene):
        if not isinstance(scene, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", scene):
            raise SceneError(
                "INVALID_SCENE_ID", "Expected a scene identifier, not a path"
            )
        if scene == "studio":
            return SceneInfo(scene, cameras_indexed=True), {}, {"default": "MainCamera"}
        if not (self._scenes / f"{scene}.blend").is_file():
            raise SceneError(
                "SCENE_NOT_FOUND", f"{scene}: no installed scene in {self._scenes}"
            )
        return _manifest(scene, self._scenes / "manifests" / f"{scene}.json")

    def options(self, scene) -> SceneOptions:
        """Return safe choices and defaults before allocating a worker."""
        info = self.get(scene)
        return SceneOptions(
            info.initial_viewports, info.lighting_conditions, info.default_initial_viewport, info.default_lighting
        )

    def validate(self, scene, *, initial_viewport=None, lighting_condition=None, camera_name=None):
        """Validate local files and requested choices without loading Blender."""
        return self._resolve(scene, camera_name, lighting_condition, initial_viewport).info

    def _resolve(self, scene, camera_name, lighting_condition, initial_viewport=None):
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
        if scene == "studio":
            return _Selection(info, None, camera, lighting, None, initial_viewport)
        path = self._scenes / f"{scene}.blend"
        try:
            with path.open("rb") as f:
                if not f.read(1):
                    raise SceneError("SCENE_UNREADABLE", f"{scene}: empty blend file")
        except OSError as exc:
            raise SceneError("SCENE_UNREADABLE", f"{scene}: {exc}") from exc
        rules = _collision_rules(scene, self._scenes / "collision" / f"{scene}.json")
        mark = tuple(map(float, marks[camera])) if camera in marks else None
        return _Selection(info, path.resolve(strict=True), camera, lighting, rules, initial_viewport, mark)
