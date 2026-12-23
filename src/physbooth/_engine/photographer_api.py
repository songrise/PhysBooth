# -*- coding : utf-8 -*-
# @FileName  : photographer_api.py
# @Author    : Ruixiang JIANG (Songrise)
# @Time      : Feb 28, 2026
# @Github    : https://github.com/songrise
# @Description: The photographer's function tools (apis) for MLLM functional calling

from physbooth.profiling import span as _timed
import math

import bpy
from mathutils import Quaternion, Vector
from physbooth._engine.lighting_limits import DEFAULT_LIGHT_ENERGY_W, clamp_light_energy
from physbooth._engine.execution_contract import validate_spot_metering
from .camera_controls import AUTO_FOCUS_KEY

_BODY_PART_MAP: dict[str, str] = {
    "full_body": "mesh_centroid",  # geometric centroid of the whole mesh
    "body_center": "bbox_centroid",  # centre of the bounding box
    "hip": "bbox_centroid",  # photographer-facing alias for body_center
    "head": "head",  # SMPL head joint / armature head pivot
    "chest": "chest",  # spine3 joint
    "waist": "waist",  # pelvis joint
    "left_hand": "left_hand",  # left wrist joint
    "right_hand": "right_hand",  # right wrist joint
    "left_knee": "left_knee",  # left knee joint
    "right_knee": "right_knee",  # right knee joint
    "left_foot": "left_foot",  # left foot / ankle joint
    "right_foot": "right_foot",  # right foot / ankle joint
}


