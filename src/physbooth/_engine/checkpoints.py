"""Session-local branches. One private Blender backing file per structural state."""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import bpy

from .camera_transaction import CAMERA_ACTIONS, CameraState
from .lighting_devices import DEVICE_KIND
from .lighting_tools import LIGHT_GROUP_METADATA_PROPERTIES
from .lighting_reflectors import _material, _TINT, _ROUGHNESS


@dataclass(eq=False)
class Base:
    path: Path
    cleanup: Callable


def same_structure(actions, before):
    """Fail closed on new verbs, actor edits, presets, or device topology changes."""
    existing = before.get("lighting.deployment", {})
    for record in actions:
        name = record["action"]
        if name in CAMERA_ACTIONS or name == "control_light_group":
            continue
        if name not in {"set_light", "set_reflector", "set_black_flag"}:
            return False
        if record["params"]["device_id"] not in existing:
            return False
    return True


def _props(owner, keys):
    result = {}
    for key in keys:
        if key in owner:
            value = owner[key]
            result[key] = value.to_list() if hasattr(value, "to_list") else value
    return result


def _restore_props(owner, current, saved):
    for key in current.keys() - saved.keys():
        del owner[key]
    for key, value in saved.items():
        if current.get(key) != value:
            owner[key] = value


def _device(obj):
    fields = ("location", "scale", "rotation_quaternion" if obj.rotation_mode == "QUATERNION"
              else "rotation_euler")
    transform = {key: tuple(getattr(obj, key)) for key in fields}
    props = _props(obj, (key for key in obj.keys() if key.startswith("a3pose_")))
    lamp = {}
    if obj[DEVICE_KIND] == "emitter":
        data = obj.data
        lamp.update(color=tuple(data.color), energy=data.energy, shadow_soft_size=data.shadow_soft_size)
        if data.type == "AREA":
            lamp.update(size=data.size, size_y=data.size_y)
        if data.type == "SPOT":
            lamp.update(spot_size=data.spot_size, spot_blend=data.spot_blend)
    visibility = obj.hide_render, obj.hide_viewport, obj.hide_get()
    return transform, props, lamp, visibility


def _restore_device(obj, saved):
    current = _device(obj)
    if current == saved:
        return False
    transform, props, lamp, visibility = saved
    for key, value in transform.items():
        if current[0][key] != value:
            setattr(obj, key, value)
    if obj[DEVICE_KIND] == "reflector" and any(
        current[1].get(key) != props[key] for key in (_TINT, _ROUGHNESS)
    ):
        _material(obj, props[_TINT], props[_ROUGHNESS])
    _restore_props(obj, current[1], props)
    for key, value in lamp.items():
        if current[2][key] != value:
            setattr(obj.data, key, value)
    if current[3] != visibility:
        obj.hide_render, obj.hide_viewport, hidden = visibility
        obj.hide_set(hidden)
    return True


class Checkpoint:
    def __init__(self, session, base):
        self.base = base
        self.generation = session.runtime.generation
        self.camera = CameraState(session.api)
        owner = session.manager._get_current_collection()
        self.group = _props(owner, LIGHT_GROUP_METADATA_PROPERTIES)
        self.devices = {k: _device(o) for k, o in session.runtime.devices().items()}

    def restore(self, session):
        manager = session.manager
        devices = session.runtime.devices()
        if devices.keys() != self.devices.keys():
            raise RuntimeError("Checkpoint device inventory changed")
        owner = manager._get_current_collection()
        group = _props(owner, LIGHT_GROUP_METADATA_PROPERTIES)
        _restore_props(owner, group, self.group)
        changed = group != self.group
        for key, obj in devices.items():
            changed |= _restore_device(obj, self.devices[key])
        self.camera.restore(session.api)
        bpy.context.view_layer.update()
        if changed:
            manager._refresh_collection_context(owner.name)
