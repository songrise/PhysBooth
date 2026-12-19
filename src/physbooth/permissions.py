"""Compile one task into both the planner tool schemas and the worker allowlist."""

from .action_registry import ACTION_REGISTRY
from .errors import RequestError
from .catalog import conflicting_props
from .protocol import action_schemas, parameter_error, validate
from .optics import MIST
from .equipment import EMITTERS
from ._engine.lighting_limits import MIN_LIGHT_ENERGY_W, MAX_LIGHT_ENERGY_W
from ._engine.utils.lighting_presets import PRESET_REGISTRY

REQUIRES = {a.name: a.requires for a in ACTION_REGISTRY}
NEEDS_ACTOR = {a.name for a in ACTION_REGISTRY if a.needs_actor}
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
    if name == "set_light" and "energy" in props and inventory is None:
        _bounds(props["energy"], (MIN_LIGHT_ENERGY_W, MAX_LIGHT_ENERGY_W))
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


def schemas(task, obs, kit, actor, joints, deployed, *, retarget=False, placed=True, presets=None, props=None):
    specs = action_schemas()
    cap = kit["camera"]
    inventory = kit["devices"]
    modes = task.modes(cap["modes"])
    result = {}
    for name, spec in specs.items():
        if not task.allows(*REQUIRES[name].split()) or (
            name in NEEDS_ACTOR and not actor
        ):
            continue
        if not placed and name in NEEDS_ACTOR:
            if name not in ("set_pose", "apply_pose_preset", "set_props") or not task.allows("actor.placement"):
                continue
        p = spec["properties"]
        if name == "set_subject_gaze_to_camera" and actor != "genesis9":
            continue
        if name in ("apply_pose_preset", "set_props"):
            if name == "apply_pose_preset":
                if not presets:
                    continue
                p["preset"]["enum"] = list(presets)
                spec["description"] = "Replace pose and placement. Omit props to keep them or use [] to clear."
            elif not props:
                continue
            p["props"]["maxItems"] = len(props or ())
            if props:
                p["props"]["items"]["enum"] = list(props)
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
                if k.endswith("_delta_deg"):
                    _bounds(p[k], (-180, 180))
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


def _denied(name, fields):
    return RequestError(
        f"{name} requires task permission for {', '.join(fields)}.",
        code="TASK_PERMISSION_DENIED", action=name, required_permissions=fields,
    )


def _explain_rejection(name, args, spec, task, kit, actor, joints, deployed, placed):
    """Explain missing actions and parameters without exposing scene state."""
    if name not in REQUIRES or not isinstance(args, dict):
        return
    missing = [k for k in REQUIRES[name].split() if not task.allows(k)]
    if missing:
        raise _denied(name, missing)
    cap = kit["camera"]
    props = spec.get(name, {}).get("properties", {})
    if name in DEVICE_KINDS:
        key = args.get("device_id")
        inventory = kit["devices"]
        if not isinstance(key, str):
            return
        if name != "remove_lighting_device" and key not in deployed:
            deploy = ["lighting.deployment", "lighting.placement"]
            missing = [p for p in deploy if not task.allows(p)]
            if missing:
                raise _denied(name, missing)
        pool = deployed if name == "remove_lighting_device" else inventory
        if pool is not None and (key not in pool or pool[key]["type"] not in DEVICE_KINDS[name]):
            ids = props.get("device_id", {}).get("enum", [])
            if ids:
                hint = f"Available device IDs: {', '.join(ids[:12])}."
            elif inventory == {}:
                hint = "No off-camera devices configured. Declare them in Equipment(lights=...)."
            else:
                hint = "Check device type and deployment."
            raise RequestError(
                f"{name}: device {key[:64]!r} is unavailable for this action. {hint}",
                code="LIGHT_DEVICE_UNAVAILABLE", action=name, parameter="device_id",
                value=key[:64], allowed=ids,
            )
    if name in NEEDS_ACTOR and not actor:
        raise RequestError("This action requires an actor.", code="ACTOR_UNAVAILABLE", action=name)
    if name == "set_props" and name not in spec:
        raise RequestError("No props installed for this scene and actor.",
                           code="PROP_UNAVAILABLE", action=name, parameter="props")
    if name == "apply_pose_preset" and name not in spec:
        raise RequestError("No pose presets installed for this scene and actor.",
                           code="POSE_UNAVAILABLE", action=name, parameter="preset")
    if not placed and name in NEEDS_ACTOR and name not in ("set_pose", "apply_pose_preset", "set_props"):
        raise RequestError(
            "Place the actor with set_pose before using this action.",
            code="ACTOR_NOT_PLACED", action=name,
        )
    if name == "set_pose":
        pose = args.get("pose", {})
        if not isinstance(pose, dict) or not isinstance(pose.get("joints", {}), dict):
            return
        legal = props.get("pose", {}).get("properties", {}).get("joints", {}).get("properties", {})
        for joint in pose.get("joints", {}):
            if not isinstance(joint, str):
                return
            if joint not in legal:
                if joint in joints:
                    raise _denied(name, [joint_field(joint)])
                raise RequestError(
                    f"Unknown joint {joint[:64]!r}. Use a joint from the current pose schema.",
                    code="UNKNOWN_JOINT", action=name, parameter="pose.joints",
                    value=joint[:64], allowed=list(legal),
                )
        if (not placed or pose.keys() & {"target_uv", "yaw_deg"}) and not task.allows("actor.placement"):
            raise _denied(name, ["actor.placement"])
        if pose.keys() & {"body_pose", "anatomical", "collision"} and not task.allows("actor.pose"):
            raise _denied(name, ["actor.pose"])
    if name in DEVICE_KINDS or name == "control_light_group":
        for field, params in LIGHT_FIELDS.items():
            if args.keys() & set(params.split()) and not task.allows("lighting." + field):
                raise _denied(name, ["lighting." + field])
    if name == "set_camera_flash":
        if not cap["flash"]["available"]:
            raise RequestError("This kit has no camera flash.", code="FLASH_UNAVAILABLE", action=name)
        for key in args:
            field = "flash." + {"sync": "sync", "ttl_enabled": "ttl"}.get(key, "power")
            if not task.allows(field):
                raise _denied(name, [field])
    if name == "set_exposure_motion":
        for key in args:
            field = "motion." + key.split("_")[0]
            if key != "enabled" and not task.allows(field):
                raise _denied(name, [field])
    if name not in spec:
        if name in ("set_nd_filter", "set_diffusion_filter"):
            raise RequestError(
                "This kit does not include the requested filter.",
                code="FILTER_UNAVAILABLE", action=name, allowed=list(cap["filters"]),
            )
        raise RequestError(
            f"{name} is unavailable. Check the current action schemas.",
            code="ACTION_UNAVAILABLE", action=name,
        )


