import bpy
import math
from mathutils import Vector, Matrix, Euler

from physbooth._engine.camera_naming import canonical_main_camera_base_name, collection_main_camera_name
from physbooth._engine.utils.blender_context import get_depsgraph, get_scene


def _move_with_collision(
    start_pos,
    end_pos,
    radius=0.1,
    max_iterations=4,
    *,
    scene=None,
    depsgraph=None,
    collision_filter=None,
    room_boundaries=(),
):
    """
    Move from start_pos to end_pos with collision detection and sliding.
    Uses scene ray casting for collision detection.
    
    Phase 2 implementation: iterative sliding with max iteration cap.
    
    :param start_pos: Starting position (Vector)
    :param end_pos: Desired end position (Vector)  
    :param radius: Buffer distance from surfaces (camera collision radius)
    :param max_iterations: Maximum slide iterations to prevent infinite loops
    :return: Final position after collision resolution
    """
    resolved_scene = get_scene(scene)
    resolved_depsgraph = depsgraph or get_depsgraph()
    
    current_pos = Vector(start_pos)
    target_pos = Vector(end_pos)
    remaining_movement = target_pos - current_pos
    
    for _ in range(max_iterations):
        move_length = remaining_movement.length
        
        # Stop if movement is negligible
        if move_length < 0.0001:
            break
        
        direction = remaining_movement.normalized()
        
        # Ray cast to detect collision
        ray_origin = current_pos.copy()
        ray_distance = move_length + radius
        for _excluded in range(64):
            hit, location, normal, index, obj, matrix = resolved_scene.ray_cast(
                resolved_depsgraph, ray_origin, direction, distance=ray_distance
            )
            if not hit or collision_filter is None or collision_filter(obj, matrix, resolved_depsgraph):
                break
            travel = (location-ray_origin).length + 1e-5
            ray_distance -= travel
            if ray_distance <= 0:
                hit = False
                break
            ray_origin = location + direction * 1e-5
        else:
            raise RuntimeError("Too many excluded surfaces along camera movement")
        
        # A hidden room envelope is absent from scene.ray_cast. Resolve the
        # nearest real obstacle and envelope together on every slide segment.
        for room in room_boundaries:
            limit = (location - current_pos).length if hit else move_length + radius
            boundary = room.exit_hit(current_pos, direction, limit)
            if boundary is not None:
                hit = True
                location, normal = boundary

        if not hit:
            # No collision - complete the movement
            current_pos += remaining_movement
            break
        
        # Calculate distance to surface
        hit_distance = (location - current_pos).length
        safe_distance = hit_distance - radius
        
        if safe_distance > move_length:
            # Collision is beyond our movement - complete the movement
            current_pos += remaining_movement
            break
        
        # Move to safe distance from surface
        if safe_distance > 0.001:
            current_pos += direction * safe_distance
        
        # Calculate remaining movement to redirect
        traveled = max(safe_distance, 0)
        remaining_distance = move_length - traveled
        
        if remaining_distance < 0.001:
            break
        
        # Slide: project remaining movement onto surface tangent plane
        remaining_vec = direction * remaining_distance
        # Remove component along normal: slide = v - (v·n)n
        slide_movement = remaining_vec - (remaining_vec.dot(normal) * normal)
        
        remaining_movement = slide_movement
    
    return current_pos


def _translate_local(camera_wrapper, local_axis, distance, *, apply=False, physical=False):
    """Move a camera wrapper along one local axis using a shared translation path."""
    if not math.isfinite(distance):
        raise ValueError(
            f"translate_local: distance must be a finite number, got {distance!r}"
        )

    current_matrix = camera_wrapper._get_matrix_from_state()
    axis_vec = current_matrix.to_3x3() @ Vector(local_axis)
    start_pos = camera_wrapper._location.copy()
    desired_pos = start_pos + axis_vec * distance

    if physical:
        camera_wrapper._location = camera_wrapper._resolve_movement(start_pos, desired_pos)
    else:
        camera_wrapper._location = desired_pos

    if apply:
        camera_wrapper.apply()
    return camera_wrapper


