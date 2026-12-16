"""PhysBooth v1 wire contract. Pure Python, shared by both processes."""

import json
import math
import threading

from .errors import RequestError
from .optics import MIST, STRENGTHS
from . import white_balance

VERSION = 1
MAX_LINE = 1 << 20

# Required fields precede the optional ones. No arbitrary Blender or path verbs.
_FIELDS = {
    "pan": "direction degree",
    "tilt": "direction degree",
    "roll": "direction degree",
    "truck": "distance",
    "dolly": "distance",
    "pedestal": "distance",
    "zoom": "focal_length",
    "dolly_zoom": "focal_length subject?",
    "orbit": "direction degree subject?",
    "place_spherical": "pivot_point? radius? azimuth? elevation?",
    "look_at_body_part": "subject screen_pos_2d?",
    "rule_of_thirds": "subject grid_index",
    "set_subject_gaze_to_camera": "",
    "set_camera_mode": "mode",
    "set_iso": "iso",
    "set_white_balance": "mode? kelvin?",
    "set_nd_filter": "stops",
    "set_diffusion_filter": "kind strength?",
    "set_aperture": "f_stop",
    "set_shutter_speed": "speed",
    "set_ae_lock": "locked",
    "set_auto_focus": "enabled",
    "set_focus_distance": "distance_m",
    "focus_uv": "uv_point",
    "adjust_exposure_compensation": "ev_compensation",
    "set_camera_flash": "enabled? output_level? sync? ttl_enabled?",
    "set_exposure_motion": "enabled? zoom_delta_mm? pan_delta_deg? tilt_delta_deg? roll_delta_deg?",
    "camera_meter_spot": "uv_point",
    "camera_meter_matrix": "",
    "camera_meter_human": "subject adjust_exposure?",
    "camera_meter_uv": "uv_point adjust_exposure? lock_exposure? include_luminance?",
    "apply_lighting_preset": "preset body_part? energy? color_temperature? rotation? scale?",
    "control_light_group": "distance_delta? horizontal_angle_delta? vertical_angle_delta? scale_delta? brightness_delta_ev? color_temperature?",
    "set_light": "device_id light_type? energy? color_temperature? size? distance? azimuth? elevation? enabled?",
    "set_reflector": "device_id width? height? tint? roughness? distance? azimuth? elevation? yaw? pitch? roll? pivot_point? enabled?",
    "set_black_flag": "device_id position? width? height? rotation_euler? enabled?",
    "remove_lighting_device": "device_id",
    "set_pose": "pose",
}
ACTIONS = frozenset(_FIELDS)
SUPPORT_MODES = ("auto", "standing", "seated", "none")
BOOL = set(
    "enabled locked ttl_enabled adjust_exposure lock_exposure include_luminance".split()
)
TEXT = set(
    "device_id subject pivot_point tint preset body_part mode direction output_level sync speed light_type".split()
)
VECTORS = {"position": 3, "rotation_euler": 3, "uv_point": 2, "screen_pos_2d": 2}