_MODE_REQUIREMENTS = {a.name: a.modes for a in ACTION_REGISTRY if a.modes}


def check_mode(name, current, task, kit):
    required = _MODE_REQUIREMENTS.get(name)
    if required and current not in required:
        modes = task.modes(kit["camera"]["modes"])
        allowed = [m for m in modes if m in required]
        raise RequestError(
            f"{name} is unavailable in {current} mode. Use {' or '.join(allowed)} mode.",
            code="EXPOSURE_MODE_CONFLICT", action=name, parameter="mode",
            value=current, allowed=allowed,
        )


def prepare_action(record, task, obs, kit, actor, joints, deployed, *, retarget=False, placed=True, presets=None, props=None):
    """Return normalized inputs. Never give callers authority over device creation by omission."""
    name = record["action"]
    spec = schemas(task, obs, kit, actor, joints, deployed, retarget=retarget,
                   placed=placed, presets=presets, props=props)
    if name in ("apply_pose_preset", "set_props") and name in spec:
        params = record["params"]
        if name == "apply_pose_preset" and params.get("preset") not in presets:
            raise RequestError("Choose an installed pose for this scene and actor.",
                               code="POSE_UNAVAILABLE", action=name, parameter="preset", allowed=list(presets))
        allowed = list(props or ())
        if any(key not in allowed for key in params.get("props", ())):
            raise RequestError("Choose installed props for this scene and actor.",
                               code="PROP_UNAVAILABLE", action=name, parameter="props", allowed=allowed)
        if isinstance(props, dict) and conflicting_props(params.get("props", ()), props):
            raise RequestError("Selected props require the same joint or anchor.",
                               code="PROP_CONFLICT", action=name, parameter="props")
    # The public schema covers every emitter. Once an ID is known, report
    # that emitter's power bounds even when the request exceeds the whole kit.
    if name == "set_light" and name in spec and kit["devices"]:
        fields = spec[name]["properties"]
        key = record["params"].get("device_id")
        if "energy" in fields and key in fields["device_id"]["enum"]:
            _bounds(fields["energy"], kit["devices"][key]["power_w"])
    try:
        validate([record], spec)
    except RequestError:
        _explain_rejection(name, record["params"], spec, task, kit, actor, joints, deployed, placed)
        raise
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
    if not creating and deployed[key]["type"] not in DEVICE_KINDS[name]:
        raise RequestError(
            "Device already deployed with a different type.",
            code="LIGHT_DEVICE_UNAVAILABLE", action=name, parameter="device_id",
        )
    if name == "set_light" and creating:
        missing = [k for k in ("distance", "azimuth", "elevation") if k not in args]
        if missing:
            raise RequestError(
                f"Creating an emitter requires {', '.join(missing)}.",
                code="MISSING_LIGHT_PLACEMENT", action=name, missing=missing,
            )
    if kit["devices"] is None:
        return args
    d = kit["devices"][key]
    if name == "set_light":
        kind = d["type"].upper()
        if args.get("light_type", kind) != kind:
            raise parameter_error(name, "light_type", args["light_type"], dict(enum=[kind]))
        if creating:
            args["light_type"] = kind
        for attr, param, default in (
            ("power_w", "energy", 200),
            ("cct_k", "color_temperature", 5500),
            ("size_m", "size", 0.25),
        ):
            if attr not in d:
                if param in args:
                    raise RequestError(
                        f"This light does not support {param}.",
                        code="INVALID_PARAMETER", action=name, parameter=param,
                    )
                continue
            lo, hi = d[attr]
            if creating:
                args.setdefault(param, min(hi, max(lo, default)))
            if param in args and not lo <= args[param] <= hi:
                raise parameter_error(name, param, args[param], dict(minimum=lo, maximum=hi))
    else:
        for k, dim in zip(("width", "height"), d["size_m"]):
            if args.get(k, dim) != dim:
                raise parameter_error(name, k, args[k], dict(enum=[dim]))
            if creating:
                args[k] = dim
        if name == "set_reflector":
            if creating:
                args.setdefault("tint", d["surfaces"][0])
            if "tint" in args and args["tint"] not in d["surfaces"]:
                raise parameter_error(name, "tint", args["tint"], dict(enum=d["surfaces"]))
    return args
