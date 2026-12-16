"""Step-owned passive bounce panels, with a saved subject-relative control frame.

Panels use ordinary non-emissive materials. Like negative-fill panels, they are
hidden from camera, reflection and refraction rays; diffuse bounce remains without direct shadow casting. Finishes are
plausible material approximations, not measured commercial reflector profiles.
"""
import json
import math

import bpy
from mathutils import Matrix, Quaternion, Vector
ACTIVE_KEY = "a3pose_scene_state_collection"
from .step_visibility import INACTIVE_KEY, hide_inactive_object, restore_object_visibility
from physbooth._engine.lighting_devices import identifier, find_device, register_device, set_enabled

REFLECTOR_ID_PROPERTY = "a3pose_light_reflector_id"
_FRAME = "a3pose_reflector_frame"
_ENABLED = "a3pose_reflector_enabled"
_TINT = "a3pose_reflector_tint"
_ROUGHNESS = "a3pose_reflector_roughness"
_YAW = "a3pose_reflector_yaw"
_PITCH = "a3pose_reflector_pitch"
_ROLL = "a3pose_reflector_roll"
# Linear RGB reflectance / metallic response; no emission or gain multiplier.
_FINISHES = {"white": ((.8, .8, .8, 1), 0.0, .8),
             "silver": ((.95, .95, .95, 1), 1.0, .3),
             "gold": ((.83, .56, .18, 1), 1.0, .3)}


def _number(value, name, *, positive=False):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number.") from exc
    if not math.isfinite(result) or (positive and result <= 0):
        raise ValueError(f"{name} must be {'positive and ' if positive else ''}finite.")
    return result


_identifier = identifier


def _collection(name):
    collection = bpy.data.collections.get(name)
    if collection is None:
        raise ValueError(f"Lighting collection not found: {name!r}")
    return collection


def _find(collection, identifier):
    return find_device(collection, identifier, 'reflector')


def _frame(value):
    result = {"anchor": str(value["anchor"])}
    for key in ("pivot", "right", "forward", "up"):
        vector = tuple(_number(v, key) for v in value[key])
        if len(vector) != 3:
            raise ValueError(f"Reflector {key} must have three components.")
        result[key] = vector
    axes = [Vector(result[k]) for k in ("right", "forward", "up")]
    if any(abs(v.length - 1) > 1e-4 for v in axes) or any(abs(axes[a].dot(axes[b])) > 1e-4
                                                         for a, b in ((0,1),(0,2),(1,2))):
        raise ValueError("Reflector reference axes must be orthonormal.")
    if (axes[0].cross(axes[2]) - axes[1]).length > 1e-4:
        raise ValueError("Reflector reference axes must match the lighting control convention.")
    return result


def _spherical(obj, frame):
    arm = obj.location - Vector(frame["pivot"])
    x, y, z = (arm.dot(Vector(frame[k])) for k in ("right", "forward", "up"))
    return arm.length, math.degrees(math.atan2(x, y)), math.degrees(math.atan2(z, math.hypot(x,y)))


def _spec(obj):
    frame = json.loads(obj[_FRAME])
    radius, azimuth, elevation = _spherical(obj, frame)
    return {"object_name": obj.name, "shape": "panel", "position": list(obj.location),
            "width": float(obj.scale.x), "height": float(obj.scale.z),
            "tint": obj[_TINT], "roughness": float(obj[_ROUGHNESS]),
            "pivot_point": frame["anchor"],
            "spherical": {"radius": radius, "azimuth": azimuth, "elevation": elevation},
            "orientation": {"yaw": float(obj[_YAW]), "pitch": float(obj[_PITCH]), "roll": float(obj[_ROLL])},
            "enabled": bool(obj.get(_ENABLED, True)), "camera_visible": bool(obj.visible_camera),
            "reflection_visible": bool(obj.visible_glossy), "refraction_visible": bool(obj.visible_transmission),
            "casts_shadow": bool(obj.visible_shadow)}


def read_light_reflectors(collection_name):
    """Read authored device state, including temporarily hidden checkpoint steps."""
    return {str(o[REFLECTOR_ID_PROPERTY]): _spec(o) for o in _collection(collection_name).objects
            if REFLECTOR_ID_PROPERTY in o}


def _material(obj, tint, roughness):
    # Step meshes/materials may have other users. Never edit another step's panel.
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    material = obj.data.materials[0] if obj.data.materials else None
    if material is None:
        material = bpy.data.materials.new("A3PoseReflector")
    elif material.users > 1:
        material = material.copy()
    material.use_nodes = True
    material.diffuse_color = _FINISHES[tint][0]
    nodes = material.node_tree.nodes
    nodes.clear()
    surface = nodes.new("ShaderNodeBsdfPrincipled")
    surface.inputs["Base Color"].default_value = _FINISHES[tint][0]
    surface.inputs["Metallic"].default_value = _FINISHES[tint][1]
    surface.inputs["Roughness"].default_value = roughness
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(surface.outputs["BSDF"], output.inputs["Surface"])
    obj.data.materials.clear()
    obj.data.materials.append(material)


def panel_rotation(arm, forward, up, angles):
    normal = -arm.normalized()
    panel_up = up - normal * up.dot(normal)
    if panel_up.length < 1e-6:
        panel_up = forward - normal * forward.dot(normal)
    panel_up.normalize()
    panel_right = normal.cross(panel_up).normalized()
    rotation = Matrix((panel_right, normal, panel_up)).transposed().to_quaternion()
    for axis, value in zip(((0,0,1),(1,0,0),(0,1,0)), angles):
        rotation = rotation @ Quaternion(axis, math.radians(value))
    return rotation


