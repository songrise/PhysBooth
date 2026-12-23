"""Bind the optics, subject anchors and portable lighting to one active scene."""

from physbooth.optics import RX_LENS, minimum_focus_m
from physbooth.catalog import SceneError, _check_scene_identity
from physbooth.profiling import span as _timed
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from .._legacy import import_properties, read_property
from . import camera_exposure, camera_exposure_motion, camera_flash, studio
from .lighting_devices import ACTIVE_KEY
from .actor import Actor
from .camera_controls import AUTO_FOCUS_KEY
from .scene_geometry import SceneGeometry
from .utils.collision_solver import _RoomBoundary
from .camera_capture import configure_current_scene
from .camera_sensor import scene_capture_settings
from .lighting_tools import LightGroupManager, serialize_light_group_spec
from .scene_tools import SceneManager


def usable_camera(obj):
    return (
        obj.type == "CAMERA"
        and obj.data.type == "PERSP"
        and not obj.parent
        and not obj.constraints
    )


@_timed("scene.load")
def load_scene(config):
    if config.get("scene_file"):
        if "FINISHED" not in bpy.ops.wm.open_mainfile(
            filepath=config["scene_file"], use_scripts=False
        ):
            raise SceneError(
                "SCENE_LOAD_FAILED", "Could not open the private scene copy"
            )
        scene = bpy.context.scene
        _check_scene_identity(scene, config["scene_id"], config.get("scene_version"))
        # Recover relative images when the scene copy is outside the asset tree.
        for image in bpy.data.images:
            if (
                image.filepath.startswith("//")
                and not image.packed_file
                and not image.library
            ):
                image.filepath = str(Path(config["scene_origin"]) / image.filepath[2:])
    else:
        scene = studio.build()
        scene["pb_studio"] = True
    if config.get("dual_lighting_default"):
        from .environment_lighting import bind_lighting

        bind_lighting(scene, config["lighting_condition"], config["dual_lighting_default"])
    cam = scene.objects.get(config["camera_name"])
    if not cam or cam.type != "CAMERA":
        raise SceneError(
            "CAMERA_NOT_FOUND", "Requested camera not found in the active scene"
        )
    if not usable_camera(cam):
        raise SceneError(
            "INVALID_CAMERA", "Select an unparented, unconstrained perspective camera"
        )
    # A room envelope can be exactly coplanar with the real floor. Keep it
    # out of viewport rays. Body and camera collision use its world bounds.
    for obj in scene.objects:
        if (
            obj.hide_render and read_property(obj, "pb_collision_only")
            and read_property(obj, "pb_room_boundary_v1") is not None
        ):
            obj.hide_viewport = True
    scene.camera = cam
    if config.get("scene_file"):
        import_properties(scene, (camera_exposure.STATE_KEY, camera_exposure.LOCK_KEY))
        import_properties(cam.data, (
            camera_exposure.STATE_KEY, camera_exposure_motion.STATE_KEY,
            camera_flash.STATE_KEY, AUTO_FOCUS_KEY,
        ))
    if "default_support_xyz" in config:
        # Apply only to this session's private copy. Actor validates live geometry.
        cam["pb_default_support_xyz"] = config["default_support_xyz"]
    props = dict(config["equipment"]["settings"])
    props["seed"] = config["seed"]
    configure_current_scene(props)
    r = scene.render
    r.resolution_y = max(4, round(config["width"] * r.resolution_y / r.resolution_x))
    r.resolution_x, r.resolution_percentage = config["width"], 100
    r.use_border = False
    r.use_crop_to_border = False
    r.use_file_extension = True
    r.use_sequencer = False
    scene.cycles.seed = config["seed"]
    scene.cycles.use_animated_seed = False
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    # Never execute authored file output nodes in the library scene.
    if scene.node_tree:
        for node in scene.node_tree.nodes:
            if node.type == "OUTPUT_FILE":
                node.mute = True
    owner = bpy.data.collections.new("PhysBooth Controls")
    scene.collection.children.link(owner)
    scene[ACTIVE_KEY] = owner.name
    return scene