class PhotographerAPI:
    """Internal photographic operations. Only registered verbs reach this class."""

    def __init__(self, manager):
        self.composed_manager = manager
        self._use_physical_camera = True
        self._use_auto_focus = True
        self._ae_lock_enabled = False

    @property
    def _AEL_enabled(self):
        from physbooth._engine.camera_exposure import physical_enabled, read_state, LOCK_KEY
        scene=self.composed_manager.scene_manager.scene
        return read_state(scene)['ae_lock_enabled'] if physical_enabled(scene) else bool(scene.get(LOCK_KEY,False))


    def _set_ae_lock_state(self, locked):
        from physbooth._engine.camera_exposure import physical_enabled, set_ae_lock, LOCK_KEY
        scene=self.composed_manager.scene_manager.scene
        if physical_enabled(scene):set_ae_lock(scene,locked)
        else:scene[LOCK_KEY]=bool(locked)
        self._ae_lock_enabled=bool(locked)

    def _camera_needs_meter(self):
        from physbooth._engine.camera_exposure import physical_enabled, read_state, needs_meter
        scene=self.composed_manager.scene_manager.scene
        return needs_meter(read_state(scene)) if physical_enabled(scene) else not self._AEL_enabled


    @_timed("camera.focus")
    def _apply_auto_focus(self) -> None:
        """Refresh enabled subject focus without metering or moving the camera.

        The flag belongs to the camera data so copied/rebound steps retain a
        manual lock. Acquiring the subject supersedes a scene focus object.
        """
        camera_data = self.composed_manager.camera_wrapper.camera_data
        self._use_auto_focus = bool(camera_data.get(
            AUTO_FOCUS_KEY, self._use_auto_focus
        ))
        if self._use_auto_focus:
            self.composed_manager.camera_focus_on_human(apply=True)

    def _implicit_meter_batch(self):
        from physbooth._engine.camera_action_batch import CameraActionBatch
        if not hasattr(self, '_implicit_meter_controller'):
            self._implicit_meter_controller = CameraActionBatch(self._refresh_implicit_meter)
        return self._implicit_meter_controller

    def _camera_action_batch(self):
        """Host-only transaction; never part of the Photographer action set."""
        return self._implicit_meter_batch().scope()

    @_timed("meter.implicit")
    def _refresh_implicit_meter(self):
        if self._camera_needs_meter():
            from physbooth._engine.camera_sensor import scene_capture_settings
            manager = self.composed_manager.scene_manager
            if scene_capture_settings(manager.scene)["auto_exposure_metering"] == "matrix":
                ev = manager.matrix_meter()["ev100"]
            else:
                ev = manager.point_meter(uv_point=(0.5, 0.5))
            manager.adjust_exposure(ev)
            from physbooth._engine.camera_meter_target import commit_reference
            method = scene_capture_settings(manager.scene)["auto_exposure_metering"]
            commit_reference(manager.scene, method, (.5, .5) if method == "center" else None)

    def _post_move(self) -> dict:
        """Focus immediately; owned geometry batches meter once at commit."""
        self._apply_auto_focus()
        deferred = self._implicit_meter_batch().moved()
        result = {"camera_state": self.composed_manager.camera_wrapper.get_state_dict()}
        if deferred:
            result["implicit_metering_pending"] = True
        return result

    def _resolve_collection_name(self, collection_name: str = "") -> str:
        """Resolve a requested collection name or use the current active collection."""
        target_collection = str(
            collection_name or self.composed_manager._current_collection_name or ""
        ).strip()
        if not target_collection:
            raise ValueError("collection_name must resolve to a non-empty collection.")
        self.composed_manager._refresh_collection_context(target_collection)
        return target_collection

    @staticmethod
    def _resolve_body_part_cache_key(body_part: str) -> str:
        """Map photographer-facing body-part names to the composer cache keys."""
        body_part_key = str(body_part or "").strip()
        if body_part_key in _BODY_PART_MAP:
            return _BODY_PART_MAP[body_part_key]
        return body_part_key

    @staticmethod
    def _normalize_signed_angle_degrees(angle_degrees: float) -> float:
        """Wrap an angle into the [-180, 180) range."""
        return ((float(angle_degrees) + 180.0) % 360.0) - 180.0

    @staticmethod
    def _build_subject_control_basis(
        *, forward_direction, up_direction
    ) -> tuple[Vector, Vector, Vector]:
        """Return a subject-centric right/forward/up basis matching lighting controls."""
        forward = Vector(forward_direction)
        up = Vector(up_direction)

        if forward.length < 0.0001:
            raise ValueError("forward_direction must be non-zero.")
        if up.length < 0.0001:
            raise ValueError("up_direction must be non-zero.")

        forward.normalize()
        up.normalize()

        right = up.cross(forward)
        if right.length < 0.0001:
            raise ValueError("forward_direction and up_direction must not be parallel.")
        right.normalize()

        corrected_up = forward.cross(right)
        if corrected_up.length < 0.0001:
            raise ValueError(
                "forward_direction and up_direction do not define a valid orientation."
            )
        corrected_up.normalize()
        return right, forward, corrected_up

    def _resolve_subject_basis_from_body_part(
        self, body_part: str
    ) -> tuple[str, Vector, Vector, Vector, Vector]:
        """Resolve one body-part pivot plus the subject-centric spherical basis."""
        subject = str(body_part or "").strip()
        if subject not in _BODY_PART_MAP:
            raise ValueError(
                f"Unknown body part '{body_part}'. "
                f"Valid options: {sorted(_BODY_PART_MAP.keys())}"
            )

        cache_key = _BODY_PART_MAP[subject]
        self.composed_manager._update_smpl_joint_cache()
        cache = self.composed_manager.anchors
        entry = cache.get(cache_key) if isinstance(cache, dict) else None
        if not isinstance(entry, dict):
            raise RuntimeError(
                f"SMPL joint cache entry for '{subject}' could not be resolved."
            )

        pivot_position = entry.get("position")
        gazing_dir_world = entry.get("gazing_dir_world")
        armature_world_rot = entry.get("armature_world_rot")
        if pivot_position is None:
            raise RuntimeError(
                f"SMPL joint cache entry '{subject}' is missing a world-space position."
            )
        # Centroids have a position but no bone-local facing. Use the body's
        # pelvis/chest basis while retaining the requested centroid as pivot.
        if cache_key in {"bbox_centroid", "mesh_centroid"} and gazing_dir_world is None:
            for orientation_key in ("waist", "chest"):
                orientation = cache.get(orientation_key) or {}
                if (orientation.get("gazing_dir_world") is not None
                        and orientation.get("armature_world_rot") is not None):
                    gazing_dir_world = orientation["gazing_dir_world"]
                    armature_world_rot = orientation["armature_world_rot"]
                    break
        if gazing_dir_world is None or armature_world_rot is None:
            raise RuntimeError(
                f"place_spherical requires pivot_point '{subject}' to provide both "
                "gazing_dir_world and armature_world_rot in the SMPL joint cache."
            )

        pivot = Vector(pivot_position)
        forward = Vector(gazing_dir_world)
        armature_quaternion = Quaternion(armature_world_rot)
        up = armature_quaternion @ Vector((0.0, 0.0, 1.0))
        right, forward, corrected_up = self._build_subject_control_basis(
            forward_direction=forward,
            up_direction=up,
        )
        return cache_key, pivot, right, forward, corrected_up

    @staticmethod
    def _subject_spherical_offset_to_world(
        *,
        radius: float,
        azimuth: float,
        elevation: float,
        basis_right: Vector,
        basis_forward: Vector,
        basis_up: Vector,
    ) -> Vector:
        """Convert subject-centric spherical coordinates into a world-space offset."""
        azimuth_rad = math.radians(float(azimuth))
        elevation_rad = math.radians(float(elevation))
        horizontal_scale = float(radius) * math.cos(elevation_rad)
        return (
            basis_forward * (horizontal_scale * math.cos(azimuth_rad))
            - basis_right * (horizontal_scale * math.sin(azimuth_rad))
            + basis_up * (float(radius) * math.sin(elevation_rad))
        )

    @classmethod
    def _world_offset_to_subject_spherical(
        cls,
        *,
        offset: Vector,
        basis_right: Vector,
        basis_forward: Vector,
        basis_up: Vector,
    ) -> tuple[float, float, float]:
        """Project a world-space pivot-to-camera vector back into subject spherical coordinates."""
        radius = float(offset.length)
        if radius < 0.0001:
            raise ValueError("Offset is too small to convert into spherical coordinates.")

        forward_component = float(offset.dot(basis_forward))
        right_component = float(offset.dot(basis_right))
        up_component = float(offset.dot(basis_up))
        elevation = math.degrees(math.asin(max(-1.0, min(1.0, up_component / radius))))
        horizontal_length = math.hypot(forward_component, right_component)
        if horizontal_length < 0.0001:
            azimuth = 0.0
        else:
            azimuth = math.degrees(math.atan2(-right_component, forward_component))
        return (
            radius,
            cls._normalize_signed_angle_degrees(azimuth),
            float(elevation),
        )

    @staticmethod
    def _stable_camera_up_vector(candidate_up: Vector) -> Vector:
        """Return an upright camera-up vector suitable for horizon leveling."""
        world_up = Vector((0.0, 0.0, 1.0))
        up = Vector(candidate_up)
        if up.length < 0.0001:
            return world_up
        up.normalize()
        vertical_alignment = float(up.dot(world_up))
        if vertical_alignment < -0.0001:
            up = -up
            vertical_alignment = -vertical_alignment
        if vertical_alignment < 0.25:
            return world_up
        return up

    # ---------------
    # Camera operations
    # ---------------

    @staticmethod
    def _resolve_semantic_rotation_degree(
        *,
        action_name: str,
        direction: str,
        degree: float,
        direction_map: dict[str, float],
    ) -> float:
        """Convert semantic direction + positive degree into a signed rotation."""
        if not isinstance(direction, str):
            raise ValueError(f"{action_name} direction must be a string.")
        direction_key = direction.lower().strip().replace(" ", "_")
        if direction_key not in direction_map:
            raise ValueError(
                f"Unknown {action_name} direction '{direction}'. "
                f"Valid options: {sorted(direction_map.keys())}"
            )
        if degree < 0:
            raise ValueError(
                f"{action_name} degree must be non-negative when direction is explicit."
            )
        return direction_map[direction_key] * degree

    def pan(self, direction: str, degree: float) -> dict:
        """
        Rotate the camera left or right around its local Y axis (swivel/yaw).

        The direction is explicit and the degree is a positive magnitude.
        If auto-focus is enabled, the DOF focus distance is updated to keep
        the human subject in focus after the move.

        :param direction: ``"left"`` or ``"right"``.
        :param degree: Rotation magnitude in degrees. Must be non-negative.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        signed_degree = self._resolve_semantic_rotation_degree(
            action_name="pan",
            direction=direction,
            degree=degree,
            direction_map={"left": -1.0, "right": 1.0},
        )
        self.composed_manager.camera_wrapper.pan(signed_degree, apply=True)
        return self._post_move()

    def tilt(self, direction: str, degree: float) -> dict:
        """
        Rotate the camera up or down around its local X axis (pitch).

        The direction is explicit and the degree is a positive magnitude.
        If auto-focus is enabled, the DOF focus distance is updated to keep
        the human subject in focus after the move.

        :param direction: ``"up"`` or ``"down"``.
        :param degree: Rotation magnitude in degrees. Must be non-negative.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        signed_degree = self._resolve_semantic_rotation_degree(
            action_name="tilt",
            direction=direction,
            degree=degree,
            direction_map={"up": 1.0, "down": -1.0},
        )
        self.composed_manager.camera_wrapper.tilt(signed_degree, apply=True)
        return self._post_move()

    def roll(self, direction: str, degree: float) -> dict:
        """
        Rotate the camera around its local Z axis (roll / Dutch angle).

        The direction is explicit and the degree is a positive magnitude.
        If auto-focus is enabled, the DOF focus distance is updated to keep
        the human subject in focus after the move.

        :param direction: ``"clockwise"`` or ``"counterclockwise"``.
        :param degree: Rotation magnitude in degrees. Must be non-negative.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        signed_degree = self._resolve_semantic_rotation_degree(
            action_name="roll",
            direction=direction,
            degree=degree,
            direction_map={"clockwise": 1.0, "counterclockwise": -1.0},
        )
        self.composed_manager.camera_wrapper.roll(signed_degree, apply=True)
        return self._post_move()

    def dolly(self, distance: float) -> dict:
        """
        Move the camera forward or backward along its local Z axis.

        Positive values move the camera forward (toward the subject);
        negative values move it backward (away from the subject).
        When physical mode is active, collision detection with scene geometry
        is applied and the camera slides along surfaces instead of clipping.
        If auto-focus is enabled, the DOF focus distance is updated after the move.

        :param distance: Distance in Blender units. Positive = forward, negative = backward.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        self.composed_manager.camera_wrapper.dolly(
            distance, apply=True, physical=self._use_physical_camera
        )
        return self._post_move()

    def truck(self, distance: float) -> dict:
        """
        Move the camera left or right along its local X axis.

        Positive values move the camera to the right; negative values move it
        to the left (from the camera's point of view).
        When physical mode is active, collision detection with scene geometry
        is applied and the camera slides along surfaces instead of clipping.
        If auto-focus is enabled, the DOF focus distance is updated after the move.

        :param distance: Distance in Blender units. Positive = right, negative = left.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        self.composed_manager.camera_wrapper.truck(
            distance, apply=True, physical=self._use_physical_camera
        )
        return self._post_move()

    def pedestal(self, distance: float) -> dict:
        """
        Move the camera up or down along its local Y axis.

        Positive values move the camera up; negative values move it down.
        When physical mode is active, collision detection with scene geometry
        is applied and the camera slides along surfaces instead of clipping.
        If auto-focus is enabled, the DOF focus distance is updated after the move.

        :param distance: Distance in Blender units. Positive = up, negative = down.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        self.composed_manager.camera_wrapper.pedestal(
            distance, apply=True, physical=self._use_physical_camera
        )
        return self._post_move()

    def _post_zoom(self, cfg):
        from physbooth.optics import RX_LENS, aperture_at, linked_aperture
        from .camera_exposure import resolve_scene
        camera = self.composed_manager.camera_wrapper
        self.composed_manager.enforce_zoom_focus_limit()
        aperture = linked_aperture(cfg["lens"], camera.camera_data.lens)
        if cfg["lens"]["profile"] == RX_LENS:
            data = camera.camera_data
            aperture = max(data.dof.aperture_fstop, aperture_at(cfg["lens"], data.lens)[0])
        if aperture is not None:
            # Update DOF and the wrapper before autofocus or a batched meter can run.
            camera.camera_data.dof.aperture_fstop = aperture
            resolve_scene(self.composed_manager.scene_manager.scene)
            camera.sync()
        return self._post_move()

    def zoom(self, focal_length: float) -> dict:
        """
        Change the camera's focal length without moving it (optical zoom).

        Increasing the focal length narrows the field of view and magnifies
        the subject; decreasing it widens the field of view.
        If auto-focus is enabled, the DOF focus distance is updated after
        the focal length change.

        :param focal_length: New focal length in millimetres (e.g. 24, 35, 50, 85, 135).
                             Must be a positive value.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        from physbooth._engine.camera_controls import validate_focal
        from physbooth._engine.camera_sensor import scene_capture_settings
        cfg=scene_capture_settings(self.composed_manager.scene_manager.scene)
        if cfg['enabled']:validate_focal(focal_length,cfg,adjustable=True)
        self.composed_manager.camera_wrapper.zoom(focal_length, apply=True)
        return self._post_zoom(cfg)

    def dolly_zoom(self, focal_length: float, subject: str = "full_body") -> dict:
        """
        Perform a dolly-zoom (Vertigo / Hitchcock effect).

        The focal length is changed while the camera is simultaneously moved
        along its forward axis so that the target subject appears to maintain
        the same size in frame.  The background perspective changes dramatically.
        When physical mode is active, collision detection is applied to the
        camera movement.

        :param focal_length: New focal length in millimetres. Must be a positive value.
        :param subject: Body part used as the reference point whose screen size is
                        preserved.  Accepts the same values as :meth:`look_at_body_part`
                        (default: ``"full_body"`` - whole-body centroid).
        :return: dict with key ``'camera_state'`` containing the updated camera state.
        :raises ValueError: If ``subject`` is not one of the accepted values.
        """
        from physbooth._engine.camera_controls import validate_focal
        from physbooth._engine.camera_sensor import scene_capture_settings
        cfg=scene_capture_settings(self.composed_manager.scene_manager.scene)
        if cfg['enabled']:validate_focal(focal_length,cfg,adjustable=True)
        if subject not in _BODY_PART_MAP:
            raise ValueError(
                f"Unknown subject '{subject}'. "
                f"Valid options: {sorted(_BODY_PART_MAP.keys())}"
            )
        self.composed_manager._update_smpl_joint_cache()
        target_pos = self.composed_manager._get_cached_joint_position(
            _BODY_PART_MAP[subject]
        )
        self.composed_manager.camera_wrapper.dolly_zoom(
            focal_length, target_pos, apply=True, physical=self._use_physical_camera
        )
        return self._post_zoom(cfg)

    def orbit(
        self, direction: str, degree: float, subject: str = "full_body"
    ) -> dict:
        """
        Orbit the camera around the human subject.

        Directions describe camera movement in the camera frame at action start:
        right/left move along camera Right; up/down move along camera Up (which
        follows roll, not world vertical). Unlike pan/tilt, orbit moves the camera.
        The camera rotates around the subject pivot while preserving its image
        position without automatically centring it. At an obstacle, the camera
        stops on the arc and turns only through the angle actually travelled.
        When physical mode is active, collision detection is applied to the
        camera movement.

        :param direction: Orbit direction. Must be one of ``"left"``, ``"right"``,
                          ``"up"``, or ``"down"``.
        :param degree: Orbit angle in degrees as a positive magnitude.
        :param subject: Body part used as the orbit pivot. Accepts the same values
                        as :meth:`look_at_body_part` (default: ``"full_body"``).
        :return: dict with key ``'camera_state'`` containing the updated camera state.
        :raises ValueError: If ``direction`` or ``subject`` is invalid, or if
                            ``degree`` is negative.
        """
        direction_key = direction.lower().strip()
        direction_map = {
            "left": ("horizontal", -1.0),
            "right": ("horizontal", 1.0),
            "up": ("vertical", 1.0),
            "down": ("vertical", -1.0),
        }
        if direction_key not in direction_map:
            raise ValueError(
                f"Unknown direction '{direction}'. "
                f"Valid options: {sorted(direction_map.keys())}"
            )
        if degree < 0:
            raise ValueError("degree must be non-negative when direction is explicit.")
        if subject not in _BODY_PART_MAP:
            raise ValueError(
                f"Unknown subject '{subject}'. "
                f"Valid options: {sorted(_BODY_PART_MAP.keys())}"
            )
        self.composed_manager._update_smpl_joint_cache()
        pivot_pos = self.composed_manager._get_cached_joint_position(
            _BODY_PART_MAP[subject]
        )
        axis, sign = direction_map[direction_key]
        # The low-level operator turns the view in the opposite direction.
        sign = -sign
        self.composed_manager.camera_wrapper.orbit(
            pivot_pos,
            sign * degree,
            axis=axis,
            apply=True,
            physical=self._use_physical_camera,
        )
        return self._post_move()

    def place_spherical(
        self,
        pivot_point: str = "head",
        radius: float = 2.0,
        azimuth: float = 0.0,
        elevation: float = 0.0,
    ) -> dict:
        """
        Place the camera around a body-part pivot using subject-centric spherical coordinates.

        The spherical frame matches the lighting controls:
        - subject forward = gaze direction
        - subject up = human up direction
        - azimuth ``0`` points along subject forward
        - positive azimuth rotates toward subject left
        - positive elevation moves upward relative to the subject-forward plane

        The default movement path computes the requested target location
        directly, applies collision resolution to the position only, then
        rebuilds orientation from the achieved location with world up.  This
        avoids inheriting roll from a collision-deflected orbit or a reclining
        subject's body-up axis.

        :param pivot_point: Body-part pivot at the centre of the spherical frame.
                            Defaults to ``"head"``.
        :param radius: Distance from the pivot in Blender units. Must be positive.
        :param azimuth: Horizontal angle in degrees. Positive = subject left.
        :param elevation: Vertical angle in degrees relative to the subject-forward plane.
        :return: Dict containing requested inputs, resolved pivot metadata,
                 achieved placement diagnostics, and ``camera_state``.
        """
        if not math.isfinite(radius) or radius <= 0.0:
            raise ValueError(
                f"radius must be a positive finite number, got {radius!r}"
            )
        if not math.isfinite(azimuth):
            raise ValueError(f"azimuth must be a finite number, got {azimuth!r}")
        if not math.isfinite(elevation):
            raise ValueError(f"elevation must be a finite number, got {elevation!r}")

        cache_key, pivot, basis_right, basis_forward, basis_up = (
            self._resolve_subject_basis_from_body_part(pivot_point)
        )
        target_offset = self._subject_spherical_offset_to_world(
            radius=radius,
            azimuth=azimuth,
            elevation=elevation,
            basis_right=basis_right,
            basis_forward=basis_forward,
            basis_up=basis_up,
        )
        target_location = pivot + target_offset

        camera_wrapper = self.composed_manager.camera_wrapper
        start_location = camera_wrapper._location.copy()
        camera_up = Vector((0.0, 0.0, 1.0))
        if self._use_physical_camera:
            camera_wrapper._location = camera_wrapper._resolve_movement(
                start_location,
                target_location,
            )
        else:
            camera_wrapper._location = target_location.copy()

        # Recompute orientation from the actual achieved location. Collision
        # may slide the camera away from the requested target location, so the
        # old incremental orbit rotation must not be trusted after movement.
        camera_wrapper.look_at(
            target_pos_3d=tuple(pivot),
            up_vector=tuple(camera_up),
            apply=True,
        )
        post_move = self._post_move()

        achieved_location = tuple(float(v) for v in camera_wrapper._location)
        achieved_radius, achieved_azimuth, achieved_elevation = (
            self._world_offset_to_subject_spherical(
                offset=Vector(achieved_location) - pivot,
                basis_right=basis_right,
                basis_forward=basis_forward,
                basis_up=basis_up,
            )
        )

        return {
            "requested_spherical": {
                "pivot_point": pivot_point,
                "radius": float(radius),
                "azimuth": float(azimuth),
                "elevation": float(elevation),
            },
            "resolved_pivot": {
                "pivot_point": pivot_point,
                "cache_key": cache_key,
                "world_position": tuple(float(v) for v in pivot),
            },
            "target_camera_location": tuple(float(v) for v in target_location),
            "achieved_camera_location": achieved_location,
            "achieved_spherical": {
                "radius": achieved_radius,
                "azimuth": achieved_azimuth,
                "elevation": achieved_elevation,
            },
            "placement_mode": "direct_collision_resolved",
            **post_move,
        }

    def look_at_body_part(
        self,
        subject: str = "full_body",
        screen_pos_2d: tuple = (0.5, 0.5),
    ) -> dict:
        """
        Rotate the camera so that the chosen body part of the human subject
        appears at a specific point on the image plane.

        Only the camera orientation is changed; position and focal length are
        kept unchanged.  DOF focus is updated if auto-focus is active.

        :param subject: Which part of the subject to look at.  Accepted values:

            * ``"full_body"``   - whole-body centroid; good default for full-length shots
            * ``"body_center"`` - bounding-box centre; internal canonical mid-body target
            * ``"hip"``         - photographer-facing alias for the mid-body target
            * ``"head"``        - face / head area; ideal for portrait and close-up shots
            * ``"chest"``       - upper-torso; standard for bust or three-quarter shots
            * ``"waist"``       - hip / pelvis; useful for waist-up compositions
            * ``"left_hand"``   - subject's left hand
            * ``"right_hand"``  - subject's right hand
            * ``"left_knee"``   - subject's left knee
            * ``"right_knee"``  - subject's right knee

        :param screen_pos_2d: Normalised (u, v) screen coordinates where the
                              target should appear.  ``(0.5, 0.5)`` is the frame
                              centre (default).  ``(0.0, 0.0)`` is bottom-left;
                              ``(1.0, 1.0)`` is top-right.
        :return: dict with key ``'camera_state'`` containing the updated camera state.
        :raises ValueError: If ``subject`` is not one of the accepted values.
        """
        if subject not in _BODY_PART_MAP:
            raise ValueError(
                f"Unknown subject '{subject}'. "
                f"Valid options: {sorted(_BODY_PART_MAP.keys())}"
            )
        cache_key = _BODY_PART_MAP[subject]
        self.composed_manager._update_smpl_joint_cache()
        target_pos = self.composed_manager._get_cached_joint_position(cache_key)
        self.composed_manager.camera_wrapper.look_at(
            target_pos_3d=target_pos, screen_pos_2d=screen_pos_2d, apply=True
        )
        result = self._post_move()
        from bpy_extras.object_utils import world_to_camera_view
        camera = self.composed_manager.camera_wrapper.camera_obj
        bpy.context.view_layer.update()
        projected = world_to_camera_view(bpy.context.scene, camera, Vector(target_pos))
        result["framing"] = {"subject": subject, "uv_origin": "bottom-left",
                             "requested_uv": list(screen_pos_2d),
                             "achieved_uv": [float(projected.x), float(projected.y)],
                             "camera_world_height": float(camera.matrix_world.translation.z)}
        return result

    def set_subject_gaze_to_camera(self) -> dict:
        """Turn only the current Genesis 9 actor's eyes toward the active camera."""
        from physbooth._engine.eye_gaze import look_at_camera

        manager = self.composed_manager
        return look_at_camera(manager._get_current_collection(), manager.scene_manager.scene,
                              manager.camera_wrapper.camera_obj,
                              getattr(manager, "_fixed_actor_ref", None))

    # Archived Blender scripts still call the previous method name.
    look_at_me = set_subject_gaze_to_camera

    def set_aperture(self, f_stop: float) -> dict:
        """
        Set aperture for DOF and, in physical mode, photon collection.

        Lower f-stop values produce a shallower depth of field (more background
        blur); higher values produce a deeper depth of field (more in focus).

        :param f_stop: F-number within the configured camera/lens limits.
        :return: dict with key 'camera_state' containing the updated camera state.
        """
        from physbooth._engine.camera_aperture import validate_aperture
        from physbooth._engine.camera_sensor import scene_capture_settings
        scene = self.composed_manager.scene_manager.scene
        from physbooth._engine.camera_exposure import physical_enabled, read_state
        cfg=scene_capture_settings(scene)
        from .camera_controls import capabilities
        if cfg['enabled'] and not capabilities(cfg)['adjustable_aperture']:
            raise ValueError('This lens has no independent aperture control')
        if physical_enabled(scene) and read_state(scene)['mode']=='S':raise ValueError('Aperture is automatic in S mode')
        f_stop = validate_aperture(f_stop, cfg, focal_mm=scene.camera.data.lens)
        self.composed_manager.camera_wrapper.set_aperture(f_stop, apply=True)
        from physbooth._engine.camera_exposure import physical_enabled, resolve_scene
        scene = self.composed_manager.scene_manager.scene
        if physical_enabled(scene):
            resolve_scene(scene)
        return {"camera_state": self.composed_manager.camera_wrapper.get_state_dict()}

    def _set_filters(self, **changes):
        from .camera_exposure import set_filters
        result = set_filters(self.composed_manager.scene_manager.scene, **changes)
        self.composed_manager.camera_wrapper.sync()
        return result

    def set_white_balance(self, **params):
        from physbooth.white_balance import setting
        from .camera_sensor import scene_capture_settings
        from .camera_exposure import read_state, write_state
        scene = self.composed_manager.scene_manager.scene
        if not scene_capture_settings(scene)["isp"]["enabled"]:
            raise ValueError("White balance requires the ISP")
        state = read_state(scene)
        state["white_balance"] = setting(params)
        write_state(scene, state)
        return {"white_balance": state["white_balance"]}

    def set_nd_filter(self, stops):
        return self._set_filters(nd_stops=stops)

    def set_diffusion_filter(self, kind, strength=None):
        mist = None if kind == "off" else dict(kind=kind, strength=strength)
        return self._set_filters(diffusion_filter=mist)

    def set_iso(self, iso: int = 100) -> dict:
        """Select a standard one-third-stop ISO100–12800 gain setting.

        A/S resolves its automatic parameter against the latest meter reference
        or AE-L lock. M retains shutter and aperture. Bounds remain enforced.
        """
        from physbooth._engine.camera_exposure import physical_enabled, validate_iso_selection, read_state, write_state, resolve_scene, describe
        validate_iso_selection(iso)
        scene = self.composed_manager.scene_manager.scene
        if not physical_enabled(scene):
            raise ValueError("set_iso requires physical camera capture")
        state = read_state(scene)
        state["iso"] = iso
        write_state(scene, state)
        resolve_scene(scene)
        self.composed_manager.camera_wrapper.sync()
        return {**describe(scene), "AEL_enabled": self._AEL_enabled,
                "camera_state": self.composed_manager.camera_wrapper.get_state_dict()}

    def rule_of_thirds(
        self,
        subject: str = "full_body",
        grid_index: int = 0,
    ) -> dict:
        """
        Frame the subject on one of the four Rule-of-Thirds power points.

        The camera rotates so the chosen body part lands on the selected
        intersection of the classic 3 x 3 grid.  Camera position and focal
        length stay unchanged; only the aiming direction is adjusted.

        :param subject: Which part of the subject to place on the grid point.
                        Accepted values:

            * ``"full_body"``   - whole-body centroid (default)
            * ``"body_center"`` - internal canonical mid-body centre
            * ``"hip"``         - photographer-facing alias for the mid-body centre
            * ``"head"``        - face / head
            * ``"chest"``       - upper torso
            * ``"waist"``       - hip area
            * ``"left_hand"``   - subject's left hand
            * ``"right_hand"``  - subject's right hand
            * ``"left_knee"``   - subject's left knee
            * ``"right_knee"``  - subject's right knee

        :param grid_index: Which power point to use:

            * ``0`` - upper-left intersection
            * ``1`` - upper-right intersection
            * ``2`` - lower-left intersection
            * ``3`` - lower-right intersection

        :return: dict with key ``'camera_state'`` containing the updated camera state.
        :raises ValueError: If *subject* is not recognised or *grid_index* is
                            not in 0-3.
        """
        if subject not in _BODY_PART_MAP:
            raise ValueError(
                f"Unknown subject '{subject}'. "
                f"Valid options: {sorted(_BODY_PART_MAP.keys())}"
            )
        if grid_index not in (0, 1, 2, 3):
            raise ValueError(f"grid_index must be 0, 1, 2, or 3, got {grid_index!r}")
        cache_key = _BODY_PART_MAP[subject]
        self.composed_manager._update_smpl_joint_cache()
        target_pos = self.composed_manager._get_cached_joint_position(cache_key)
        self.composed_manager.camera_wrapper.rule_of_thirds(
            target_pos_3d=target_pos, grid_index=grid_index, apply=True
        )
        return self._post_move()

    # ---------------
    # Auto-focus / Auto-exposure mode controls
    # ---------------

    def set_auto_focus(self, enabled: bool) -> dict:
        """
        Enable or disable continuous auto-focus on the human subject.

        When enabled (the default), the camera automatically adjusts the
        focus ring to keep the subject sharp after every move.  Disabling
        it locks the current focus distance so you can recompose freely
        without the focus plane shifting - useful for pre-focusing on an
        eye or a specific depth, then reframing.

        :param enabled: ``True`` to turn auto-focus on, ``False`` to lock
                        focus at its current distance.
        :return: dict with keys ``'auto_focus'`` (new state) and
                 ``'camera_state'``.
        """
        self._use_auto_focus = bool(enabled)
        self.composed_manager.camera_wrapper.camera_data[
            AUTO_FOCUS_KEY
        ] = self._use_auto_focus
        return {
            "auto_focus": self._use_auto_focus,
            "camera_state": self.composed_manager.camera_wrapper.get_state_dict(),
        }

    def set_focus_distance(self, distance_m):
        """Explicit MF overrides a focus object only after acquiring a distance."""
        wrapper = self.composed_manager.camera_wrapper
        dof = wrapper.camera_data.dof
        if not dof.use_dof:
            raise ValueError("Manual focus requires depth of field")
        if (type(distance_m) not in (int, float) or not math.isfinite(distance_m)
                or not 0 < distance_m <= dof.bl_rna.properties["focus_distance"].hard_max):
            raise ValueError("Focus distance must be a positive finite distance in metres")
        limited = self.composed_manager.focus_at_depth(distance_m)
        self.set_auto_focus(False)
        return {"applied": True, "focus_limited": True} if limited else {"applied": True}

    def focus_uv(self, uv_point):
        """Acquire one plane without touching metering, AEL or subject tracking on failure."""
        from .camera_meter_target import focus_depth
        scene = self.composed_manager.scene_manager.scene
        bpy.context.view_layer.update()
        depth = focus_depth(scene, uv_point)
        if depth is None:
            return {"applied": False, "reason": "target_unavailable"}
        return self.set_focus_distance(depth)

    def set_ae_lock(self, locked):
        """Lock/unlock the meter reference independently of camera mode."""
        if type(locked) is not bool:raise ValueError('locked must be boolean')
        self._set_ae_lock_state(locked)
        from physbooth._engine.camera_exposure import physical_enabled, describe
        scene=self.composed_manager.scene_manager.scene
        return dict(AEL_enabled=self._AEL_enabled,**(describe(scene) if physical_enabled(scene) else {}))

    def set_exposure_motion(self, enabled=None, zoom_delta_mm=None, pan_delta_deg=None,
                            tilt_delta_deg=None, roll_delta_deg=None):
        """Configure a temporary end-anchored capture sweep, never a camera move."""
        from physbooth._engine.camera_exposure_motion import set_exposure_motion
        return {'exposure_motion':set_exposure_motion(self.composed_manager.scene_manager.scene,
            enabled=enabled,zoom_delta_mm=zoom_delta_mm,pan_delta_deg=pan_delta_deg,
            tilt_delta_deg=tilt_delta_deg,roll_delta_deg=roll_delta_deg)}

    def set_camera_flash(self, enabled=None, output_level=None, sync=None, ttl_enabled=None):
        """Configure the manual on-camera pulse; capture fires it later."""
        from physbooth._engine.camera_flash import set_camera_flash
        scene = self.composed_manager.scene_manager.scene
        return {'camera_flash': set_camera_flash(scene, enabled=enabled, output_level=output_level, sync=sync, ttl_enabled=ttl_enabled)}

    def set_camera_mode(self, mode):
        from physbooth._engine.camera_exposure import physical_enabled, set_mode, describe
        scene=self.composed_manager.scene_manager.scene
        if not physical_enabled(scene):raise ValueError('Camera modes require physical capture')
        set_mode(scene,mode)
        return describe(scene)

    def set_shutter_speed(self, speed):
        """Choose one named shutter level from the configured camera list."""
        from physbooth._engine.camera_exposure import physical_enabled, read_state, write_state, resolve_scene, describe
        from physbooth._engine.camera_controls import validate_shutter
        from physbooth._engine.camera_sensor import scene_capture_settings
        scene=self.composed_manager.scene_manager.scene
        if not physical_enabled(scene):raise ValueError('Manual shutter requires physical capture')
        state=read_state(scene)
        from physbooth._engine.camera_controls import validate_mode
        validate_mode(state['mode'],scene_capture_settings(scene))
        if state['mode'] not in ('M','S'):raise ValueError('Set shutter in M or S mode')
        state['shutter_seconds']=validate_shutter(speed,scene_capture_settings(scene))
        write_state(scene,state);resolve_scene(scene)
        self.composed_manager.camera_wrapper.sync()
        return dict(shutter_selection=speed,**describe(scene))


    def adjust_exposure_compensation(
        self,
        ev_compensation: float = 0.0,
        ev_delta=None,
    ) -> dict:
        """
        Apply manual exposure compensation in EV stops.

        Physical aperture priority accumulates a persistent metering offset
        within [-2,+2] EV and resolves shutter; aperture and ISO remain fixed.
        It does not implicitly engage AEL. A separately locked meter reference
        also permits deliberate compensation changes without fresh metering.
        Legacy capture retains relative scene-EV adjustment and implicit AEL.

        :param ev_compensation: Relative EV compensation to apply.
                                Positive = brighter, negative = darker.
        :param ev_delta: Backward-compatible alias for ``ev_compensation``.
        :return: dict with keys ``'ev_compensation'``, ``'exposure_ev'``, and
                 ``'AEL_enabled'``.
        """
        if ev_delta is not None:
            ev_compensation = ev_delta
        from physbooth._engine.camera_exposure import physical_enabled, read_state, write_state, resolve_scene, describe
        scene = self.composed_manager.scene_manager.scene
        if physical_enabled(scene):
            requested = float(ev_compensation)
            if not math.isfinite(requested):
                raise ValueError("Exposure compensation must be finite")
            state = read_state(scene)
            if state["mode"] == "M":raise ValueError("Exposure compensation is inactive in manual mode")
            previous = state["exposure_compensation_ev"]
            state["exposure_compensation_ev"] = max(-2., min(2., previous + requested))
            write_state(scene, state)
            resolve_scene(scene)
            delta = state["exposure_compensation_ev"]-previous
            return {**describe(scene), "ev_compensation": delta, "ev_delta": delta,
                    "exposure_ev": self.composed_manager.scene_manager.get_exposure(),
                    "AEL_enabled": self._AEL_enabled}
        current_ev = float(self.composed_manager.scene_manager.get_exposure())
        self._set_ae_lock_state(True)
        requested_compensation = float(ev_compensation)
        new_ev = current_ev + requested_compensation
        self.composed_manager.scene_manager.set_exposure(new_ev)
        applied_ev = float(self.composed_manager.scene_manager.get_exposure())
        applied_compensation = applied_ev - current_ev
        return {
            "ev_compensation": round(applied_compensation, 4),
            "ev_delta": round(applied_compensation, 4),
            "exposure_ev": round(applied_ev, 4),
            "AEL_enabled": self._AEL_enabled,
        }

    def camera_meter_uv(
        self, uv_point=(0.5, 0.5), include_luminance: bool = False, *,
        adjust_exposure: bool = False, lock_exposure: bool = False,
    ) -> dict:
        """Spot-meter bottom-left screen UV; diagnostic defaults are read-only.

        Explicit adjust_exposure=True replaces the current meter reference,
        even under AEL. lock_exposure=True then locks that new reference.
        Otherwise AE remains enabled and later camera moves use the configured meter.
        Measurement/control failures retain the previous exposure and lock.
        """
        uv = validate_spot_metering(
            uv_point, adjust_exposure=adjust_exposure, lock_exposure=lock_exposure,
        )
        if include_luminance:
            meter = self.composed_manager.camera_meter_uv(
                uv_point=uv, include_luminance=True,
            )
            if not isinstance(meter, dict):
                raise RuntimeError("Meter did not return luminance diagnostics.")
            ev100 = float(meter["ev100"])
            result = {"uv_point": uv, "ev100": round(ev100, 4),
                      "luminance": float(meter["luminance"])}
        else:
            ev100 = float(self.composed_manager.camera_meter_uv(uv_point=uv))
            result = {"uv_point": uv, "ev100": round(ev100, 4)}
        if not adjust_exposure:
            return result
        result["uv_origin"] = "bottom-left"
        result["metering_mode"] = "spot"
        return self._apply_meter_exposure(ev100, result, lock_exposure=lock_exposure)

    def camera_meter_spot(self, uv_point) -> dict:
        """Meter and lock a visible bottom-left UV patch for this exposure."""
        result = self.camera_meter_uv(uv_point, adjust_exposure=True, lock_exposure=True)
        result["metering_mode"] = "spot"
        return result

    def camera_meter_matrix(self) -> dict:
        """Meter the whole frame and lock exposure; accepts no parameters."""
        reading = dict(self.composed_manager.camera_meter_matrix())
        ev100 = float(reading["ev100"])
        reading.update(ev100=round(ev100, 4), metering_mode="matrix")
        return self._apply_meter_exposure(ev100, reading, lock_exposure=True)

    def _apply_meter_exposure(self, ev100, result, *, lock_exposure):
        """Commit a real reading without changing camera mode."""
        if not math.isfinite(ev100):raise ValueError('Meter reading must be finite')
        from physbooth._engine.camera_exposure import STATE_KEY, LOCK_KEY, physical_enabled, read_state, write_state, resolve_scene, describe
        manager=self.composed_manager.scene_manager;scene=manager.scene
        owners=[scene]+([scene.camera.data] if scene.camera is not None else [])
        saved=[(owner,key,key in owner,owner.get(key)) for owner in owners for key in (STATE_KEY,LOCK_KEY)]
        old_exposure=scene.view_settings.exposure;old_aperture=scene.camera.data.dof.aperture_fstop
        try:
            if physical_enabled(scene):
                state=read_state(scene)
                state.update(metered_ev100=ev100,meter_provenance='measured')
                if lock_exposure:state.update(ae_lock_enabled=True,locked_ev100=ev100)
                # An explicit new meter replaces an existing lock without unlocking it.
                if state["ae_lock_enabled"]: state["locked_ev100"] = ev100
                write_state(scene,state);resolve_scene(scene,meter_ev100=ev100)
                from physbooth._engine.camera_meter_target import commit_reference
                commit_reference(scene, result["metering_mode"], result.get("uv_point"),
                                 origin="explicit", replace_locked=True)
                result.update(describe(scene))
            else:
                manager.adjust_exposure(ev100)
                if lock_exposure:self._set_ae_lock_state(True)
            self.composed_manager.camera_wrapper.sync()
            result.update(adjust_exposure=True,AEL_enabled=self._AEL_enabled,exposure_ev=round(manager.get_exposure(),4))
            return result
        except Exception:
            for owner,key,present,value in saved:
                if present:owner[key]=value
                elif key in owner:del owner[key]
            scene.camera.data.dof.aperture_fstop=old_aperture
            scene.view_settings.exposure=old_exposure
            raise


    def camera_meter_human(
        self,
        subject: str = "full_body",
        adjust_exposure: bool = True,
    ) -> dict:
        """
        Perform a spot-meter reading at the position of the chosen body part
        on the image plane and adjust the scene exposure so that area renders
        at 18 % middle-grey (standard reflective metering).

        This is the photographic equivalent of pointing a centre-weighted or
        spot meter at the subject: when ``adjust_exposure`` is true, the
        camera's exposure is set so the chosen body part is correctly exposed.
        If AEL (Auto-Exposure Lock) is active, exposure-setting calls are no-ops.
        Read-only calls with ``adjust_exposure=False`` still measure EV100.

        :param subject: Body part used as the metering target.  Accepts the
                        same values as :meth:`look_at_body_part`:

            * ``"full_body"``   - whole-body centroid (default)
            * ``"body_center"`` - internal canonical bounding-box centre
            * ``"hip"``         - photographer-facing alias for the bounding-box centre
            * ``"head"``        - face / head area
            * ``"chest"``       - upper torso
            * ``"waist"``       - hip / pelvis
            * ``"left_hand"``   - subject's left hand
            * ``"right_hand"``  - subject's right hand
            * ``"left_knee"``   - subject's left knee
            * ``"right_knee"``  - subject's right knee
            * ``"left_foot"``   - subject's left foot
            * ``"right_foot"``  - subject's right foot

        :return: dict with keys:

            * ``'ev100'``       - measured EV100 at the metered point
            * ``'uv'``          - projected Blender UV used for metering
            * ``'exposure_ev'`` - resulting scene exposure offset applied (EV stops)
        :raises ValueError: If ``subject`` is not one of the accepted values.
        """
        if subject not in _BODY_PART_MAP:
            raise ValueError(
                f"Unknown subject '{subject}'. "
                f"Valid options: {sorted(_BODY_PART_MAP.keys())}"
            )

        from physbooth._engine.camera_exposure import physical_enabled, read_state
        _scene=self.composed_manager.scene_manager.scene
        _lock_active=self._AEL_enabled and (not physical_enabled(_scene) or read_state(_scene)['mode']!='M')
        if _lock_active and adjust_exposure:
            # Auto-Exposure Lock is on: honour the lock and skip metering.
            exposure_ev = self.composed_manager.scene_manager.get_exposure()
            return {
                "ev100": None,
                "exposure_ev": exposure_ev,
                "skipped": True,
                "adjust_exposure": bool(adjust_exposure),
                "AEL_enabled": True,
            }

        cache_key = _BODY_PART_MAP[subject]
        meter_result = self.composed_manager.camera_meter_human(
            body_part=cache_key,
            adjust_exposure=bool(adjust_exposure),
        )
        exposure_ev = self.composed_manager.scene_manager.get_exposure()
        if not meter_result.get("metered", True):
            return {
                "ev100": None,
                "exposure_ev": exposure_ev,
                "skipped": True,
                "reason": meter_result["reason"],
                "adjust_exposure": bool(adjust_exposure),
                "AEL_enabled": self._AEL_enabled,
            }
        return {
            "ev100": meter_result.get("ev100"),
            "uv": meter_result.get("uv"),
            "exposure_ev": exposure_ev,
            "adjust_exposure": bool(adjust_exposure),
            "AEL_enabled": self._AEL_enabled,
        }

    def apply_lighting_preset(
        self,
        preset: str = "three_point",
        body_part: str = "head",
        energy: float = DEFAULT_LIGHT_ENERGY_W,
        color_temperature: float = 5500,
        name_prefix: str = "preset",
        collection_name: str = "",
        pivot_point=None,
        scale: float = 1.0,
        rotation: float = 0.0,
        rotation_axis: str = "Z",
    ) -> dict:
        """Apply a lighting preset with base power bounded to 1–200 W."""
        requested_energy = energy
        energy = clamp_light_energy(energy)
        target_collection = self._resolve_collection_name(collection_name)
        resolved_body_part = self._resolve_body_part_cache_key(body_part)
        self.composed_manager.apply_lighting_preset(
            preset=preset,
            body_part=resolved_body_part,
            energy=energy,
            color_temperature=color_temperature,
            name_prefix=name_prefix,
            collection_name=target_collection,
            pivot_point=pivot_point,
            scale=scale,
            rotation=rotation,
            rotation_axis=rotation_axis,
        )
        spec = self.composed_manager.get_light_group_spec(target_collection)
        from physbooth._engine.utils.lighting_presets import get_preset
        definition = get_preset(preset) if isinstance(preset, str) else preset
        first = definition['lights'][0]
        spec['preset_power'] = {'requested_base_w': requested_energy,
            'achieved_base_w': spec['lights'][first['name_suffix']]['energy'] / first.get('energy_scale', 1.)}
        return spec

    def control_light_group(
        self,
        collection_name: str = "",
        distance_delta: float = 0.0,
        horizontal_angle_delta: float = 0.0,
        vertical_angle_delta: float = 0.0,
        pivot_offset_local=None,
        scale_delta: float = 0.0,
        brightness_delta_ev: float = 0.0,
        color_temperature=None,
    ) -> dict:
        """Move emitters together and adjust brightness while preserving power ratios."""
        target_collection = self._resolve_collection_name(collection_name)
        return self.composed_manager.control_light_group(
            collection_name=target_collection,
            distance_delta=distance_delta,
            horizontal_angle_delta=horizontal_angle_delta,
            vertical_angle_delta=vertical_angle_delta,
            pivot_offset_local=pivot_offset_local,
            scale_delta=scale_delta,
            brightness_delta_ev=brightness_delta_ev,
            color_temperature=color_temperature,
        )

    def get_light_group_spec(self, collection_name: str = "") -> dict:
        """Return the active light-group spec for one collection."""
        target_collection = self._resolve_collection_name(collection_name)
        return self.composed_manager.get_light_group_spec(target_collection)

    def set_light(self, device_id: str, light_type=None, energy=None, color_temperature=None,
                  size=None, distance=None, azimuth=None, elevation=None, enabled=None,
                  collection_name: str = "") -> dict:
        """Create/update one emitter in the shared lighting frame, without requiring a preset."""
        from physbooth._engine.lighting_emitters import set_emitter
        target = self._resolve_collection_name(collection_name)
        manager = self.composed_manager
        manager._refresh_collection_context(target)
        def frame():
            _, pivot, right, forward, up = self._resolve_subject_basis_from_body_part('head')
            return dict(pivot=tuple(pivot), forward=tuple(forward), up=tuple(up))
        applied = set_emitter(manager._light_manager, device_id, frame_resolver=frame,
            light_type=light_type, energy=energy, color_temperature=color_temperature, size=size,
            distance=distance, azimuth=azimuth, elevation=elevation, enabled=enabled)
        return {**manager.get_light_group_spec(target), **applied}

    def _lighting_device_collection_name(self, collection_name: str) -> str:
        """Resolve device ownership without activating another camera/exposure."""
        return str(collection_name or self.composed_manager._current_collection_name or "").strip()

    def set_black_flag(
        self, device_id: str, position=None, width=None, height=None,
        rotation_euler=None, enabled=None, collection_name: str = "",
    ) -> dict:
        """Create/update an invisible negative-fill panel in the current step.

        Position is world space; size is in scene units; XYZ Euler angles use
        degrees. The panel lies in local XZ. It absorbs indirect fill without
        direct shadows or appearing in camera/reflection/refraction rays.
        """
        from physbooth._engine.lighting_occluders import set_light_occluder
        return set_light_occluder(
            self._lighting_device_collection_name(collection_name), device_id,
            position=position, width=width, height=height,
            rotation_euler=rotation_euler, enabled=enabled,
        )

    def set_reflector(
        self, device_id: str, width=None, height=None, tint=None, roughness=None,
        distance=None, azimuth=None, elevation=None, yaw=None, pitch=None, roll=None,
        pivot_point=None, enabled=None, collection_name: str = "",
    ) -> dict:
        """Create/update a passive reflector in the lighting frame; no emitted power.

        Distance/azimuth/elevation place the panel; yaw/pitch/roll tilt it from
        facing its anchor. Omitted update fields retain their authored values.
        """
        from physbooth._engine.lighting_reflectors import set_light_reflector
        target = self._lighting_device_collection_name(collection_name)

        def resolve_frame(body_part):
            from physbooth._engine.lighting_tools import LightGroupManager
            manager = LightGroupManager(collection_name=target)
            manager.sync_from_collection(target)
            if body_part is None and manager.get_effective_group_pivot() is not None:
                right, forward, up = manager._get_active_group_basis()
                pivot = manager.get_effective_group_pivot()
                anchor = "lighting_rig"
            else:
                anchor = body_part or "head"
                _, pivot, right, forward, up = self._resolve_subject_basis_from_body_part(anchor)
            return {"anchor": anchor, "pivot": list(pivot), "right": list(right),
                    "forward": list(forward), "up": list(up)}

        return set_light_reflector(target, device_id, frame_resolver=resolve_frame,
            width=width, height=height, tint=tint, roughness=roughness, distance=distance,
            azimuth=azimuth, elevation=elevation, yaw=yaw, pitch=pitch, roll=roll,
            pivot_point=pivot_point, enabled=enabled)

    def remove_lighting_device(self, device_id: str, collection_name: str = "") -> dict:
        """Remove one managed device by step-local ID; absent IDs are a no-op."""
        from physbooth._engine.lighting_devices import remove_device
        return remove_device(self._lighting_device_collection_name(collection_name), device_id)