def panel_frame(obj):
    return _frame(json.loads(obj[_FRAME])), [obj[k] for k in (_YAW, _PITCH, _ROLL)]


def set_light_reflector(collection_name, reflector_id, *, frame_resolver, width=None, height=None,
                        tint=None, roughness=None, distance=None, azimuth=None, elevation=None,
                        yaw=None, pitch=None, roll=None, pivot_point=None, enabled=None):
    """Create/update one reflector, validating requested values before scene edits.

    Position is spherical in a frozen lighting control frame, +azimuth toward
    its right axis. The panel initially faces the anchor. Yaw/pitch tilt its
    normal horizontally/vertically; roll rotates the rectangle about its normal.
    Preset replacement/group transforms leave existing reflectors in place.
    """
    collection = _collection(collection_name)
    identifier = _identifier(reflector_id)
    obj = _find(collection, identifier)
    if enabled is not None and type(enabled) is not bool:
        raise ValueError("enabled must be a boolean.")
    if pivot_point is not None and (not isinstance(pivot_point, str) or not pivot_point.strip()):
        raise ValueError("pivot_point must name a body-part anchor.")
    if tint is not None and (not isinstance(tint, str) or tint not in _FINISHES):
        raise ValueError("tint must be gold, silver or white.")
    values = {k: _number(v, k, positive=k in {"width", "height", "distance"}) for k,v in
              dict(width=width,height=height,roughness=roughness,distance=distance,azimuth=azimuth,
                   elevation=elevation,yaw=yaw,pitch=pitch,roll=roll).items() if v is not None}
    if "roughness" in values and not 0 <= values["roughness"] <= 1:
        raise ValueError("roughness must be between 0 and 1.")
    if "elevation" in values and not -90 <= values["elevation"] <= 90:
        raise ValueError("elevation must be between -90 and 90 degrees.")
    if obj is None and not {"width", "height", "distance", "azimuth", "elevation"} <= values.keys():
        raise ValueError("Creating a reflector requires width, height, distance, azimuth and elevation.")
    reference = (_frame(frame_resolver(pivot_point)) if obj is None or pivot_point is not None
                 else _frame(json.loads(obj[_FRAME])))
    radius, angle, elev = _spherical(obj, reference) if obj is not None else (0,0,0)
    radius, angle, elev = values.get("distance", radius), values.get("azimuth", angle), values.get("elevation", elev)
    radius = _number(radius, "distance", positive=True)
    angle = (angle + 180) % 360 - 180
    ar, er = math.radians(angle), math.radians(elev)
    right, forward, up = (Vector(reference[k]) for k in ("right","forward","up"))
    arm = radius * (right * (math.cos(er)*math.sin(ar)) + forward * (math.cos(er)*math.cos(ar)) + up * math.sin(er))
    angles = [values.get(k, float(obj.get(prop, 0)) if obj is not None else 0)
              for k,prop in (("yaw",_YAW),("pitch",_PITCH),("roll",_ROLL))]
    rotation = panel_rotation(arm, forward, up, angles)
    selected_tint = tint if tint is not None else (obj[_TINT] if obj is not None else "white")
    # Changing only finish retains the existing explicitly adjustable roughness.
    selected_roughness = values.get("roughness", float(obj[_ROUGHNESS]) if obj is not None else _FINISHES[selected_tint][2])
    if obj is None:
        mesh = bpy.data.meshes.new(f"a3pose_reflector_{identifier}_mesh")
        mesh.from_pydata([(x,y,z) for z in (-.5,.5) for y in (-.5,.5) for x in (-.5,.5)], [],
                         [(0,2,3,1),(4,5,7,6),(0,1,5,4),(2,6,7,3),(0,4,6,2),(1,3,7,5)])
        mesh.update()
        obj = bpy.data.objects.new(f"a3pose_reflector_{identifier}_{collection_name}", mesh)
        collection.objects.link(obj)
        register_device(collection, obj, identifier, "reflector")
        obj[REFLECTOR_ID_PROPERTY] = identifier
        obj["static"] = False
        obj.scale = (values["width"], .01, values["height"])
        obj.rotation_mode = "QUATERNION"
        obj.display_type = "WIRE"
    was_inactive = INACTIVE_KEY in obj
    if was_inactive:
        restore_object_visibility(obj)
    _material(obj, selected_tint, selected_roughness)
    obj.location = Vector(reference["pivot"]) + arm
    obj.rotation_quaternion = rotation
    obj.scale.x = values.get("width", obj.scale.x)
    obj.scale.z = values.get("height", obj.scale.z)
    obj[_FRAME] = json.dumps(reference)
    obj[_TINT], obj[_ROUGHNESS] = selected_tint, selected_roughness
    for prop,value in zip((_YAW,_PITCH,_ROLL), angles): obj[prop] = value
    obj[_ENABLED] = enabled if enabled is not None else bool(obj.get(_ENABLED, True))
    obj.hide_render = obj.hide_viewport = not obj[_ENABLED]
    obj.hide_set(False)
    obj.visible_camera = obj.visible_glossy = obj.visible_transmission = False
    obj.visible_diffuse = True
    obj.visible_shadow = False
    obj.visible_volume_scatter = True
    active = bpy.context.scene.get(ACTIVE_KEY)
    if was_inactive or (active and active != collection_name):
        hide_inactive_object(obj)
    set_enabled(obj, obj[_ENABLED], collection)
    return {"collection_name": collection_name, "device_id": identifier, **_spec(obj)}