def _field(key):
    if key == "kelvin":
        return dict(type="integer", minimum=white_balance.MIN_K, maximum=white_balance.MAX_K)
    if key == "stops":
        return dict(type="integer", enum=list(range(11)))
    if key == "kind":
        return dict(type="string", enum=["off", *MIST])
    if key == "strength":
        return dict(type="string", enum=list(STRENGTHS))
    if key in BOOL:
        return {"type": "boolean"}
    if key in TEXT:
        return {"type": "string", "minLength": 1}
    if key in VECTORS:
        n = VECTORS[key]
        item = {"type": "number"}
        if n == 2:
            item.update(minimum=0, maximum=1)
        return {"type": "array", "minItems": n, "maxItems": n, "items": item}
    if key == "smplx":
        fields = {
            name: _field("rotation_euler")
            for name in (
                "global_orient",
                "translation",
                "jaw_pose",
                "left_eye_pose",
                "right_eye_pose",
            )
        }
        for name, n in (
            ("body_pose", 21),
            ("left_hand_pose", 15),
            ("right_hand_pose", 15),
            ("betas", 10),
            ("expression", 10),
        ):
            fields[name] = dict(
                type="array",
                minItems=n,
                maxItems=n,
                items=_field("rotation_euler") if n != 10 else {"type": "number"},
            )
        return dict(
            type="object",
            properties=fields,
            additionalProperties=False,
            required=sorted(set(fields) - {"translation"}),
        )
    if key == "pose":
        return {
            "type": "object",
            "minProperties": 1,
            "dependentRequired": {"support": ["smplx"]},
            "additionalProperties": False,
            "properties": {
                "smplx": _field("smplx"),
                "support": {"type": "string", "enum": list(SUPPORT_MODES)},
                "target_uv": _field("uv_point"),
                "yaw_deg": {"type": "number"},
                "joints": {
                    "type": "object",
                    "additionalProperties": _field("rotation_euler"),
                },
                "body_pose": {
                    "type": "array",
                    "minItems": 21,
                    "maxItems": 21,
                    "items": _field("rotation_euler"),
                },
                "anatomical": {"type": "boolean"},
                "collision": {"type": "boolean"},
            },
            "not": {"required": ["joints", "body_pose"]},
        }
    return {"type": "integer" if key in ("grid_index", "iso") else "number"}


def action_schemas():
    """Return fresh JSON Schema parameter definitions, indexed by wire action."""
    specs = {
        action: {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                k.rstrip("?"): _field(k.rstrip("?")) for k in fields.split()
            },
            "required": [k for k in fields.split() if not k.endswith("?")],
            **({
                "if": {"properties": {"kind": {"const": "off"}}},
                "then": {"not": {"required": ["strength"]}},
                "else": {"required": ["strength"]},
            } if action == "set_diffusion_filter" else {}),
        }
        for action, fields in _FIELDS.items()
    }

    manual = specs["set_focus_distance"]
    manual["description"] = "Set MF at a fixed distance along the optical axis in metres."
    manual["properties"]["distance_m"]["exclusiveMinimum"] = 0
    specs["focus_uv"]["description"] = (
        "Focus once on a visible surface at normalized image UV (bottom-left origin). "
        "Success locks the distance in MF. A miss leaves focus unchanged."
    )
    wb = specs["set_white_balance"]
    wb["properties"]["mode"]["enum"] = ["auto", "manual"]
    wb.update({
        "description": "Use kelvin alone for manual WB (higher warms the image), or mode=auto alone.",
        "if": {"required": ["mode"], "properties": {"mode": {"const": "auto"}}},
        "then": {"not": {"required": ["kelvin"]}},
        "else": {"required": ["kelvin"]},
    })
    return specs


def number(x):
    return (type(x) is int and abs(x) <= 2**53 - 1) or (
        type(x) is float and math.isfinite(x)
    )


def validate_timeout(seconds):
    # Reject values that would overflow the platform's socket timeout.
    if not number(seconds) or not 0 < seconds <= threading.TIMEOUT_MAX:
        raise ValueError(
            f"Expected a positive finite timeout up to {threading.TIMEOUT_MAX:g} seconds"
        )


def _valid(value, field):
    if "enum" in field and value not in field["enum"]:
        return False
    kind = field["type"]
    if kind == "array":
        return (
            isinstance(value, (list, tuple))
            and len(value) == field["minItems"]
            and all(_valid(x, field["items"]) for x in value)
        )
    if kind in ("number", "integer"):
        return (number(value) and (kind == "number" or type(value) is int)
                and field.get("minimum", -math.inf) <= value <= field.get("maximum", math.inf)
                and value > field.get("exclusiveMinimum", -math.inf))
    if kind == "string":
        return isinstance(value, str) and bool(value.strip())
    if kind == "object":
        if type(value) is not dict or len(value) < field.get("minProperties", 0):
            return False
        if set(field.get("required", ())) - value.keys():
            return False
        for key, required in field.get("dependentRequired", {}).items():
            if key in value and set(required) - value.keys():
                return False
        forbidden = field.get("not", {}).get("required")
        if forbidden and set(forbidden) <= value.keys():
            return False
        for key, item in value.items():
            rule = field.get("properties", {}).get(key, field["additionalProperties"])
            if not isinstance(key, str) or not rule or not _valid(item, rule):
                return False
        return True
    return kind == "boolean" and type(value) is bool


