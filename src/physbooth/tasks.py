"""Declarative, planner-independent task and observation configuration."""

from enum import Enum
import json
from pathlib import Path

DOMAINS = {
    "actor": "placement pose hands gaze",
    "camera": "position orientation focal_length focus",
    "isp": "white_balance",
    "exposure": "mode aperture shutter iso metering compensation nd diffusion",
    "lighting": "deployment placement power temperature modifiers",
    "flash": "power sync ttl",
    "motion": "zoom pan tilt roll",
}
FIELDS = tuple(
    f"{group}.{key}" for group, names in DOMAINS.items() for key in names.split()
)
AUTO = {"camera.focus", "exposure.shutter", "exposure.aperture"}
MODES = ("controllable", "fixed", "auto")
FRAMING = ("camera.position", "camera.orientation", "camera.focal_length")
EXPOSE = ("camera.focus", "exposure.shutter")
PRESETS = {
    "staging_only": (("actor",), EXPOSE),
    "pose_only": (("actor.pose", "actor.hands"), EXPOSE),
    "composition_only": (FRAMING, EXPOSE),
    "viewpoint_only": (FRAMING[:2], EXPOSE),
    "exposure_only": (("exposure",), ()),
    "camera_only": (("camera", "exposure", "isp", "motion"), ()),
    "lighting_only": (("lighting",), ()),
    "lighting_exposure": (("lighting", "exposure", "isp", "flash", "motion"), ()),
    "available_light": (("actor", "camera", "exposure", "isp", "motion"), ()),
    "joint": (tuple(DOMAINS), ()),
}


def config(value, key):
    """Read host-side data only. The worker never receives configuration paths."""
    if isinstance(value, (str, Path)):
        path = Path(value)
        if not path.suffix and not path.is_file():
            raise ValueError(f"Unknown {key} preset: {value}")
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            import yaml

            value = yaml.safe_load(text)
        else:
            value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError(f"Expected {key} mapping or config file")
    if key in value:
        if set(value) != {key} or not isinstance(value[key], dict):
            raise ValueError(f"Expected only a {key} section")
        return value[key]
    return value


class ObservationPolicy(str, Enum):
    PHOTOGRAPHIC = "photographic"
    RGB_ONLY = "rgb_only"

    @property
    def metering(self):
        return self is ObservationPolicy.PHOTOGRAPHIC

    def camera(self, data):
        return data if self is ObservationPolicy.PHOTOGRAPHIC else {}

    def receipts(self, results):
        return results if self is ObservationPolicy.PHOTOGRAPHIC else []


def _expand(field):
    if field in DOMAINS:
        return [k for k in FIELDS if k.startswith(field + ".")]
    if field not in FIELDS:
        raise ValueError(f"Unknown task field: {field}")
    return [field]


class Task:
    """A host-defined allowlist. Fields omitted in a custom task are fixed."""

    def __init__(
        self,
        *,
        controllable=(),
        automatic=(),
        default="fixed",
        name="custom",
        ambient_only=False,
        **groups,
    ):
        if (
            default not in ("fixed", "controllable")
            or type(ambient_only) is not bool
            or not isinstance(name, str)
        ):
            raise ValueError("Invalid task defaults")
        self.name = name
        self.ambient_only = ambient_only
        self.fields = dict.fromkeys(FIELDS, default)
        assigned = set()

        def assign(key, value):
            keys = _expand(key)
            if value == "auto" and key == "exposure":
                keys = ["exposure.shutter"]
            for field in keys:
                if field in assigned or value not in MODES:
                    raise ValueError(f"Conflicting or invalid permission for {field}")
                if value == "auto" and field not in AUTO:
                    raise ValueError(f"No automatic controller for {field}")
                self.fields[field] = value
                assigned.add(field)

        for names, mode in ((controllable, "controllable"), (automatic, "auto")):
            for key in [names] if isinstance(names, str) else names:
                assign(key, mode)
        for group, settings in groups.items():
            if group not in DOMAINS:
                raise ValueError(f"Unknown task domain: {group}")
            if isinstance(settings, dict):
                for key, mode in settings.items():
                    assign(group + "." + key, mode)
            else:
                assign(group, settings)
        if self.auto("exposure.shutter") and self.auto("exposure.aperture"):
            raise ValueError("Select either automatic shutter or automatic aperture")
        if ambient_only and any(
            self.allows(k) for k in FIELDS if k.startswith(("lighting.", "flash."))
        ):
            raise ValueError("Ambient-only tasks cannot control flash or lights")

    def allows(self, *fields):
        return all(self.fields[k] == "controllable" for k in fields)

    def auto(self, key):
        return self.fields[key] == "auto"

    def modes(self, supported):
        # Only expose modes whose automatic parameter is not frozen.
        if self.auto("exposure.shutter"):
            allowed = "A"
        elif self.auto("exposure.aperture"):
            allowed = "S"
        elif not self.allows("exposure.mode"):
            allowed = "M"
        else:
            allowed = (
                "M"
                + ("A" if self.allows("exposure.shutter") else "")
                + ("S" if self.allows("exposure.aperture") else "")
            )
        return [mode for mode in supported if mode in allowed]

    def to_dict(self):
        groups = {
            group: {k: self.fields[group + "." + k] for k in keys.split()}
            for group, keys in DOMAINS.items()
        }
        return dict(
            name=self.name,
            ambient_only=self.ambient_only,
            **groups,
        )

    @classmethod
    def parse(cls, value):
        if isinstance(value, cls):
            return cls(**value.to_dict())
        if isinstance(value, str) and value in PRESETS:
            direct, auto = PRESETS[value]
            return cls(
                name=value,
                controllable=direct,
                automatic=auto,
                ambient_only=value == "available_light",
            )
        return cls(**config(value, "task"))
