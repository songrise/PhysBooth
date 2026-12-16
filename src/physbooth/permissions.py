"""Compile one task into both the planner tool schemas and the worker allowlist."""

from .protocol import action_schemas, validate
from .optics import MIST
from .equipment import EMITTERS
from ._engine.utils.lighting_presets import PRESET_REGISTRY

REQUIRES = {
    "pan": "camera.orientation",
    "tilt": "camera.orientation",
    "roll": "camera.orientation",
    "dolly": "camera.position",
    "truck": "camera.position",
    "pedestal": "camera.position",
    "zoom": "camera.focal_length",
    "dolly_zoom": "camera.position camera.focal_length",
    "orbit": "camera.position camera.orientation",
    "place_spherical": "camera.position camera.orientation",
    "look_at_body_part": "camera.orientation",
    "rule_of_thirds": "camera.orientation",
    "set_auto_focus": "camera.focus",
    "set_focus_distance": "camera.focus",
    "focus_uv": "camera.focus",
    "set_subject_gaze_to_camera": "actor.gaze",
    "set_camera_mode": "exposure.mode",
    "set_iso": "exposure.iso",
    "set_white_balance": "isp.white_balance",
    "set_nd_filter": "exposure.nd",
    "set_diffusion_filter": "exposure.diffusion",
    "set_aperture": "exposure.aperture",
    "set_shutter_speed": "exposure.shutter",
    "set_ae_lock": "exposure.metering",
    "adjust_exposure_compensation": "exposure.compensation",
    "camera_meter_matrix": "exposure.metering",
    "camera_meter_spot": "exposure.metering",
    "camera_meter_uv": "",
    "camera_meter_human": "",
    "set_pose": "",
    "set_camera_flash": "",
    "set_exposure_motion": "",
    "apply_lighting_preset": "lighting.deployment lighting.placement lighting.power lighting.temperature lighting.modifiers",
    "control_light_group": "",
    "set_light": "",
    "set_reflector": "lighting.modifiers",
    "set_black_flag": "lighting.modifiers",
    "remove_lighting_device": "lighting.deployment",
}
NEEDS_ACTOR = {
    "camera_meter_human",
    "orbit",
    "place_spherical",
    "look_at_body_part",
    "rule_of_thirds",
    "dolly_zoom",
    "set_subject_gaze_to_camera",
    "set_pose",
    "apply_lighting_preset",
    "set_reflector",
    "set_light",
}
DEVICE_KINDS = {
    "set_light": EMITTERS,
    "set_black_flag": ("black_flag",),
    "set_reflector": ("reflector",),
    "remove_lighting_device": (*EMITTERS, "black_flag", "reflector"),
}
LIGHT_FIELDS = {
    "deployment": "enabled light_type",
    "placement": "distance azimuth elevation position rotation_euler yaw pitch roll pivot_point distance_delta scale_delta horizontal_angle_delta vertical_angle_delta",
    "power": "energy brightness_delta_ev",
    "temperature": "color_temperature",
    "modifiers": "size width height roughness tint",
}


def joint_field(key):
    if key == "pelvis":
        return "actor.placement"
    if key.split("_")[-1].startswith(("thumb", "index", "middle", "ring", "pinky")):
        return "actor.hands"
    return "actor.pose"


def preset_ids(name, inventory):
    """Map preset roles to compatible finite devices, preferring matching IDs."""
    if inventory is None:
        return {}
    assigned = {}
    for light in PRESET_REGISTRY[name]["lights"]:
        role = light["name_suffix"]
        options = [
            k
            for k, v in inventory.items()
            if v["type"] == light["light_type"].lower() and k not in assigned.values()
        ]
        if not options:
            return None
        assigned[role] = role if role in options else options[0]
    return assigned


def _bounds(spec, limits):
    spec.update(minimum=limits[0], maximum=limits[1])


