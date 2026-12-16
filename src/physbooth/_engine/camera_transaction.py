"""Bounded undo for pure camera settings. Rendering and geometry use file rollback."""

from . import camera_exposure as exposure, camera_exposure_motion as motion, camera_flash as flash

# Explicit allowlist. Adding a verb requires checking all of its Blender writes.
SETTING_ACTIONS = frozenset({
    "set_iso", "set_camera_mode", "set_aperture", "set_shutter_speed",
    "set_ae_lock", "adjust_exposure_compensation", "set_white_balance",
    "set_nd_filter", "set_diffusion_filter", "set_exposure_motion", "set_camera_flash",
})


class CameraUndo:
    def __init__(self, api):
        manager = api.composed_manager
        scene = manager.scene_manager.scene
        camera = scene.camera
        data = camera.data
        self.properties = [
            (owner, key, owner.get(key))
            for owner, keys in (
                (scene, (exposure.STATE_KEY, exposure.LOCK_KEY)),
                (data, (exposure.STATE_KEY, flash.STATE_KEY, motion.STATE_KEY)),
            )
            for key in keys
        ]
        # set_aperture applies the entire CameraWrapper. Preserve the actual
        # Blender values separately from its cache, e.g. after auto aperture.
        self.fields = [
            (scene.view_settings, "exposure", scene.view_settings.exposure),
            (data.dof, "aperture_fstop", data.dof.aperture_fstop),
            (data.dof, "focus_distance", data.dof.focus_distance),
            (camera, "location", camera.location.copy()),
            (camera, "rotation_euler", camera.rotation_euler.copy()),
            (api, "_ae_lock_enabled", api._ae_lock_enabled),
        ]
        for key in ("lens", "sensor_width", "sensor_height", "sensor_fit", "shift_x", "shift_y"):
            self.fields.append((data, key, getattr(data, key)))
        # These verbs only replace cached attributes, never mutate them in place.
        self.wrapper = manager.camera_wrapper
        self.cached = vars(self.wrapper).copy()

    def restore(self):
        for owner, key, value in self.properties:
            if value is None:
                if key in owner:
                    del owner[key]
            else:
                owner[key] = value
        for owner, key, value in self.fields:
            if getattr(owner, key) != value:
                setattr(owner, key, value)
        vars(self.wrapper).update(self.cached)
