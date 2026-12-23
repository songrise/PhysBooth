"""Portable camera state for branches, plus exact wrapper undo for failed actions."""

from ..action_registry import ACTION_REGISTRY
from . import camera_exposure as exposure, camera_exposure_motion as motion, camera_flash as flash
from .camera_meter_target import TARGET_ID
from .camera_controls import AUTO_FOCUS_KEY

SETTING_ACTIONS = frozenset(
    a.name for a in ACTION_REGISTRY if a.transaction == "camera_settings"
)
CAMERA_ACTIONS = SETTING_ACTIONS | frozenset(
    a.name for a in ACTION_REGISTRY if a.transaction == "camera"
)


def _assign(owner, fields):
    for key, value in fields.items():
        if getattr(owner, key) != value:
            setattr(owner, key, value)


def _properties(owner, values):
    for key, value in values.items():
        if value is None:
            owner.pop(key, None)
        elif owner.get(key) != value:
            owner[key] = value


def _targets(scene):
    # A spot reading can attach an ID to a previously untagged surface.
    return {o.name: o[TARGET_ID] for o in scene.objects if o.library is None and TARGET_ID in o}


class CameraState:
    """No RNA references: a branch can be restored after opening another .blend."""

    def __init__(self, api, *, targets=True):
        scene = api.composed_manager.scene_manager.scene
        camera = scene.camera
        data = camera.data
        self.scene_props = {key: scene.get(key) for key in (exposure.STATE_KEY, exposure.LOCK_KEY)}
        self.data_props = {key: data.get(key) for key in (
            exposure.STATE_KEY, flash.STATE_KEY, motion.STATE_KEY,
            AUTO_FOCUS_KEY, "pb_focus_limited",
        )}
        self.exposure = scene.view_settings.exposure
        self.pose = dict(location=tuple(camera.location), rotation_euler=tuple(camera.rotation_euler))
        self.optics = {key: getattr(data, key) for key in (
            "lens", "sensor_width", "sensor_height", "sensor_fit", "shift_x", "shift_y",
        )}
        self.dof = dict(aperture_fstop=data.dof.aperture_fstop, focus_distance=data.dof.focus_distance)
        focus = data.dof.focus_object
        self.focus = focus.name if focus else None
        self.flags = api._ae_lock_enabled, api._use_auto_focus
        self.targets = _targets(scene) if targets else None

    def restore(self, api):
        manager = api.composed_manager
        scene = manager.scene_manager.scene
        camera = scene.camera
        data = camera.data
        _properties(scene, self.scene_props)
        _properties(data, self.data_props)
        _assign(scene.view_settings, {"exposure": self.exposure})
        for name, values in self.pose.items():
            if tuple(getattr(camera, name)) != values:
                setattr(camera, name, values)
        _assign(data, self.optics)
        _assign(data.dof, self.dof)
        if self.focus is None:
            if data.dof.focus_object is not None:
                data.dof.focus_object = None
        elif data.dof.focus_object is None or data.dof.focus_object.name != self.focus:
            import bpy
            data.dof.focus_object = bpy.data.objects[self.focus]
        if self.targets is not None:
            current = _targets(scene)
            for name in current.keys() - self.targets.keys():
                del scene.objects[name][TARGET_ID]
            for name, target in self.targets.items():
                if current.get(name) != target:
                    scene.objects[name][TARGET_ID] = target
        api._ae_lock_enabled, api._use_auto_focus = self.flags
        manager.camera_wrapper.sync()
        manager.camera_wrapper.last_movement = None


class CameraUndo:
    def __init__(self, api, *, settings_only=False):
        self.api = api
        self.state = CameraState(api, targets=not settings_only)
        self.wrapper = api.composed_manager.camera_wrapper
        self.cached = vars(self.wrapper).copy()
        # Keep mutable mathutils values independent from any in-place movement.
        for key in ("_location", "_rotation_euler", "_initial_up_vector"):
            self.cached[key] = self.cached[key].copy()

    def restore(self):
        self.state.restore(self.api)
        vars(self.wrapper).update(self.cached)
        if self.state.targets is not None:
            import bpy
            bpy.context.view_layer.update()