def _restrict_lights(task, name, props, inventory, deployed):
    for key, params in LIGHT_FIELDS.items():
        if not task.allows("lighting." + key):
            for param in params.split():
                props.pop(param, None)
    if name == "control_light_group":
        return bool(props) and any(d["type"] in EMITTERS for d in deployed.values())
    deploy = task.allows("lighting.deployment", "lighting.placement")
    pool = inventory if deploy else deployed
    if name == "remove_lighting_device":
        pool = deployed
    if pool is not None:
        ids = [
            key
            for key, d in pool.items()
            if d["type"] in DEVICE_KINDS[name]
            and (d["type"] in EMITTERS or task.allows("lighting.modifiers"))
        ]
        if not ids:
            return False
        props["device_id"]["enum"] = ids
        if inventory is not None and name != "remove_lighting_device":
            devices = [inventory[k] for k in ids]
            if name == "set_light":
                if "light_type" in props:
                    props["light_type"]["enum"] = sorted(
                        {d["type"].upper() for d in devices}
                    )
                for param, attr in (
                    ("energy", "power_w"),
                    ("color_temperature", "cct_k"),
                    ("size", "size_m"),
                ):
                    limits = [d[attr] for d in devices if attr in d]
                    if not limits:
                        props.pop(param, None)
                    elif param in props:
                        _bounds(
                            props[param],
                            (min(v[0] for v in limits), max(v[1] for v in limits)),
                        )
            else:
                for i, param in enumerate(("width", "height")):
                    if param in props:
                        props[param]["enum"] = sorted({d["size_m"][i] for d in devices})
                if "tint" in props:
                    props["tint"]["enum"] = sorted(
                        {s for d in devices for s in d["surfaces"]}
                    )
    return name == "remove_lighting_device" or len(props) > 1


def schemas(task, obs, kit, actor, joints, deployed, *, retarget=False):
    specs = action_schemas()
    cap = kit["camera"]
    inventory = kit["devices"]
    modes = task.modes(cap["modes"])
    result = {}
    for name, spec in specs.items():
        if not task.allows(*REQUIRES[name].split()) or (
            not actor and name in NEEDS_ACTOR
        ):
            continue
        p = spec["properties"]
        if name == "set_subject_gaze_to_camera" and actor != "genesis9":
            continue
        if name == "set_pose":
            pose = p["pose"]
            fields = pose["properties"]
            if not (
                (actor == "smplx" or retarget)
                and task.allows(
                    "actor.placement", "actor.pose", "actor.hands", "actor.gaze"
                )
            ):
                fields.pop("smplx")
                fields.pop("support")
                pose.pop("dependentRequired")
            if not task.allows("actor.placement"):
                fields.pop("target_uv")
                fields.pop("yaw_deg")
            if actor != "smplx" or not task.allows("actor.pose"):
                for k in ("body_pose", "anatomical", "collision"):
                    fields.pop(k)
            elif not task.allows("actor.placement"):
                fields.pop("collision")
            legal = [j for j in joints if task.allows(joint_field(j))]
            if legal:
                vec = fields["joints"]["additionalProperties"]
                fields["joints"] = dict(
                    type="object",
                    minProperties=1,
                    properties={k: vec for k in legal},
                    additionalProperties=False,
                )
            else:
                fields.pop("joints")
            if not fields:
                continue
        if name in ("zoom", "dolly_zoom"):
            if not cap["adjustable_focal_length"]:
                continue
            _bounds(p["focal_length"], cap["focal_length_mm"])
        if name == "set_camera_mode":
            if len(modes) < 2:
                continue
            p["mode"]["enum"] = modes
        if name == "set_white_balance" and not kit["settings"]["isp"]["enabled"]:
            continue
        if name == "set_nd_filter" and "nd" not in cap["filters"]:
            continue
        if name == "set_diffusion_filter":
            choices = [k for k in MIST if k in cap["filters"]]
            if not choices:
                continue
            p["kind"]["enum"] = ["off", *choices]
        if name == "set_iso":
            p["iso"]["enum"] = cap["iso"]
        if name == "set_aperture":
            if not cap["adjustable_aperture"] or not set(modes) & {"A", "M"}:
                continue
            _bounds(p["f_stop"], cap["aperture_range"])
        if name == "set_shutter_speed":
            if not set(modes) & {"S", "M"}:
                continue
            p["speed"]["enum"] = cap["shutter_speeds"]
        if name in ("adjust_exposure_compensation", "set_ae_lock") and modes == ["M"]:
            continue
        if name.startswith("camera_meter_"):
            method = "multi" if name == "camera_meter_matrix" else "spot"
            if not obs.metering or method not in cap["metering"]:
                continue
            if not task.allows("exposure.metering") or modes == ["M"]:
                if name in ("camera_meter_matrix", "camera_meter_spot"):
                    continue
                p["adjust_exposure"]["enum"] = [False]
                if "lock_exposure" in p:
                    p["lock_exposure"]["enum"] = [False]
        if name == "set_camera_flash":
            if not cap["flash"]["available"]:
                continue
            p["sync"]["enum"] = cap["flash"]["sync"]
            p["output_level"]["enum"] = cap["flash"]["output_levels"]
            for k, field in (
                ("sync", "sync"),
                ("enabled", "power"),
                ("output_level", "power"),
                ("ttl_enabled", "ttl"),
            ):
                if not task.allows("flash." + field) or (
                    field == "ttl" and not cap["flash"]["ttl"]
                ):
                    p.pop(k)
            if not p:
                continue
            spec["minProperties"] = 1
        if name == "set_exposure_motion":
            for k in list(p):
                field = k.split("_")[0]
                if k != "enabled" and (
                    not task.allows("motion." + field)
                    or (field == "zoom" and (
                        not cap["adjustable_focal_length"] or cap.get("aperture_coupled_to_zoom")
                    ))
                ):
                    p.pop(k)
            if len(p) == 1:
                continue
            spec["minProperties"] = 1
        if name == "apply_lighting_preset":
            names = [k for k in PRESET_REGISTRY if preset_ids(k, inventory) is not None]
            if not names:
                continue
            p["preset"]["enum"] = names
        if name in DEVICE_KINDS or name == "control_light_group":
            if not _restrict_lights(task, name, p, inventory, deployed):
                continue
            if name == "control_light_group":
                spec["minProperties"] = 1
        result[name] = spec
    return result