class CameraOperators:
    """
    Stateless static methods for basic camera manipulation.
    Includes advanced framing tools.
    All methods now operate on CameraWrapper objects.
    """

    @staticmethod
    def pan(camera_wrapper, degrees, apply=False):
        """Rotates camera around Local Y axis (left/right swivel)."""
        if not math.isfinite(degrees):
            raise ValueError(f"pan: degrees must be a finite number, got {degrees!r}")
        current_matrix = camera_wrapper._get_matrix_from_state()
        local_rot = Matrix.Rotation(math.radians(-degrees), 4, 'Y')
        new_matrix = current_matrix @ local_rot
        camera_wrapper._set_rotation_from_matrix(new_matrix)
        if apply:
            camera_wrapper.apply()
        return camera_wrapper

    @staticmethod
    def tilt(camera_wrapper, degrees, apply=False):
        """Rotates camera around Local X axis (up/down tilt)."""
        if not math.isfinite(degrees):
            raise ValueError(f"tilt: degrees must be a finite number, got {degrees!r}")
        current_matrix = camera_wrapper._get_matrix_from_state()
        local_rot = Matrix.Rotation(math.radians(degrees), 4, 'X')
        new_matrix = current_matrix @ local_rot
        camera_wrapper._set_rotation_from_matrix(new_matrix)
        if apply:
            camera_wrapper.apply()
        return camera_wrapper

    @staticmethod
    def roll(camera_wrapper, degrees, apply=False):
        """Rotates camera around Local Z axis (Dutch angle/horizon tilt)."""
        if not math.isfinite(degrees):
            raise ValueError(f"roll: degrees must be a finite number, got {degrees!r}")
        current_matrix = camera_wrapper._get_matrix_from_state()
        local_rot = Matrix.Rotation(math.radians(degrees), 4, 'Z')
        new_matrix = current_matrix @ local_rot
        camera_wrapper._set_rotation_from_matrix(new_matrix)
        if apply:
            camera_wrapper.apply()
        return camera_wrapper

    @staticmethod
    def dolly(camera_wrapper, distance, apply=False, physical=False):
        """Moves camera along Local Z axis (forward/backward). Positive = forward."""
        return _translate_local(
            camera_wrapper,
            (0.0, 0.0, -1.0),
            distance,
            apply=apply,
            physical=physical,
        )

    @staticmethod
    def truck(camera_wrapper, distance, apply=False, physical=False):
        """Moves camera along Local X axis (left/right). Positive = right."""
        return _translate_local(
            camera_wrapper,
            (1.0, 0.0, 0.0),
            distance,
            apply=apply,
            physical=physical,
        )

    @staticmethod
    def pedestal(camera_wrapper, distance, apply=False, physical=False):
        """Moves camera along Local Y axis (up/down). Positive = up."""
        return _translate_local(
            camera_wrapper,
            (0.0, 1.0, 0.0),
            distance,
            apply=apply,
            physical=physical,
        )


    @staticmethod
    def zoom(camera_wrapper, focal_length, apply=False):
        """
        Changes focal length without adjusting camera position.
        This will change the apparent size of objects in frame.

        :param camera_wrapper: The CameraWrapper object
        :param focal_length: New focal length in mm
        """
        if not math.isfinite(focal_length) or focal_length <= 0:
            raise ValueError(f"zoom: focal_length must be a positive finite number, got {focal_length!r}")
        camera_wrapper._focal_length = focal_length
        if apply:
            camera_wrapper.apply()
        return camera_wrapper
    


    @staticmethod
    def dolly_zoom(camera_wrapper, focal_length, target_pos_3d, apply=False, physical=False):
        """
        Changes focal length while adjusting camera distance to maintain target size.
        Moves camera along its local -Z axis (forward/backward).
        Classic "Vertigo" / "Hitchcock" effect.

        :param camera_wrapper: The CameraWrapper object
        :param focal_length: New focal length in mm
        :param target_pos_3d: Vector or tuple (x,y,z) of the target point in World Space
        :param physical: If True, use collision detection with sliding
        """
        if not math.isfinite(focal_length) or focal_length <= 0:
            raise ValueError(f"dolly_zoom: focal_length must be a positive finite number, got {focal_length!r}")
        target = Vector(target_pos_3d)
        cam_loc = camera_wrapper._location

        # Get current focal length
        current_focal = camera_wrapper._focal_length

        # Calculate current distance to target
        current_distance = (target - cam_loc).length

        # Calculate new distance to maintain apparent size
        # apparent_size ∝ focal_length / distance
        # To maintain size: new_distance / new_focal = current_distance / current_focal
        new_distance = current_distance * (focal_length / current_focal)

        # Calculate movement needed (positive = need more distance = move backward)
        distance_change = new_distance - current_distance

        # Get camera's forward vector (local -Z axis, points toward target)
        current_matrix = camera_wrapper._get_matrix_from_state()
        forward_vec = current_matrix.to_3x3() @ Vector((0.0, 0.0, -1.0))

        # Move OPPOSITE to forward when we need more distance
        # (subtract because forward points toward target)
        start_pos = camera_wrapper._location.copy()
        desired_pos = start_pos - forward_vec * distance_change

        if physical:
            camera_wrapper._location = camera_wrapper._resolve_movement(start_pos, desired_pos)
        else:
            camera_wrapper._location = desired_pos

        # Update focal length
        camera_wrapper._focal_length = focal_length

        if apply:
            camera_wrapper.apply()
        return camera_wrapper


    @staticmethod
    def set_aperture(camera_wrapper, f_stop, apply=False):
        """
        Sets the camera aperture (F-number/f-stop).

        :param camera_wrapper: The CameraWrapper object
        :param f_stop: F-number value (e.g., 2.8, 5.6, 8, 16)
                      Lower values = larger aperture = shallower depth of field
                      Higher values = smaller aperture = deeper depth of field
        """
        from physbooth._engine.camera_aperture import validate_aperture
        from physbooth._engine.camera_sensor import scene_capture_settings
        f_stop = validate_aperture(f_stop, scene_capture_settings(bpy.context.scene))
        camera_wrapper._f_stop = f_stop
        if apply:
            camera_wrapper.apply()
        return camera_wrapper
    
    #the focus on is defined in scene_tools.py since it needs to access the scene manager for raycasting and distance calculation

    @staticmethod
    def look_at(
        camera_wrapper,
        target_pos_3d,
        screen_pos_2d=(0.5, 0.5),
        up_vector="default",
        apply=False,
    ):
        u, v = screen_pos_2d
        if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
            raise ValueError(
                f"look_at: screen_pos_2d coordinates must each be in [0, 1], got ({u}, {v})"
            )
        target = Vector(target_pos_3d)
        cam_loc = camera_wrapper._location

        # Direction from camera to target
        direction = (target - cam_loc).normalized()

        # Resolve up_vector. The default behavior preserves the current dutch
        # angle / bank by reusing the camera's live local up axis.
        if up_vector == "default" or up_vector is None:
            current_matrix = camera_wrapper._get_matrix_from_state()
            up = current_matrix.to_3x3() @ Vector((0.0, 1.0, 0.0))
        else:
            up = Vector(up_vector).normalized()

        # Build camera orientation matrix
        # Camera looks down -Z axis in Blender, so +Z points away from target
        forward = -direction

        # FIX 1: Correct cross product order
        right = up.cross(forward)

        # Handle gimbal lock (forward parallel to up)
        if right.length < 0.0001:
            if abs(forward.z) < 0.9:
                right = Vector((0, 0, 1)).cross(forward)
            else:
                right = Vector((1, 0, 0)).cross(forward)

        right = right.normalized()
        up_corrected = forward.cross(right).normalized()

        # FIX 2: Build rotation matrix with basis vectors as COLUMNS
        rot_matrix = Matrix.Identity(4)
        rot_matrix[0][0], rot_matrix[1][0], rot_matrix[2][0] = right
        rot_matrix[0][1], rot_matrix[1][1], rot_matrix[2][1] = up_corrected
        rot_matrix[0][2], rot_matrix[1][2], rot_matrix[2][2] = forward

        # Handle non-centered screen position
        if ((u, v) != (0.5, 0.5) or camera_wrapper.camera_data.shift_x
                or camera_wrapper.camera_data.shift_y):
            camera_wrapper._set_rotation_from_matrix(rot_matrix)
            camera_wrapper.apply()

            scene = bpy.context.scene
            frame = camera_wrapper.camera_data.view_frame(scene=scene)

            # Blender frame order: top-right, bottom-right, bottom-left, top-left.
            bottom_left = frame[2]
            ray = (bottom_left + u * (frame[1] - bottom_left)
                   + v * (frame[3] - bottom_left)).normalized()
            direction_local = rot_matrix.inverted().to_3x3() @ direction
            adjustment = ray.rotation_difference(direction_local)
            adjusted_matrix = rot_matrix @ adjustment.to_matrix().to_4x4()

            if up_vector is not None:
                # Solve both screen coordinates while retaining the reference
                # up plane. Rebuilding up after ray alignment changes the UV.
                axis_up = up.normalized()
                vertical = direction.dot(axis_up)
                horizontal = direction - vertical * axis_up
                x, y, depth = ray.x, ray.y, -ray.z
                pitch_radius_sq = y * y + depth * depth
                remaining = pitch_radius_sq - vertical * vertical
                if remaining > 1e-10 and horizontal.length_squared > 1e-10:
                    along = math.sqrt(remaining)
                    heading = (along * horizontal + x * axis_up.cross(horizontal)).normalized()
                    cosine = (along * depth + vertical * y) / pitch_radius_sq
                    sine = (vertical * depth - along * y) / pitch_radius_sq
                    optical_forward = cosine * heading + sine * axis_up
                    new_right = heading.cross(axis_up).normalized()
                    new_up = cosine * axis_up - sine * heading
                    adjusted_matrix = Matrix((new_right, new_up, -optical_forward)).transposed().to_4x4()
                # At a pole, exact UV and a fixed up plane can be incompatible.
                # Retain the exact ray alignment; roll is then underdetermined.

            camera_wrapper._set_rotation_from_matrix(adjusted_matrix)
        else:
            camera_wrapper._set_rotation_from_matrix(rot_matrix)

        if apply:
            camera_wrapper.apply()
        return camera_wrapper

    @staticmethod
    def rule_of_thirds(
        camera_wrapper, target_pos_3d, grid_index, up_vector="default", apply=False
    ):
        """
        Points the camera at the target, placing the target on a Rule of Thirds intersection.

        :param grid_index:
            0: Top-Left
            1: Top-Right
            2: Bottom-Left
            3: Bottom-Right
        :param up_vector: World space up direction.
                        "default" - uses camera's initial up vector
                        None - preserves current roll
                        tuple/Vector - explicit up vector
        """
        grids = {
            0: (0.333, 0.666),  # Top-Left
            1: (0.666, 0.666),  # Top-Right
            2: (0.333, 0.333),  # Bottom-Left
            3: (0.666, 0.333),  # Bottom-Right
        }

        target_uv = grids.get(grid_index)
        if target_uv is None:
            return camera_wrapper  # invalid index → no-op

        CameraOperators.look_at(
            camera_wrapper, target_pos_3d, target_uv, up_vector, apply=apply
        )
        return camera_wrapper

    @staticmethod
    def orbit(camera_wrapper, pivot_point_3d, degrees, axis="horizontal", apply=False, physical=False, collision_filter=None):
        """
        Orbits the camera around a specific 3D pivot point.
        Maintains the pivot point's exact position on the image plane.

        :param camera_wrapper: The CameraWrapper object
        :param pivot_point_3d: Vector or tuple (x,y,z) to rotate around
        :param degrees: Angle in degrees
        :param axis: 'horizontal' (left/right orbit) or 'vertical' (up/down orbit/crane)
        :param physical: If True, use collision detection with sliding
        """
        if not math.isfinite(degrees):
            raise ValueError(f"orbit: degrees must be a finite number, got {degrees!r}")
        pivot = Vector(pivot_point_3d)
        cam_loc = camera_wrapper._location

        # Calculate the vector from Pivot to Camera
        arm_vector = cam_loc - pivot

        # Get camera coordinate frame from current state
        current_matrix = camera_wrapper._get_matrix_from_state()

        if axis == "horizontal":
            # Rotate around camera's Up (Y) axis for horizontal orbiting
            rotation_axis = current_matrix.to_3x3() @ Vector((0.0, 1.0, 0.0))
            angle = math.radians(-degrees)  # Negative for intuitive direction
        elif axis == "vertical":
            # Rotate around camera's Right (X) axis for vertical orbiting (crane)
            rotation_axis = current_matrix.to_3x3() @ Vector((1.0, 0.0, 0.0))
            angle = math.radians(degrees)
        else:
            raise ValueError(
                f"Invalid axis '{axis}'. Must be 'horizontal' or 'vertical'."
            )

        # Create Rotation Matrix
        rot_mat = Matrix.Rotation(angle, 4, rotation_axis)

        # Rotate the Position
        new_arm_vector = rot_mat @ arm_vector
        start_pos = camera_wrapper._location.copy()
        desired_pos = pivot + new_arm_vector
        
        if physical:
            camera_wrapper._location = camera_wrapper._resolve_movement(
                start_pos, desired_pos, collision_filter
            )
        else:
            camera_wrapper._location = desired_pos

        # Rotate the Camera Orientation
        current_world_matrix = camera_wrapper._get_matrix_from_state()
        new_matrix = rot_mat @ current_world_matrix
        camera_wrapper._set_rotation_from_matrix(new_matrix)

        if apply:
            camera_wrapper.apply()
        return camera_wrapper