class Manager:
    def __init__(self, config, *, fresh):
        scene = load_scene(config) if fresh else bpy.context.scene
        self._current_collection_name = scene[ACTIVE_KEY]
        self.scene_manager = SceneManager(scene)
        self.camera_wrapper = self.scene_manager.camera
        self._lens = scene_capture_settings(scene)["lens"]
        if fresh:
            # Cast initial standing rays through the compact's actual zoom.
            if self._lens["profile"] == RX_LENS:
                scene.camera.data.lens = config["equipment"]["initial"]["focal_length_mm"]
                self.camera_wrapper.sync()
            self.scene_manager.load_standard_camera_config()
            if scene.cycles.device != config["device"].upper():
                raise SceneError(
                    "DEVICE_UNAVAILABLE", "Requested Cycles device unavailable"
                )
        bpy.context.view_layer.update()
        owner = self._get_current_collection()
        self.geometry = SceneGeometry(
            scene, owner, config.get("collision_rules", ()), cache=bool(config.get("scene_file"))
        )
        self.camera_wrapper.collision_geometry = self.geometry
        self.camera_wrapper.room_boundaries = tuple(
            _RoomBoundary.read(obj) for obj in self.geometry.room_proxies()
        )
        try:
            self.actor = (
                Actor(owner, config, fresh=fresh, geometry=self.geometry)
                if config["actor"] else None
            )
        except SceneError:
            raise
        except (ValueError, RuntimeError, KeyError, OSError) as exc:
            raise SceneError(
                "ACTOR_BIND_FAILED",
                "Check the character asset, rig and local dependencies",
            ) from exc
        self._light_manager = LightGroupManager(collection_name=owner.name)
        self._refresh_collection_context(owner.name)
        self._update_smpl_joint_cache()

    def _get_current_collection(self):
        return bpy.data.collections[self._current_collection_name]

    def _resolve_collection_name(self, collection_name=None):
        if collection_name and collection_name != self._current_collection_name:
            raise ValueError("Not a session-owned collection")
        return self._current_collection_name

    def _refresh_collection_context(self, collection_name):
        self._light_manager.sync_from_collection(
            self._resolve_collection_name(collection_name)
        )

    @property
    def actor_placed(self):
        return self.actor is not None and self.actor.placed

    def _update_smpl_joint_cache(self):
        self.anchors = self.actor.anchors() if self.actor else {}

    def _get_cached_joint_position(self, body_part):
        if body_part not in self.anchors:
            raise ValueError("Subject anchor unavailable")
        return self.anchors[body_part]["position"].copy()

    def focus_at_depth(self, depth, *, apply=True):
        """All focus modes share one physical near stop in camera-axis metres."""
        minimum = minimum_focus_m(self._lens, self.camera_wrapper.focal_length)
        limited = depth < minimum
        self.camera_wrapper.set_focus_distance(max(minimum, depth), apply=apply)
        if apply:
            data = self.camera_wrapper.camera_data
            data["pb_focus_limited"] = limited
            # Authored focus objects override numeric distance in Blender.
            if data.dof.focus_object is not None:
                data.dof.focus_object = None
        return limited

    def enforce_zoom_focus_limit(self):
        if "tele_focus_m" in self._lens:
            camera = self.camera_wrapper
            if camera.focus_distance < minimum_focus_m(self._lens, camera.focal_length):
                self.focus_at_depth(camera.focus_distance)

    def camera_focus_on_human(self, apply=True):
        cam = self.camera_wrapper.camera_obj
        if not self.actor_placed or not cam.data.dof.use_dof:
            return
        self._update_smpl_joint_cache()
        target = self._get_cached_joint_position("head")
        # Blender measures focus along the optical axis in world units.
        world = cam.matrix_world
        forward = -world.col[2].xyz.normalized()
        depth = (target - world.translation).dot(forward)
        if depth > 0:
            self.focus_at_depth(depth, apply=apply)

    def camera_meter_human(self, body_part, adjust_exposure):
        self._update_smpl_joint_cache()
        scene = self.scene_manager.scene
        pos = self._get_cached_joint_position(body_part)
        u, v, depth = world_to_camera_view(scene, scene.camera, pos)
        if depth <= 0 or not (0 <= u <= 1 and 0 <= v <= 1):
            return dict(metered=False, reason="out_of_frame")
        reading = self.camera_meter_uv((u, v))
        if adjust_exposure:
            from .camera_meter_target import commit_reference

            camera_exposure.resolve_scene(scene, meter_ev100=reading)
            commit_reference(scene, "spot", (u, v))
            self.camera_wrapper.sync()
        return dict(ev100=reading, uv=[u, v])

    def camera_meter_uv(self, uv_point=(0.5, 0.5), include_luminance: bool = False):
        """Return the EV100 spot-meter reading at a screen-space UV point."""
        result = self.scene_manager.point_meter(
            uv_point=tuple(uv_point),
            include_luminance=include_luminance,
        )
        if include_luminance:
            if not isinstance(result, dict):
                raise RuntimeError("Point meter did not return luminance diagnostics.")
            return {
                "ev100": float(result["ev100"]),
                "luminance": float(result["luminance"]),
            }
        return float(result)

    def camera_meter_matrix(self):
        """Return the fresh full-frame matrix meter reading."""
        return self.scene_manager.matrix_meter()

    def apply_lighting_preset(
        self,
        preset="three_point",
        body_part="head",
        energy=1000,
        color_temperature=5500,
        name_prefix="preset",
        collection_name=None,
        pivot_point=None,
        scale=1.0,
        rotation=0.0,
        rotation_axis="Z",
    ):
        """Apply a portrait-lighting preset aimed at a body part.

        Lights are placed around the chosen body part and automatically
        rotated so that the rig aligns to the subject's estimated forward
        direction (derived from the shoulder axis) and world up.

        Any previously created preset lights are removed before the new
        preset is applied.

        Args:
            preset: Preset name (e.g. ``'rembrandt'``, ``'three_point'``,
                    ``'butterfly'``, ``'bottom'``) or a raw preset dict.
            body_part: Target body part key from the SMPL joint cache
                       (default ``'head'``).
            energy: Base light power in watts.
            color_temperature: Base colour temperature in Kelvin.
            name_prefix: Blender object name prefix for created lights.

        Returns:
            dict with keys:
                - 'target': (x, y, z) world position the preset is centred on
                - 'forward_direction': (x, y, z) computed forward unit vector
                - 'up_direction': (x, y, z) computed up unit vector
                - 'lights': list of light names created
                - 'preset': preset name or 'custom'
        """
        target_collection = self._resolve_collection_name(collection_name)
        self._refresh_collection_context(target_collection)
        try:
            self._update_smpl_joint_cache()
        except RuntimeError:
            if pivot_point is None:
                raise

        if pivot_point is not None:
            target_pos = Vector(pivot_point)
        else:
            target_pos = self._get_cached_joint_position(body_part)

        # Lighting controls intentionally use Blender/world +Z as "up" so
        # horizontal/vertical light moves stay scene-stable even for reclined poses.
        up = Vector((0.0, 0.0, 1.0))
        left_shoulder = None
        right_shoulder = None
        if self.anchors is not None:
            left_shoulder = self._get_cached_joint_position("left_shoulder")
            right_shoulder = self._get_cached_joint_position("right_shoulder")
        if left_shoulder is not None and right_shoulder is not None:
            shoulder_vec = Vector(left_shoulder) - Vector(right_shoulder)
            # Cross shoulder vector (subject's +X) with world-up to get the
            # horizontal forward direction the subject faces.
            forward = shoulder_vec.cross(up)
            if forward.length > 0.0001:
                forward = forward.normalized()
            else:
                forward = Vector((0.0, -1.0, 0.0))
        else:
            # Fallback: assume subject faces -Y
            forward = Vector((0.0, -1.0, 0.0))

        # Remove previously created preset lights

        # Delegate to LightManager
        created_lights = self._light_manager.load_preset(
            pivot_point=tuple(target_pos),
            preset=preset,
            energy=energy,
            color_temperature=color_temperature,
            name_prefix=name_prefix,
            scale=scale,
            rotation=rotation,
            rotation_axis=rotation_axis,
            forward_direction=tuple(forward),
            up_direction=tuple(up),
            apply=True,
        )

        self._light_manager._get_collection()["pb_lighting_anchor"] = str(body_part)
        preset_name = preset if isinstance(preset, str) else "custom"

        return {
            "collection_name": target_collection,
            "target": tuple(target_pos),
            "forward_direction": tuple(forward),
            "up_direction": tuple(up),
            "lights": [item["object_name"] for item in created_lights],
            "light_roles": self._light_manager.active_role_mapping,
            "preset": preset_name,
        }

    def get_light_group_spec(self, collection_name=None):
        """Return the active semantic light-group spec for one collection."""
        target_collection = self._resolve_collection_name(collection_name)
        self._refresh_collection_context(target_collection)
        return serialize_light_group_spec(self._light_manager, target_collection)

    def control_light_group(
        self,
        *,
        collection_name=None,
        distance_delta=0.0,
        horizontal_angle_delta=0.0,
        vertical_angle_delta=0.0,
        pivot_offset_local=None,
        scale_delta=0.0,
        brightness_delta_ev=0.0,
        color_temperature=None,
    ):
        """Apply in-place incremental basis-relative controls to the active light group."""
        target_collection = self._resolve_collection_name(collection_name)
        self._refresh_collection_context(target_collection)
        metadata = self._light_manager.active_group_metadata
        if (
            self._light_manager.lights
            and self._light_manager.get_effective_group_pivot() is None
        ):
            raise ValueError(
                f"No active lighting preset metadata found in collection '{target_collection}'."
            )
        applied = self._light_manager.apply_group_transform(
            pivot_offset_local=pivot_offset_local,
            horizontal_angle_delta=horizontal_angle_delta,
            vertical_angle_delta=vertical_angle_delta,
            distance_delta=distance_delta,
            scale_delta=scale_delta,
            brightness_delta_ev=brightness_delta_ev,
            color_temperature=color_temperature,
            apply=True,
        )
        return {
            **self.get_light_group_spec(target_collection),
            "brightness_adjustment": applied["brightness_adjustment"],
        }