def prepare_action(record, task, obs, kit, actor, joints, deployed, *, retarget=False):
    """Return normalized inputs. Never give callers authority over device creation by omission."""
    name = record["action"]
    spec = schemas(task, obs, kit, actor, joints, deployed, retarget=retarget)
    validate([record], spec)
    args = record["params"].copy()
    if (
        name == "camera_meter_human"
        and "enum" in spec[name]["properties"]["adjust_exposure"]
    ):
        args.setdefault("adjust_exposure", False)
    if name not in DEVICE_KINDS or name == "remove_lighting_device":
        return args
    key = args["device_id"]
    creating = key not in deployed
    if creating and not task.allows("lighting.deployment", "lighting.placement"):
        raise ValueError(
            "Deploying a new device needs deployment and placement permissions"
        )
    if not creating and deployed[key]["type"] not in DEVICE_KINDS[name]:
        raise ValueError("Wrong device kind")
    if kit["devices"] is None:
        return args
    d = kit["devices"][key]
    if name == "set_light":
        kind = d["type"].upper()
        if args.get("light_type", kind) != kind:
            raise ValueError(f"{key} has fixed type {kind}")
        if creating:
            args["light_type"] = kind
        for attr, param, default in (
            ("power_w", "energy", 200),
            ("cct_k", "color_temperature", 5500),
            ("size_m", "size", 0.25),
        ):
            if attr not in d:
                if param in args:
                    raise ValueError(f"Unsupported {param} for {key}")
                continue
            lo, hi = d[attr]
            if creating:
                args.setdefault(param, min(hi, max(lo, default)))
            if param in args and not lo <= args[param] <= hi:
                raise ValueError(f"{key}.{param} must be in [{lo}, {hi}]")
    else:
        for k, dim in zip(("width", "height"), d["size_m"]):
            if args.get(k, dim) != dim:
                raise ValueError(f"Incorrect {k} for {key}")
            if creating:
                args[k] = dim
        if name == "set_reflector":
            if creating:
                args.setdefault("tint", d["surfaces"][0])
            if "tint" in args and args["tint"] not in d["surfaces"]:
                raise ValueError("Unsupported reflector surface")
    return args
