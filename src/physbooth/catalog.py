"""Host scene discovery and preflight. No Blender process or file mutations."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re


class SceneError(ValueError):
    """A host-side scene selection or metadata error with a stable code."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SceneInfo:
    id: str
    default_camera: str = "MainCamera"
    cameras: tuple[str, ...] = ("MainCamera",)
    default_lighting: str | None = None
    lighting_conditions: tuple[str, ...] = ()
    # Without an index, the conventional camera is a hint, not an allowlist.
    cameras_indexed: bool = False


@dataclass(frozen=True)
class _Selection:
    info: SceneInfo
    path: Path | None
    camera: str
    lighting: str | None
    rules: list | None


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
        return SceneInfo(scene)
    code = "INVALID_SCENE_MANIFEST"
    data = _read(path, code)
    if (
        data.get("id") != scene
        or type(data.get("version", 1)) is not int
        or data.get("version", 1) != 1
        or set(data) - {"version", "id", "default_camera", "cameras", "lighting"}
    ):
        raise SceneError(code, f"{scene}: expected a matching v1 scene manifest")
    camera = data.get("default_camera", "MainCamera")
    cameras = data.get("cameras", [camera])
    if (
        not isinstance(cameras, list)
        or not all(map(_camera_name, cameras))
        or len(cameras) != len(set(cameras))
        or camera not in cameras
    ):
        raise SceneError(
            code, f"{scene}: cameras must be unique and include the default"
        )
    lighting = data.get("lighting", {})
    if not isinstance(lighting, dict) or set(lighting) - {"default", "conditions"}:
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
    # Only the light rig already saved in the blend is executable in 0.2.5.
    if len(conditions) > 1:
        raise SceneError(
            "LIGHTING_SWITCH_UNAVAILABLE",
            f"{scene}: this SDK supports one authored condition per scene",
        )
    return SceneInfo(
        scene, camera, tuple(cameras), default, tuple(conditions), "cameras" in data
    )


def _collision_rules(scene, path):
    if not path.exists():
        return None
    code = "INVALID_COLLISION_RULES"
    data = _read(path, code)
    rules = data.get("collision_rules")
    # Older Japanese and Minimalist assets store the sidecar basename.
    if (
        data.get("scene_name", scene) not in (scene, path.name)
        or not isinstance(rules, list)
        or any(
            not isinstance(rule, dict)
            or not isinstance(rule.get("enabled", True), bool)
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
        if not isinstance(scene, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", scene):
            raise SceneError(
                "INVALID_SCENE_ID", "Expected a scene identifier, not a path"
            )
        if scene == "studio":
            return SceneInfo(scene, cameras_indexed=True)
        if not (self._scenes / f"{scene}.blend").is_file():
            raise SceneError(
                "SCENE_NOT_FOUND", f"{scene}: no installed scene in {self._scenes}"
            )
        return _manifest(scene, self._scenes / "manifests" / f"{scene}.json")

    def validate(self, scene, *, camera_name=None, lighting_condition=None):
        """Validate local files and requested choices without loading Blender."""
        return self._resolve(scene, camera_name, lighting_condition).info

    def _resolve(self, scene, camera_name, lighting_condition):
        info = self.get(scene)
        camera = info.default_camera if camera_name is None else camera_name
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
            return _Selection(info, None, camera, lighting, None)
        path = self._scenes / f"{scene}.blend"
        try:
            with path.open("rb") as f:
                if not f.read(1):
                    raise SceneError("SCENE_UNREADABLE", f"{scene}: empty blend file")
        except OSError as exc:
            raise SceneError("SCENE_UNREADABLE", f"{scene}: {exc}") from exc
        rules = _collision_rules(scene, self._scenes / "collision" / f"{scene}.json")
        return _Selection(info, path.resolve(strict=True), camera, lighting, rules)