class CameraWrapper:
    """
    A stateful wrapper around a Blender Camera Object.
    Provides methods that modify the camera's position and orientation.
    Stores camera state: extrinsics (SE(3)), intrinsics, and aperture.
    """

    def __init__(self, collection_name=None, camera_name=None, camera_obj=None):
        """
        Initialize the wrapper with a camera from a collection, by name, or direct object.

        :param collection_name: Name of the collection containing the camera
        :param camera_name: Name of the camera object (can be used with or without collection_name)
        :param camera_obj: Direct Blender camera object

        Priority:
        1. camera_obj (if provided, use directly)
        2. collection_name + camera_name (find specific camera in collection)
        3. camera_name only (find camera by name in scene)
        4. collection_name only (find first camera in collection)
        """
        self.camera_obj = None
        self.collision_filter = None
        self.room_boundaries = ()
        self.last_movement = None

        if camera_obj:
            self.camera_obj = camera_obj
        elif collection_name and camera_name:
            # Find specific camera in specific collection
            self.camera_obj = self._get_camera_from_collection(
                collection_name, camera_name
            )
        elif collection_name:
            # Find first camera in collection
            self.camera_obj = self._get_camera_from_collection(collection_name)
        elif camera_name:
            # Find camera by name in scene
            self.camera_obj = bpy.data.objects.get(camera_name)
            if self.camera_obj and self.camera_obj.type != "CAMERA":
                raise ValueError(f"Object '{camera_name}' is not a camera")

        if not self.camera_obj:
            raise ValueError("Camera not found")

        # Cache the camera data
        self.camera_data = self.camera_obj.data

        # Initialize state storage
        self._sync_from_blender()

        # Store initial up vector for default behavior
        self._initial_up_vector = self._get_matrix_from_state().to_3x3() @ Vector(
            (0.0, 1.0, 0.0)
        )

    @staticmethod
    def _get_camera_from_collection(collection_name, camera_name=None):
        """
        Get camera from collection.

        :param collection_name: Name of the collection
        :param camera_name: Optional name of specific camera to find
        :return: Camera object or None
        """
        col = bpy.data.collections.get(collection_name)
        if not col:
            return None

        cameras = [obj for obj in col.objects if obj.type == "CAMERA"]

        if not cameras:
            return None

        if camera_name:
            # Prefer the requested exact name, then the deterministic step/main
            # name variants before falling back to the first non-aux camera for
            # backward compatibility with older Blender auto-suffixed copies.
            base_name = canonical_main_camera_base_name(camera_name)
            candidate_names = [
                camera_name,
                collection_main_camera_name(collection_name, base_name),
                base_name,
            ]
            for candidate_name in dict.fromkeys(candidate_names):
                match = next(
                    (cam for cam in cameras if cam.name == candidate_name),
                    None,
                )
                if match is not None:
                    return match

            if "Aux" not in camera_name:
                return next((cam for cam in cameras if "Aux" not in cam.name), None)
            return None
        else:
            # Return first camera
            return next((cam for cam in cameras if "Aux" not in cam.name), cameras[0])

    def _sync_from_blender(self):
        """Sync internal state from current Blender camera configuration."""
        # Blender converts the active orientation when switching modes. Reading
        # rotation_euler before this can return stale angles, and writes to it
        # would have no effect on the rendered camera.
        if self.camera_obj.rotation_mode in {"QUATERNION", "AXIS_ANGLE"}:
            self.camera_obj.rotation_mode = "XYZ"

        # Extrinsics (SE(3))
        self._location = self.camera_obj.location.copy()
        self._rotation_euler = self.camera_obj.rotation_euler.copy()
        self._rotation_mode = self.camera_obj.rotation_mode

        # Intrinsics (individual parameters, not matrix)
        self._focal_length = self.camera_data.lens  # in mm
        self._sensor_width = self.camera_data.sensor_width  # in mm
        self._sensor_height = self.camera_data.sensor_height  # in mm
        self._sensor_fit = self.camera_data.sensor_fit

        # Principal point offset (shift)
        self._shift_x = self.camera_data.shift_x
        self._shift_y = self.camera_data.shift_y

        # Aperture (F-number)
        self._f_stop = self.camera_data.dof.aperture_fstop
        self._focus_distance = self.camera_data.dof.focus_distance

    def apply(self):
        """Apply internal state to Blender camera object."""
        # Extrinsics
        self.camera_obj.location = self._location.copy()
        self.camera_obj.rotation_euler = self._rotation_euler.copy()

        # Intrinsics
        self.camera_data.lens = self._focal_length
        self.camera_data.sensor_width = self._sensor_width
        self.camera_data.sensor_height = self._sensor_height
        self.camera_data.sensor_fit = self._sensor_fit
        self.camera_data.shift_x = self._shift_x
        self.camera_data.shift_y = self._shift_y

        # Aperture
        self.camera_data.dof.aperture_fstop = self._f_stop

        # dof
        self.camera_data.dof.focus_distance = self._focus_distance
        return self

    def _resolve_movement(self, start, target, extra_filter=None):
        def blocks(obj, matrix, graph):
            if self.collision_filter and not self.collision_filter(obj, matrix, graph):
                return False
            return extra_filter is None or extra_filter(obj)

        end = _move_with_collision(
            start, target, collision_filter=blocks, room_boundaries=self.room_boundaries
        )
        # Measure endpoint error too: a slide may preserve most of the distance.
        error = math.dist(target, end)
        self.last_movement = {
            "requested_distance_m": math.dist(start, target),
            "actual_distance_m": math.dist(start, end),
            "target_error_m": error,
            "movement_limited": error >= 0.0001,
        }
        return end

    def _get_matrix_from_state(self):
        """Construct world matrix from current internal state."""
        mat = self._rotation_euler.to_matrix().to_4x4()
        mat.translation = self._location
        return mat

    def _set_rotation_from_matrix(self, matrix):
        """Extract rotation from matrix and update internal state."""
        self._rotation_euler = matrix.to_euler(self._rotation_mode)

    # --- Extrinsics Getters/Setters ---

    @property
    def location(self):
        """Get camera location (translation) in world space."""
        return self._location.copy()

    @location.setter
    def location(self, value):
        """Set camera location (translation) in world space."""
        self._location = Vector(value)

    @property
    def rotation_euler(self):
        """Get camera rotation in Euler angles."""
        return self._rotation_euler.copy()

    @rotation_euler.setter
    def rotation_euler(self, value):
        """Set camera rotation in Euler angles."""
        if isinstance(value, Euler):
            self._rotation_euler = value.copy()
        else:
            self._rotation_euler = Euler(value, self._rotation_mode)

    @property
    def focus_distance(self):
        """Get focus distance in meters."""
        return self._focus_distance

    @focus_distance.setter
    def focus_distance(self, value):
        """Set focus distance in meters."""
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"focus_distance must be a non-negative finite number, got {value!r}")
        self._focus_distance = value

    @property
    def matrix_world(self):
        """Get camera's world transformation matrix (SE(3))."""
        return self._get_matrix_from_state()

    @matrix_world.setter
    def matrix_world(self, value):
        """Set camera's world transformation matrix (SE(3))."""
        self._location = value.translation.copy()
        self._set_rotation_from_matrix(value)

    # --- Intrinsics Getters/Setters ---

    @property
    def focal_length(self):
        """Get focal length in mm."""
        return self._focal_length

    @focal_length.setter
    def focal_length(self, value):
        """Set focal length in mm."""
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"focal_length must be a positive finite number, got {value!r}")
        self._focal_length = value

    @property
    def sensor_width(self):
        """Get sensor width in mm."""
        return self._sensor_width

    @sensor_width.setter
    def sensor_width(self, value):
        """Set sensor width in mm."""
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"sensor_width must be a positive finite number, got {value!r}")
        self._sensor_width = value

    @property
    def sensor_height(self):
        """Get sensor height in mm."""
        return self._sensor_height

    @sensor_height.setter
    def sensor_height(self, value):
        """Set sensor height in mm."""
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"sensor_height must be a positive finite number, got {value!r}")
        self._sensor_height = value

    @property
    def sensor_fit(self):
        """Get sensor fit mode ('AUTO', 'HORIZONTAL', 'VERTICAL')."""
        return self._sensor_fit

    @sensor_fit.setter
    def sensor_fit(self, value):
        """Set sensor fit mode ('AUTO', 'HORIZONTAL', 'VERTICAL')."""
        _valid_fits = {'AUTO', 'HORIZONTAL', 'VERTICAL'}
        if value not in _valid_fits:
            raise ValueError(f"sensor_fit must be one of {sorted(_valid_fits)}, got {value!r}")
        self._sensor_fit = value

    @property
    def shift_x(self):
        """Get horizontal shift (principal point x offset)."""
        return self._shift_x

    @shift_x.setter
    def shift_x(self, value):
        """Set horizontal shift (principal point x offset)."""
        self._shift_x = value

    @property
    def shift_y(self):
        """Get vertical shift (principal point y offset)."""
        return self._shift_y

    @shift_y.setter
    def shift_y(self, value):
        """Set vertical shift (principal point y offset)."""
        self._shift_y = value

    # --- Aperture Getter/Setter ---

    @property
    def f_stop(self):
        """Get F-number (aperture f-stop)."""
        return self._f_stop

    @f_stop.setter
    def f_stop(self, value):
        """Set F-number (aperture f-stop)."""
        from physbooth._engine.camera_aperture import validate_aperture
        from physbooth._engine.camera_sensor import scene_capture_settings
        self._f_stop = validate_aperture(value, scene_capture_settings(bpy.context.scene))

    # --- Initial Up Vector Getter ---

    @property
    def initial_up_vector(self):
        """Get the camera's initial up vector recorded during initialization."""
        return self._initial_up_vector.copy()

    # --- Camera Operations (using CameraOperators) ---

    def pan(self, degrees, apply=False):
        """Rotate camera around Local Y axis (left/right swivel)."""
        return CameraOperators.pan(self, degrees, apply)

    def tilt(self, degrees, apply=False):
        """Rotate camera around Local X axis (up/down tilt)."""
        return CameraOperators.tilt(self, degrees, apply)

    def roll(self, degrees, apply=False):
        """Rotate camera around Local Z axis (Dutch angle/horizon tilt)."""
        return CameraOperators.roll(self, degrees, apply)

    def dolly(self, distance, apply=False, physical=False):
        """Move camera along Local Z axis (forward/backward). Positive = forward."""
        return CameraOperators.dolly(self, distance, apply, physical)

    def truck(self, distance, apply=False, physical=False):
        """Move camera along Local X axis (left/right). Positive = right."""
        return CameraOperators.truck(self, distance, apply, physical)

    def pedestal(self, distance, apply=False, physical=False):
        """Move camera along Local Y axis (up/down). Positive = up."""
        return CameraOperators.pedestal(self, distance, apply, physical)

    def zoom(self, focal_length, apply=False):
        """
        Change focal length without moving camera.
        This will change the apparent size of objects in frame.
        """
        return CameraOperators.zoom(self, focal_length, apply)

    def dolly_zoom(self, focal_length, target_pos_3d, apply=False, physical=False):
        """
        Change focal length while maintaining target size (Vertigo effect).
        
        :param focal_length: New focal length in mm
        :param target_pos_3d: Target point to maintain size of
        :param physical: If True, use collision detection with sliding
        """
        return CameraOperators.dolly_zoom(self, focal_length, target_pos_3d, apply, physical)

    def set_aperture(self, f_stop, apply=False):
        """Set camera aperture (F-number)."""
        return CameraOperators.set_aperture(self, f_stop, apply)

    def look_at(
        self, target_pos_3d, screen_pos_2d=(0.5, 0.5), up_vector="default", apply=False
    ):
        """
        Rotate camera so target appears at specified screen position.

        :param up_vector: "default" - preserves current roll / dutch angle
                        None - preserves current roll
                        tuple/Vector - explicit up vector like (0, 0, 1)
        """
        return CameraOperators.look_at(
            self, target_pos_3d, screen_pos_2d, up_vector, apply
        )

    def rule_of_thirds(
        self, target_pos_3d, grid_index, up_vector="default", apply=False
    ):
        """
        Point camera at target using Rule of Thirds positioning.

        :param up_vector: "default" - preserves current roll / dutch angle
                        None - preserves current roll
                        tuple/Vector - explicit up vector
        """
        return CameraOperators.rule_of_thirds(
            self, target_pos_3d, grid_index, up_vector, apply
        )

    def orbit(self, pivot_point_3d, degrees, axis="horizontal", apply=False, physical=False, collision_filter=None):
        """
        Orbit camera around a pivot point.

        :param pivot_point_3d: 3D point to orbit around
        :param degrees: Rotation angle in degrees
        :param axis: 'horizontal' for left/right, 'vertical' for up/down (crane)
        :param physical: If True, use collision detection with sliding
        """
        return CameraOperators.orbit(self, pivot_point_3d, degrees, axis, apply, physical, collision_filter)

    def focus_on(self, target_obj: bpy.types.Object, apply: bool = False):
        """
        Set focus distance to the distance between camera and target object.
        Does nothing if DOF is not enabled.

        :param target_obj: Blender object to focus on
        :param apply: If True, apply all pending changes
        :return: self for method chaining
        """
        if not self.camera_data.dof.use_dof:
            return self

        target_location = target_obj.matrix_world.translation
        distance = (target_location - self._location).length
        self._focus_distance = distance

        if apply:
            self.apply()

        return self

    def set_focus_distance(self, distance: float, apply: bool = False):
        """
        Set focus distance directly.
        Does nothing if DOF is not enabled.

        :param distance: Focus distance in meters
        :param apply: If True, apply all pending changes
        :return: self for method chaining
        """
        if not math.isfinite(distance) or distance < 0:
            raise ValueError(f"set_focus_distance: distance must be a non-negative finite number, got {distance!r}")
        if not self.camera_data.dof.use_dof:
            return self

        self._focus_distance = distance

        if apply:
            self.apply()

        return self

    # --- State Management ---

    def sync(self):
        """Sync internal state from Blender object."""
        self._sync_from_blender()
        return self

    def get_state_dict(self):
        """Return camera state, including persisted physical capture settings."""
        from physbooth._engine.camera_exposure import STATE_KEY
        import json
        capture = json.loads(self.camera_data[STATE_KEY]) if STATE_KEY in self.camera_data else None
        return {
            **({"capture_state": capture} if capture is not None else {}),
            "location": tuple(self._location),
            "rotation_euler": tuple(self._rotation_euler),
            "rotation_mode": self._rotation_mode,
            "focal_length": self._focal_length,
            "sensor_width": self._sensor_width,
            "sensor_height": self._sensor_height,
            "sensor_fit": self._sensor_fit,
            "shift_x": self._shift_x,
            "shift_y": self._shift_y,
            "f_stop": self._f_stop,
            "focus_distance": self._focus_distance,
        }

    def set_state_dict(self, state_dict):
        """Set camera state from a dictionary."""
        if "capture_state" in state_dict:
            from physbooth._engine.camera_exposure import STATE_KEY, validate_state
            import json
            capture = validate_state(state_dict["capture_state"])
            self.camera_data[STATE_KEY] = json.dumps(capture)
            from physbooth._engine.camera_exposure import write_state
            if bpy.context.scene.camera == self.camera_obj:
                write_state(bpy.context.scene, capture, camera=self.camera_obj)
        self._location = Vector(state_dict["location"])
        self._rotation_mode = state_dict.get("rotation_mode", "XYZ")
        self._rotation_euler = Euler(state_dict["rotation_euler"], self._rotation_mode)
        self._focal_length = state_dict["focal_length"]
        self._sensor_width = state_dict["sensor_width"]
        self._sensor_height = state_dict["sensor_height"]
        self._sensor_fit = state_dict["sensor_fit"]
        self._shift_x = state_dict["shift_x"]
        self._shift_y = state_dict["shift_y"]
        self._f_stop = state_dict["f_stop"]
        self._focus_distance = state_dict["focus_distance"]
        return self

    # --- Context Manager for Batch Operations ---

    def __enter__(self):
        """
        Enter context manager for batch operations.

        Usage:
            with cam:
                cam.pan(30)
                cam.tilt(15)
                cam.truck(2)
            # Changes automatically applied on exit
        """
        return self

    def __exit__(self, *args):
        """Exit context manager - apply all changes."""
        self.apply()
