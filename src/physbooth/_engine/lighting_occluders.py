"""Collection-owned negative-fill panels, independent of emitter presets.

World-space transforms use metres/scene units and XYZ Euler degrees at the API.
The opaque black surface absorbs indirect fill without casting direct shadows;
ray visibility hides the equipment from camera, reflection and refraction rays.
Do not use hide_render to hide an enabled panel: it removes its fill absorption.
"""
import math

import bpy
from mathutils import Vector
ACTIVE_KEY = "a3pose_scene_state_collection"
from .step_visibility import INACTIVE_KEY, hide_inactive_object, restore_object_visibility

from physbooth._engine.lighting_devices import identifier, find_device, register_device, set_enabled

OCCLUDER_ID_PROPERTY = "a3pose_light_occluder_id"
_MATERIAL_PROPERTY = "a3pose_light_occluder_material"
_ENABLED_PROPERTY = "a3pose_light_occluder_enabled"


def _vector3(value, field):
    try:
        if isinstance(value, (str, bytes)):
            raise ValueError("a vector cannot be a string")
        result = tuple(float(component) for component in value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must contain three finite numbers.") from exc
    if len(result) != 3 or not all(math.isfinite(v) for v in result):
        raise ValueError(f"{field} must contain three finite numbers.")
    return result


def _positive(value, field):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"{field} must be positive and finite.")
    return result


_identifier = identifier


def _collection(name):
    collection = bpy.data.collections.get(name)
    if collection is None:
        raise ValueError(f"Lighting collection not found: {name!r}")
    return collection


def _find(collection, identifier):
    return find_device(collection, identifier, 'black_flag')


def _black_material():
    for material in bpy.data.materials:
        if material.get(_MATERIAL_PROPERTY):
            return material
    material = bpy.data.materials.new("A3PoseNegativeFillBlack")
    material[_MATERIAL_PROPERTY] = True
    material.use_nodes = True
    material.diffuse_color = (0, 0, 0, 1)
    nodes = material.node_tree.nodes
    nodes.clear()
    surface = nodes.new("ShaderNodeBsdfDiffuse")
    surface.inputs["Color"].default_value = (0, 0, 0, 1)
    surface.inputs["Roughness"].default_value = 1
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(surface.outputs["BSDF"], output.inputs["Surface"])
    return material


def _spec(obj):
    return {
        "object_name": obj.name,
        "shape": "panel",
        "position": [float(v) for v in obj.location],
        "rotation_euler": [math.degrees(float(v)) for v in obj.rotation_euler],
        "width": float(obj.scale.x),
        "height": float(obj.scale.z),
        "thickness": float(obj.scale.y),
        "enabled": bool(obj.get(_ENABLED_PROPERTY, True)),
        "camera_visible": bool(obj.visible_camera),
        "casts_shadow": bool(obj.visible_shadow),
    }


def read_light_occluders(collection_name):
    """Read saved device intent, even while a step is temporarily hidden."""
    collection = _collection(collection_name)
    return {str(obj[OCCLUDER_ID_PROPERTY]): _spec(obj)
            for obj in collection.objects if OCCLUDER_ID_PROPERTY in obj}


def set_light_occluder(collection_name, occluder_id, position=None, width=None,
                       height=None, rotation_euler=None, enabled=None):
    """Create/update one black panel by stable ID in the selected planning step.

    Local X is width, Z is height, Y is thickness (0.02 scene units). An
    unrotated upright panel lies in XZ with normal +Y. Angles are XYZ degrees.
    Creation requires position, width and height; updates retain omitted fields.
    Inputs are validated before editing the scene. Disabled panels stop shading.
    """
    collection = _collection(collection_name)
    identifier = _identifier(occluder_id)
    obj = _find(collection, identifier)
    if obj is None and (position is None or width is None or height is None):
        raise ValueError("Creating an occluder requires position, width and height.")
    if enabled is not None and type(enabled) is not bool:
        raise ValueError("enabled must be a boolean.")
    position = _vector3(position, "position") if position is not None else None
    rotation = _vector3(rotation_euler, "rotation_euler") if rotation_euler is not None else None
    width = _positive(width, "width") if width is not None else None
    height = _positive(height, "height") if height is not None else None
    if obj is None:
        # Unit box: X=width, Y=thickness, Z=height. No context-sensitive operators.
        mesh = bpy.data.meshes.new(f"a3pose_occluder_{identifier}_mesh")
        mesh.from_pydata([(x, y, z) for z in (-.5, .5) for y in (-.5, .5)
                          for x in (-.5, .5)], [],
                         [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4),
                          (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
        mesh.update()
        mesh.materials.append(_black_material())
        obj = bpy.data.objects.new(f"a3pose_occluder_{identifier}_{collection_name}", mesh)
        collection.objects.link(obj)
        register_device(collection, obj, identifier, "black_flag")
        obj[OCCLUDER_ID_PROPERTY] = identifier
        obj["static"] = False
        obj.scale = (1, .02, 1)
        obj.rotation_mode = "XYZ"
        obj.display_type = "WIRE"
    was_inactive = INACTIVE_KEY in obj
    if was_inactive:
        restore_object_visibility(obj)
    if position is not None:
        obj.location = Vector(position)
    if rotation is not None:
        obj.rotation_euler = tuple(math.radians(v) for v in rotation)
    if width is not None:
        obj.scale.x = width
    if height is not None:
        obj.scale.z = height
    enabled = bool(obj.get(_ENABLED_PROPERTY, True)) if enabled is None else enabled
    obj[_ENABLED_PROPERTY] = enabled
    obj.hide_render = not enabled
    obj.hide_viewport = not enabled
    obj.hide_set(False)
    obj.visible_camera = False
    obj.visible_glossy = False
    obj.visible_transmission = False
    obj.visible_shadow = False
    obj.visible_diffuse = True
    obj.visible_volume_scatter = True
    active_collection = bpy.context.scene.get(ACTIVE_KEY)
    if was_inactive or (active_collection and active_collection != collection_name):
        hide_inactive_object(obj)
    set_enabled(obj, enabled, collection)
    return {"collection_name": collection_name, "device_id": identifier, **_spec(obj)}