def parameter_error(name, key, value, rule):
    """Describe public constraints, without echoing arbitrary nested input."""
    limits = rule.get("items", rule)
    info = dict(action=name, parameter=key)
    if isinstance(value, str):
        info["value"] = value[:64]
    elif number(value) or isinstance(value, bool):
        info["value"] = value
    for field in ("minimum", "maximum", "exclusiveMinimum"):
        if field in limits:
            info[field] = limits[field]
    code = "INVALID_PARAMETER"
    reason = f"Invalid {name}.{key}"
    if rule["type"] in ("integer", "number") and (
        not number(value) or (rule["type"] == "integer" and type(value) is not int)
    ):
        info["expected_type"] = rule["type"]
        reason += f". Expected a finite {rule['type']}."
    elif "enum" in rule:
        info["allowed"] = rule["enum"]
        code = "UNSUPPORTED_VALUE"
        if name == "set_shutter_speed":
            code = "UNSUPPORTED_SHUTTER_SPEED"
        choices = ", ".join(map(str, rule["enum"]))
        reason += f" {info.get('value')!r}. Choose from {choices}."
    elif "minimum" in info and "maximum" in info:
        code = "OUT_OF_RANGE"
        reason += f". Expected a value in [{info['minimum']}, {info['maximum']}]."
    elif "exclusiveMinimum" in info:
        reason += f". Expected a value above {info['exclusiveMinimum']}."
    return RequestError(reason, code=code, **info)


def validate(actions, specs=None):
    if not isinstance(actions, list) or len(actions) > 128:
        raise RequestError("Expected a list of at most 128 actions", parameter="actions")
    if specs is None:
        specs = action_schemas()
    for index, a in enumerate(actions):
        try:
            _validate_action(a, specs)
        except RequestError as exc:
            exc.action_index = index
            raise


def _validate_action(a, specs):
    if not isinstance(a, dict) or set(a) != {"action", "params"}:
        raise RequestError("Expected {action, params}")
    name, args = a["action"], a["params"]
    if not isinstance(name, str) or name not in specs or not isinstance(args, dict):
        action = name[:64] if isinstance(name, str) else None
        raise RequestError(
            f"Unknown or unavailable action or invalid parameter object: {action!r}",
            action=action,
        )
    spec = specs[name]
    missing = sorted(set(spec["required"]) - args.keys())
    extra = args.keys() - spec["properties"].keys()
    if len(args) < spec.get("minProperties", 0) or missing or extra:
        allowed = list(spec["properties"])
        raise RequestError(
            f"Invalid arguments for {name}. Allowed fields: {allowed}",
            action=name, allowed=allowed, missing=missing,
        )
    for key, value in args.items():
        rule = spec["properties"][key]
        if not _valid(value, rule):
            raise parameter_error(name, key, value, rule)
    if name == "set_white_balance":
        try:
            white_balance.setting(args)
        except ValueError as exc:
            raise RequestError(str(exc), action=name, parameter="kelvin") from exc
    if name == "set_diffusion_filter" and (args["kind"] == "off") == ("strength" in args):
        raise RequestError("Specify strength only when fitting a diffusion filter",
                           action=name, parameter="strength")


def encode(message):
    payload = (
        json.dumps(message, allow_nan=False, separators=(",", ":")) + "\n"
    ).encode()
    if len(payload) > MAX_LINE:
        raise ValueError("Message too large")
    return payload


def receive(stream):
    line = stream.readline(MAX_LINE + 1)
    if not line or not line.endswith(b"\n") or len(line) > MAX_LINE:
        raise ConnectionError("Lost Blender connection or invalid frame")
    return json.loads(line)
