"""Shared, step-scoped lighting ownership. Object properties are the registry."""
import math
import re
import bpy
ACTIVE_KEY = "a3pose_scene_state_collection"
from .step_visibility import INACTIVE_KEY, restore_object_visibility, hide_inactive_object

DEVICE_ID = 'a3pose_lighting_device_id'
DEVICE_KIND = 'a3pose_lighting_device_kind'
ENABLED = 'a3pose_lighting_device_enabled'
KINDS = {'emitter', 'reflector', 'black_flag'}
CONTRACT = 'independent_devices_v1'


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value):
        raise ValueError('device_id must be 1-64 letters, digits, underscores or hyphens.')
    return value


def number(value, name, *, minimum=None, maximum=None):
    if isinstance(value, bool):
        raise ValueError(f'{name} must be a finite number.')
    value = float(value)
    if not math.isfinite(value) or (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        raise ValueError(f'Invalid {name}: {value!r}')
    return value


def collection(name):
    result = bpy.data.collections.get(name)
    if result is None:
        raise ValueError(f'Lighting collection not found: {name!r}')
    return result


def enumerate_devices(owner):
    owner = collection(owner) if isinstance(owner, str) else owner
    devices = {}
    for obj in owner.objects:
        key = obj.get(DEVICE_ID)
        if key is None:
            continue
        identifier(key)
        if key in devices or obj.get(DEVICE_KIND) not in KINDS:
            raise ValueError(f'Ambiguous or invalid lighting device {key!r} in {owner.name!r}')
        devices[key] = obj
    return devices


def find_device(owner, device_id, kind=None):
    obj = enumerate_devices(owner).get(identifier(device_id))
    if obj is not None and kind is not None and obj[DEVICE_KIND] != kind:
        raise ValueError(f'Device {device_id!r} is {obj[DEVICE_KIND]}, not {kind}.')
    return obj


def register_device(owner, obj, device_id, kind):
    previous = find_device(owner, device_id, kind)
    if previous is not None and previous != obj:
        raise ValueError(f'Duplicate device ID {device_id!r}')
    obj[DEVICE_ID], obj[DEVICE_KIND] = identifier(device_id), kind
    obj[ENABLED] = bool(obj.get(ENABLED, True))
    obj['static'] = False


def set_enabled(obj, value, owner):
    if value is not None and type(value) is not bool:
        raise ValueError('enabled must be a boolean.')
    inactive = INACTIVE_KEY in obj
    if inactive:
        restore_object_visibility(obj)
    obj[ENABLED] = bool(obj.get(ENABLED, True)) if value is None else value
    obj.hide_render = obj.hide_viewport = not obj[ENABLED]
    obj.hide_set(False)
    active = bpy.context.scene.get(ACTIVE_KEY)
    if inactive or (active and active != owner.name):
        hide_inactive_object(obj)


def remove_device(owner, device_id):
    owner = collection(owner) if isinstance(owner, str) else owner
    obj = find_device(owner, device_id)
    result = {'device_id': device_id, 'removed': obj is not None, 'kind': obj.get(DEVICE_KIND) if obj else None}
    if obj is None:
        return result
    data = obj.data
    materials = list(getattr(data, 'materials', []))
    owner.objects.unlink(obj)
    if obj.users == 0:
        bpy.data.objects.remove(obj)
    if data is not None and data.users == 0:
        if isinstance(data, bpy.types.Light): bpy.data.lights.remove(data)
        elif isinstance(data, bpy.types.Mesh): bpy.data.meshes.remove(data)
    for material in materials:
        if material is not None and material.users == 0:
            bpy.data.materials.remove(material)
    return result
