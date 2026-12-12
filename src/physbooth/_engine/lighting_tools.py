import bpy
import json
import math
import re
from contextvars import ContextVar

# Request-local compatibility for historical generated lighting actions.
_LIGHT_ANGLE_CONVENTION = ContextVar("light_angle_convention", default="spherical_v1")
from mathutils import Vector, Matrix, Euler

from physbooth._engine.utils.lighting_presets import get_preset
from physbooth._engine.lighting_occluders import read_light_occluders
from physbooth._engine.lighting_reflectors import read_light_reflectors
from physbooth._engine.lighting_devices import DEVICE_ID, DEVICE_KIND, ENABLED, CONTRACT, enumerate_devices, register_device, find_device, remove_device
from physbooth._engine.lighting_limits import group_brightness, preset_base_power


# Supported light types
SUPPORTED_LIGHT_TYPES = {'POINT', 'AREA', 'SPOT'}
_LIGHT_ROLE_PROP = "a3pose_light_role"
_LIGHT_GROUP_PREFIX_PROP = "a3pose_light_group_prefix"
_LIGHT_GROUP_PRESET_PROP = "a3pose_light_group_preset"
_LIGHT_GROUP_PIVOT_PROP = "a3pose_light_group_pivot_point"
_LIGHT_GROUP_SCALE_PROP = "a3pose_light_group_scale"
_LIGHT_GROUP_ROTATION_PROP = "a3pose_light_group_rotation"
_LIGHT_GROUP_ROTATION_AXIS_PROP = "a3pose_light_group_rotation_axis"
_LIGHT_GROUP_FORWARD_DIRECTION_PROP = "a3pose_light_group_forward_direction"
_LIGHT_GROUP_UP_DIRECTION_PROP = "a3pose_light_group_up_direction"
_LIGHT_GROUP_FACING_DIRECTION_PROP = "a3pose_light_group_facing_direction"
_LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP = "a3pose_light_group_custom_preset_json"
_LIGHT_GROUP_INITIAL_PIVOT_PROP = "a3pose_light_group_initial_pivot_point"
_LIGHT_GROUP_INITIAL_FORWARD_PROP = "a3pose_light_group_initial_forward_direction"
_LIGHT_GROUP_INITIAL_UP_PROP = "a3pose_light_group_initial_up_direction"
_LIGHT_GROUP_DISTANCE_DELTA_PROP = "a3pose_light_group_distance_delta"
_LIGHT_GROUP_HORIZONTAL_ANGLE_DELTA_PROP = "a3pose_light_group_horizontal_angle_delta"
_LIGHT_GROUP_VERTICAL_ANGLE_DELTA_PROP = "a3pose_light_group_vertical_angle_delta"
_LIGHT_GROUP_SCALE_MULTIPLIER_PROP = "a3pose_light_group_scale_multiplier"
_LIGHT_GROUP_PIVOT_OFFSET_LOCAL_PROP = "a3pose_light_group_pivot_offset_local"
_LIGHT_AUTO_AIM_PIVOT_PROP = "a3pose_light_auto_aim_pivot"
# Collection-scoped wire fields, in the historical checkpoint-copy order.
# Light-object properties (role and auto-aim pivot) are intentionally separate.
LIGHT_GROUP_METADATA_PROPERTIES = (
    "a3pose_lighting_anchor",
    _LIGHT_GROUP_PREFIX_PROP,
    _LIGHT_GROUP_PRESET_PROP,
    _LIGHT_GROUP_PIVOT_PROP,
    _LIGHT_GROUP_SCALE_PROP,
    _LIGHT_GROUP_ROTATION_PROP,
    _LIGHT_GROUP_ROTATION_AXIS_PROP,
    _LIGHT_GROUP_FORWARD_DIRECTION_PROP,
    _LIGHT_GROUP_UP_DIRECTION_PROP,
    _LIGHT_GROUP_FACING_DIRECTION_PROP,
    _LIGHT_GROUP_INITIAL_PIVOT_PROP,
    _LIGHT_GROUP_INITIAL_FORWARD_PROP,
    _LIGHT_GROUP_INITIAL_UP_PROP,
    _LIGHT_GROUP_DISTANCE_DELTA_PROP,
    _LIGHT_GROUP_HORIZONTAL_ANGLE_DELTA_PROP,
    _LIGHT_GROUP_VERTICAL_ANGLE_DELTA_PROP,
    _LIGHT_GROUP_SCALE_MULTIPLIER_PROP,
    _LIGHT_GROUP_PIVOT_OFFSET_LOCAL_PROP,
    _LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP,
)
# Cleanup historically removes preset identity before the remaining fields.
_LIGHT_GROUP_METADATA_CLEAR_PROPERTIES = (
    _LIGHT_GROUP_PRESET_PROP, _LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP,
) + tuple(prop for prop in LIGHT_GROUP_METADATA_PROPERTIES
          if prop not in (_LIGHT_GROUP_PRESET_PROP, _LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP))
_STEP_COLLECTION_RE = re.compile(r"^Step_(\d+)$")
_STEP_LIGHT_NAME_RE = re.compile(r"^(?P<base>.+)_Step_(?P<step>\d+)$")


def copy_light_group_metadata(source_collection, destination_collection) -> None:
    """Copy persisted group fields, removing destination fields absent at source."""
    if source_collection is None or destination_collection is None:
        return
    for prop_name in LIGHT_GROUP_METADATA_PROPERTIES:
        if prop_name in source_collection:
            destination_collection[prop_name] = source_collection[prop_name]
        else:
            destination_collection.pop(prop_name, None)


def collection_light_object_name(collection_name: str, base_object_name: str) -> str:
    """Return the deterministic light-object name for a collection."""
    base_name = str(base_object_name or "").strip()
    match = _STEP_LIGHT_NAME_RE.fullmatch(base_name)
    if match:
        base_name = str(match.group("base"))

    normalized_collection = str(collection_name or "").strip()
    if _STEP_COLLECTION_RE.fullmatch(normalized_collection):
        return f"{base_name}_{normalized_collection}"
    return base_name


def _coerce_vector3(value, *, field_name: str) -> tuple[float, float, float]:
    """Normalize a 3D vector-like value into a float tuple."""
    try:
        vec = Vector(value)
    except Exception as exc:
        raise ValueError(f"{field_name} must be a 3D vector-like value.") from exc
    if len(vec) != 3:
        raise ValueError(f"{field_name} must have exactly 3 components.")
    result = tuple(float(v) for v in vec)
    if not all(math.isfinite(v) for v in result):
        raise ValueError(f"{field_name} components must be finite.")
    return result


def _serialize_rotation_axis(rotation_axis) -> str | list[float]:
    """Convert a rotation-axis value into a collection-property-safe form."""
    if isinstance(rotation_axis, str):
        axis_key = rotation_axis.strip().upper()
        if axis_key not in {"X", "Y", "Z"}:
            raise ValueError(
                "rotation_axis string must be one of 'X', 'Y', or 'Z'."
            )
        return axis_key

    axis_tuple = _coerce_vector3(rotation_axis, field_name="rotation_axis")
    axis_vector = Vector(axis_tuple)
    if axis_vector.length < 0.0001:
        raise ValueError("rotation_axis vector must be non-zero.")
    axis_vector.normalize()
    return [float(axis_vector.x), float(axis_vector.y), float(axis_vector.z)]


def _deserialize_rotation_axis(value):
    """Restore a normalized rotation-axis value from collection metadata."""
    if isinstance(value, str):
        axis_key = value.strip().upper()
        if axis_key in {"X", "Y", "Z"}:
            return axis_key
    if isinstance(value, (list, tuple)):
        return _coerce_vector3(value, field_name="rotation_axis")
    return "Z"


def _normalize_custom_preset(custom_preset):
    """Convert a custom preset into a JSON-safe plain-Python structure."""
    if custom_preset is None:
        return None
    try:
        normalized = json.loads(json.dumps(custom_preset))
    except Exception as exc:
        raise ValueError("custom_preset must be JSON-serializable.") from exc
    if not isinstance(normalized, dict):
        raise ValueError("custom_preset must normalize to a dictionary.")
    return normalized


def _build_subject_frame_rotation(forward_direction=None, up_direction=None) -> Matrix:
    """Return a 3x3 matrix that maps subject-centric preset space into world space."""
    if forward_direction is None and up_direction is None:
        return Matrix.Identity(3)

    forward = (
        Vector(_coerce_vector3(forward_direction, field_name="forward_direction"))
        if forward_direction is not None
        else Vector((0.0, -1.0, 0.0))
    )
    up = (
        Vector(_coerce_vector3(up_direction, field_name="up_direction"))
        if up_direction is not None
        else Vector((0.0, 0.0, 1.0))
    )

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

    # Subject-centric preset frame:
    #   +X = subject right
    #   +Y = behind the subject
    #   +Z = up
    world_x = right
    world_y = -forward
    world_z = corrected_up

    return Matrix((world_x, world_y, world_z)).transposed()


def _build_control_basis(forward_direction=None, up_direction=None) -> tuple[Vector, Vector, Vector]:
    """Return orthonormal right/forward/up axes for basis-relative controls."""
    forward = (
        Vector(_coerce_vector3(forward_direction, field_name="forward_direction"))
        if forward_direction is not None
        else Vector((0.0, -1.0, 0.0))
    )
    up = (
        Vector(_coerce_vector3(up_direction, field_name="up_direction"))
        if up_direction is not None
        else Vector((0.0, 0.0, 1.0))
    )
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


def _local_basis_vector_to_world(local_vector, *, forward_direction=None, up_direction=None) -> Vector:
    """Convert a local-basis vector (right, forward, up) into world space."""
    local = Vector(_coerce_vector3(local_vector, field_name="pivot_offset_local"))
    right, forward, up = _build_control_basis(
        forward_direction=forward_direction,
        up_direction=up_direction,
    )
    return right * local.x + forward * local.y + up * local.z


def _compute_effective_group_pivot(metadata: dict[str, object]) -> Vector | None:
    """Return the active group pivot after applying the stored local offset."""
    initial_pivot = metadata.get("initial_pivot_point")
    if initial_pivot is None:
        initial_pivot = metadata.get("pivot_point")
    if initial_pivot is None:
        return None
    initial = Vector(_coerce_vector3(initial_pivot, field_name="initial_pivot_point"))
    pivot_offset_local = metadata.get("pivot_offset_local") or (0.0, 0.0, 0.0)
    world_offset = _local_basis_vector_to_world(
        pivot_offset_local,
        forward_direction=metadata.get("initial_forward_direction")
        or metadata.get("forward_direction"),
        up_direction=metadata.get("initial_up_direction") or metadata.get("up_direction"),
    )
    return initial + world_offset


def _apply_spherical_delta_to_vector(
    arm_vector,
    *,
    basis_right,
    basis_up,
    horizontal_angle_delta=0.0,
    vertical_angle_delta=0.0,
    distance_delta=0.0,
    scale_multiplier=1.0,
) -> Vector:
    """Add reported azimuth/elevation (pole-limited), then radial deltas.

    The basis is frozen at preset creation; positive azimuth is toward its
    right axis and positive elevation is toward its up axis. Historical replay
    opts into fixed-axis rotations through a request-local context.
    """
    arm = Vector(arm_vector)
    for name, value in (
        ("horizontal_angle_delta", horizontal_angle_delta),
        ("vertical_angle_delta", vertical_angle_delta),
        ("distance_delta", distance_delta),
        ("scale_multiplier", scale_multiplier),
    ):
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number, got {value!r}")
    if scale_multiplier <= 0:
        raise ValueError(
            f"scale_multiplier must be a positive finite number, got {scale_multiplier!r}"
        )

    if _LIGHT_ANGLE_CONVENTION.get() == "legacy_axis_rotation":
        # Recorded actions before spherical_v1 used fixed-axis rotations.
        if horizontal_angle_delta:
            arm = Matrix.Rotation(math.radians(horizontal_angle_delta), 4, basis_up) @ arm
        if vertical_angle_delta:
            arm = Matrix.Rotation(math.radians(vertical_angle_delta), 4, basis_right) @ arm
    elif horizontal_angle_delta or vertical_angle_delta:
        # Match the angles reported by _semantic_current_lighting_from_spec.
        # right = up x forward, so a positive azimuth is toward rig right.
        right = Vector(basis_right).normalized()
        up = Vector(basis_up).normalized()
        forward = right.cross(up).normalized()
        x, y, z = arm.dot(right), arm.dot(forward), arm.dot(up)
        azimuth = math.atan2(x, y) + math.radians(horizontal_angle_delta)
        elevation = math.atan2(z, math.hypot(x, y)) + math.radians(vertical_angle_delta)
        # Saturate at the poles rather than reverse vertical movement past them.
        elevation = max(-math.pi / 2, min(math.pi / 2, elevation))
        radius = arm.length
        horizontal = radius * math.cos(elevation)
        arm = (right * (horizontal * math.sin(azimuth))
               + forward * (horizontal * math.cos(azimuth))
               + up * (radius * math.sin(elevation)))

    distance_before = arm.length
    if distance_before < 0.0001:
        if abs(distance_delta) > 0.0 or abs(scale_multiplier - 1.0) > 0.0:
            raise ValueError(
                "Cannot apply radial transform because the light is too close to the pivot."
            )
        return arm

    distance_after = (distance_before + float(distance_delta)) * float(scale_multiplier)
    if not math.isfinite(distance_after) or distance_after <= 0:
        raise ValueError(
            "Resulting pivot distance must be a positive finite number."
        )
    return arm.normalized() * distance_after


class LightOperators:
    """
    Stateless static methods for basic light manipulation.
    All methods operate on LightWrapper objects.
    """

    @staticmethod
    def translate(light_wrapper, offset, apply=False):
        """
        Move light by an offset in world space.

        :param light_wrapper: The LightWrapper object
        :param offset: (x, y, z) translation offset in world space
        :param apply: If True, apply changes to Blender immediately
        """
        offset = Vector(offset)
        for v in offset:
            if not math.isfinite(v):
                raise ValueError(f"translate: offset components must be finite, got {tuple(offset)!r}")
        light_wrapper._location += offset
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_location(light_wrapper, position, apply=False):
        """
        Set the light's absolute world-space position.

        :param light_wrapper: The LightWrapper object
        :param position: (x, y, z) world-space position
        :param apply: If True, apply changes to Blender immediately
        """
        position = Vector(position)
        for v in position:
            if not math.isfinite(v):
                raise ValueError(f"set_location: position components must be finite, got {tuple(position)!r}")
        light_wrapper._location = position
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_distance_from_pivot(light_wrapper, pivot_point_3d, distance, apply=False):
        """
        Set a light's distance from a pivot while preserving its current ray.

        The light is treated as a point on the sphere centred at ``pivot_point_3d``.
        Updating *distance* moves the light along its existing pivot-to-light
        direction without changing azimuth or elevation.
        """
        if not math.isfinite(distance) or distance <= 0:
            raise ValueError(
                f"set_distance_from_pivot: distance must be a positive finite number, got {distance!r}"
            )
        pivot = Vector(pivot_point_3d)
        for v in pivot:
            if not math.isfinite(v):
                raise ValueError(
                    f"set_distance_from_pivot: pivot components must be finite, got {tuple(pivot)!r}"
                )
        arm_vector = light_wrapper._location - pivot
        if arm_vector.length < 0.0001:
            raise ValueError(
                "set_distance_from_pivot: current light position is too close to pivot to preserve direction."
            )
        light_wrapper._location = pivot + arm_vector.normalized() * float(distance)
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def orbit(light_wrapper, pivot_point_3d, degrees, axis='horizontal', apply=False):
        """
        Orbit the light around a pivot point in world space.

        :param light_wrapper: The LightWrapper object
        :param pivot_point_3d: Vector or tuple (x,y,z) to rotate around
        :param degrees: Angle in degrees
        :param axis: 'horizontal' (around world Z) or 'vertical' (around camera-like right axis)
        :param apply: If True, apply changes to Blender immediately
        """
        if not math.isfinite(degrees):
            raise ValueError(f"orbit: degrees must be a finite number, got {degrees!r}")
        pivot = Vector(pivot_point_3d)
        arm_vector = light_wrapper._location - pivot

        if axis == 'horizontal':
            rotation_axis = Vector((0.0, 0.0, 1.0))
            angle = math.radians(degrees)
        elif axis == 'vertical':
            # Rotate in the plane containing the arm and world-Z
            horizontal = Vector((arm_vector.x, arm_vector.y, 0.0))
            if horizontal.length < 0.0001:
                rotation_axis = Vector((1.0, 0.0, 0.0))
            else:
                rotation_axis = Vector((-arm_vector.y, arm_vector.x, 0.0)).normalized()
            angle = math.radians(degrees)
        else:
            raise ValueError(f"Invalid axis '{axis}'. Must be 'horizontal' or 'vertical'.")

        rot_mat = Matrix.Rotation(angle, 4, rotation_axis)
        new_arm_vector = rot_mat @ arm_vector
        light_wrapper._location = pivot + new_arm_vector

        # Also rotate the light orientation so spot lights keep aiming correctly
        current_matrix = light_wrapper._get_matrix_from_state()
        new_matrix = rot_mat @ current_matrix
        light_wrapper._set_rotation_from_matrix(new_matrix)

        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_radius(light_wrapper, radius, apply=False):
        """
        Set the light's shadow soft size (radius).

        :param light_wrapper: The LightWrapper object
        :param radius: Radius value in meters (>= 0)
        :param apply: If True, apply changes to Blender immediately
        """
        if not math.isfinite(radius) or radius < 0:
            raise ValueError(f"set_radius: radius must be a non-negative finite number, got {radius!r}")
        light_wrapper._radius = radius
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_energy(light_wrapper, energy, apply=False):
        """
        Set the light's power/energy in watts.

        :param light_wrapper: The LightWrapper object
        :param energy: Power in watts (>= 0)
        :param apply: If True, apply changes to Blender immediately
        """
        if not math.isfinite(energy) or energy < 0:
            raise ValueError(f"set_energy: energy must be a non-negative finite number, got {energy!r}")
        light_wrapper._energy = energy
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_color_temperature(light_wrapper, temperature, apply=False):
        """
        Set the light's color temperature in Kelvin.
        Enables the use_nodes and blackbody node if necessary.

        Typical values:
            1800K - Candle
            2700K - Warm white (incandescent)
            4000K - Neutral white
            5500K - Daylight
            6500K - Overcast sky
            10000K - Clear blue sky

        :param light_wrapper: The LightWrapper object
        :param temperature: Color temperature in Kelvin (1000–40000)
        :param apply: If True, apply changes to Blender immediately
        """
        if not math.isfinite(temperature) or temperature < 1000 or temperature > 40000:
            raise ValueError(
                f"set_color_temperature: temperature must be a finite number in [1000, 40000], got {temperature!r}"
            )
        light_wrapper._color_temperature = temperature
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_color(light_wrapper, color, apply=False):
        """
        Set the light's RGB color directly (overrides color temperature).

        :param light_wrapper: The LightWrapper object
        :param color: (r, g, b) tuple with values in [0, 1]
        :param apply: If True, apply changes to Blender immediately
        """
        r, g, b = color
        for ch in (r, g, b):
            if not math.isfinite(ch) or ch < 0 or ch > 1:
                raise ValueError(f"set_color: color channels must be finite in [0, 1], got {color!r}")
        light_wrapper._color = (r, g, b)
        light_wrapper._color_temperature = None  # Direct color overrides temperature
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_spot_size(light_wrapper, degrees, apply=False):
        """
        Set the cone angle of a spot light.

        :param light_wrapper: The LightWrapper object
        :param degrees: Cone angle in degrees (1–180)
        :param apply: If True, apply changes to Blender immediately
        """
        if light_wrapper._light_type != 'SPOT':
            raise TypeError("set_spot_size: only applicable to SPOT lights")
        if not math.isfinite(degrees) or degrees < 1 or degrees > 180:
            raise ValueError(f"set_spot_size: degrees must be in [1, 180], got {degrees!r}")
        light_wrapper._spot_size = math.radians(degrees)
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_spot_blend(light_wrapper, blend, apply=False):
        """
        Set the spot light's edge softness.

        :param light_wrapper: The LightWrapper object
        :param blend: Blend value in [0, 1] (0 = hard edge, 1 = fully soft)
        :param apply: If True, apply changes to Blender immediately
        """
        if light_wrapper._light_type != 'SPOT':
            raise TypeError("set_spot_blend: only applicable to SPOT lights")
        if not math.isfinite(blend) or blend < 0 or blend > 1:
            raise ValueError(f"set_spot_blend: blend must be in [0, 1], got {blend!r}")
        light_wrapper._spot_blend = blend
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def set_area_size(light_wrapper, size_x, size_y=None, apply=False):
        """
        Set the dimensions of an area light.

        :param light_wrapper: The LightWrapper object
        :param size_x: Width of the area light
        :param size_y: Height of the area light (defaults to size_x for square)
        :param apply: If True, apply changes to Blender immediately
        """
        if light_wrapper._light_type != 'AREA':
            raise TypeError("set_area_size: only applicable to AREA lights")
        if size_y is None:
            size_y = size_x
        if not math.isfinite(size_x) or size_x <= 0:
            raise ValueError(f"set_area_size: size_x must be a positive finite number, got {size_x!r}")
        if not math.isfinite(size_y) or size_y <= 0:
            raise ValueError(f"set_area_size: size_y must be a positive finite number, got {size_y!r}")
        light_wrapper._area_size_x = size_x
        light_wrapper._area_size_y = size_y
        if apply:
            light_wrapper.apply()
        return light_wrapper

    @staticmethod
    def look_at(light_wrapper, target_pos_3d, apply=False):
        """
        Orient the light to point at a target position.
        Primarily useful for spot lights but works for all types.

        :param light_wrapper: The LightWrapper object
        :param target_pos_3d: (x, y, z) target position in world space
        :param apply: If True, apply changes to Blender immediately
        """
        target = Vector(target_pos_3d)
        direction = (target - light_wrapper._location).normalized()

        # Blender lights emit along local -Z axis
        forward = -direction
        up = Vector((0.0, 0.0, 1.0))

        right = up.cross(forward)
        if right.length < 0.0001:
            up = Vector((0.0, 1.0, 0.0))
            right = up.cross(forward)

        right = right.normalized()
        up_corrected = forward.cross(right).normalized()

        rot_matrix = Matrix.Identity(4)
        rot_matrix[0][0], rot_matrix[1][0], rot_matrix[2][0] = right
        rot_matrix[0][1], rot_matrix[1][1], rot_matrix[2][1] = up_corrected
        rot_matrix[0][2], rot_matrix[1][2], rot_matrix[2][2] = forward

        light_wrapper._set_rotation_from_matrix(rot_matrix)
        if apply:
            light_wrapper.apply()
        return light_wrapper


def _kelvin_to_rgb(temperature):
    """
    Convert a color temperature in Kelvin to an approximate (r, g, b) tuple
    with channel values in [0, 1]. Uses Tanner Helland's algorithm.
    """
    temp = max(1000, min(40000, temperature)) / 100.0

    # Red
    if temp <= 66:
        r = 1.0
    else:
        r = 329.698727446 * ((temp - 60) ** -0.1332047592) / 255.0

    # Green
    if temp <= 66:
        g = (99.4708025861 * math.log(temp) - 161.1195681661) / 255.0
    else:
        g = 288.1221695283 * ((temp - 60) ** -0.0755148492) / 255.0

    # Blue
    if temp >= 66:
        b = 1.0
    elif temp <= 19:
        b = 0.0
    else:
        b = (138.5177312231 * math.log(temp - 10) - 305.0447927307) / 255.0

    return (max(0.0, min(1.0, r)),
            max(0.0, min(1.0, g)),
            max(0.0, min(1.0, b)))


class LightWrapper:
    """
    A stateful wrapper around a Blender Light Object.
    Stores light state: position, orientation, type, radius, energy, and color temperature.
    Only supports POINT, AREA, and SPOT light types.
    """

    def __init__(self, light_obj):
        """
        Initialize the wrapper with an existing Blender light object.

        :param light_obj: A Blender object whose data is a light (POINT, AREA, or SPOT)
        """
        if light_obj is None:
            raise ValueError("light_obj must not be None")
        if light_obj.type != 'LIGHT':
            raise ValueError(f"Object '{light_obj.name}' is not a light (type={light_obj.type})")
        if light_obj.data.type not in SUPPORTED_LIGHT_TYPES:
            raise ValueError(
                f"Unsupported light type '{light_obj.data.type}'. "
                f"Supported types: {sorted(SUPPORTED_LIGHT_TYPES)}"
            )

        self.light_obj = light_obj
        self.light_data = light_obj.data

        # Initialize state storage
        self._sync_from_blender()

    # ---- Internal helpers ----

    def _sync_from_blender(self):
        """Sync internal state from current Blender light configuration."""
        # Extrinsics
        self._location = self.light_obj.location.copy()
        self._rotation_euler = self.light_obj.rotation_euler.copy()
        self._rotation_mode = self.light_obj.rotation_mode

        # Light properties
        self._light_type = self.light_data.type
        self._energy = self.light_data.energy
        self._color = tuple(self.light_data.color)
        self._radius = self.light_data.shadow_soft_size

        # Color temperature (stored locally; None means using direct color)
        self._color_temperature = self.light_obj.get("a3pose_light_temperature")

        # Spot-specific
        if self._light_type == 'SPOT':
            self._spot_size = self.light_data.spot_size
            self._spot_blend = self.light_data.spot_blend
        else:
            self._spot_size = None
            self._spot_blend = None

        # Area-specific
        if self._light_type == 'AREA':
            self._area_size_x = self.light_data.size
            self._area_size_y = self.light_data.size_y
        else:
            self._area_size_x = None
            self._area_size_y = None

    def apply(self):
        """Apply internal state to Blender light object."""
        # Extrinsics
        self.light_obj.location = self._location.copy()
        self.light_obj.rotation_euler = self._rotation_euler.copy()

        # Light properties
        self.light_data.energy = self._energy
        if self._color_temperature is not None:
            self.light_obj["a3pose_light_temperature"] = self._color_temperature
        else:
            self.light_obj.pop("a3pose_light_temperature", None)
        self.light_data.shadow_soft_size = self._radius

        # Color: use temperature conversion or direct color
        if self._color_temperature is not None:
            self.light_data.color = _kelvin_to_rgb(self._color_temperature)
        else:
            self.light_data.color = self._color

        # Spot-specific
        if self._light_type == 'SPOT':
            self.light_data.spot_size = self._spot_size
            self.light_data.spot_blend = self._spot_blend

        # Area-specific
        if self._light_type == 'AREA':
            self.light_data.size = self._area_size_x
            self.light_data.size_y = self._area_size_y

        return self

    def _get_matrix_from_state(self):
        """Construct world matrix from current internal state."""
        mat = self._rotation_euler.to_matrix().to_4x4()
        mat.translation = self._location
        return mat

    def _set_rotation_from_matrix(self, matrix):
        """Extract rotation from matrix and update internal state."""
        self._rotation_euler = matrix.to_euler(self._rotation_mode)

    # ---- Properties ----

    @property
    def name(self):
        """Get the Blender object name."""
        return self.light_obj.name

    @property
    def light_type(self):
        """Get the light type ('POINT', 'AREA', or 'SPOT')."""
        return self._light_type

    @property
    def location(self):
        """Get light location in world space."""
        return self._location.copy()

    @location.setter
    def location(self, value):
        """Set light location in world space."""
        self._location = Vector(value)

    @property
    def rotation_euler(self):
        """Get light rotation in Euler angles."""
        return self._rotation_euler.copy()

    @rotation_euler.setter
    def rotation_euler(self, value):
        """Set light rotation in Euler angles."""
        if isinstance(value, Euler):
            self._rotation_euler = value.copy()
        else:
            self._rotation_euler = Euler(value, self._rotation_mode)

    @property
    def energy(self):
        """Get light power/energy in watts."""
        return self._energy

    @energy.setter
    def energy(self, value):
        """Set light power/energy in watts."""
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"energy must be a non-negative finite number, got {value!r}")
        self._energy = value

    @property
    def radius(self):
        """Get shadow soft size (radius) in meters."""
        return self._radius

    @radius.setter
    def radius(self, value):
        """Set shadow soft size (radius) in meters."""
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"radius must be a non-negative finite number, got {value!r}")
        self._radius = value

    @property
    def color(self):
        """Get light RGB color as a tuple (r, g, b)."""
        return self._color

    @color.setter
    def color(self, value):
        """Set light RGB color as a tuple (r, g, b) in [0, 1]."""
        r, g, b = value
        for ch in (r, g, b):
            if not math.isfinite(ch) or ch < 0 or ch > 1:
                raise ValueError(f"color channels must be finite in [0, 1], got {value!r}")
        self._color = (r, g, b)
        self._color_temperature = None
        self.light_obj.pop("a3pose_light_temperature", None)

    @property
    def color_temperature(self):
        """Get color temperature in Kelvin, or None if using direct color."""
        return self._color_temperature

    @color_temperature.setter
    def color_temperature(self, value):
        """Set color temperature in Kelvin (1000–40000)."""
        if not math.isfinite(value) or value < 1000 or value > 40000:
            raise ValueError(
                f"color_temperature must be a finite number in [1000, 40000], got {value!r}"
            )
        self._color_temperature = value

    @property
    def spot_size(self):
        """Get spot cone angle in radians (SPOT only)."""
        if self._light_type != 'SPOT':
            raise TypeError("spot_size is only available on SPOT lights")
        return self._spot_size

    @spot_size.setter
    def spot_size(self, value):
        """Set spot cone angle in radians (SPOT only)."""
        if self._light_type != 'SPOT':
            raise TypeError("spot_size is only available on SPOT lights")
        if not math.isfinite(value) or value <= 0 or value > math.pi:
            raise ValueError(f"spot_size must be in (0, pi], got {value!r}")
        self._spot_size = value

    @property
    def spot_blend(self):
        """Get spot edge softness in [0, 1] (SPOT only)."""
        if self._light_type != 'SPOT':
            raise TypeError("spot_blend is only available on SPOT lights")
        return self._spot_blend

    @spot_blend.setter
    def spot_blend(self, value):
        """Set spot edge softness in [0, 1] (SPOT only)."""
        if self._light_type != 'SPOT':
            raise TypeError("spot_blend is only available on SPOT lights")
        if not math.isfinite(value) or value < 0 or value > 1:
            raise ValueError(f"spot_blend must be in [0, 1], got {value!r}")
        self._spot_blend = value

    @property
    def area_size(self):
        """Get area light dimensions as (size_x, size_y) (AREA only)."""
        if self._light_type != 'AREA':
            raise TypeError("area_size is only available on AREA lights")
        return (self._area_size_x, self._area_size_y)

    @area_size.setter
    def area_size(self, value):
        """Set area light dimensions as (size_x, size_y) (AREA only)."""
        if self._light_type != 'AREA':
            raise TypeError("area_size is only available on AREA lights")
        sx, sy = value
        if not math.isfinite(sx) or sx <= 0:
            raise ValueError(f"area_size x must be a positive finite number, got {sx!r}")
        if not math.isfinite(sy) or sy <= 0:
            raise ValueError(f"area_size y must be a positive finite number, got {sy!r}")
        self._area_size_x = sx
        self._area_size_y = sy

    # ---- Convenience operation wrappers ----

    def translate(self, offset, apply=False):
        """Move light by an offset in world space."""
        return LightOperators.translate(self, offset, apply)

    def set_location(self, position, apply=False):
        """Set the light's absolute world-space position."""
        return LightOperators.set_location(self, position, apply)

    def orbit(self, pivot_point_3d, degrees, axis='horizontal', apply=False):
        """
        Orbit light around a pivot point.

        :param pivot_point_3d: 3D point to orbit around
        :param degrees: Rotation angle in degrees
        :param axis: 'horizontal' for around world-Z, 'vertical' for elevation change
        """
        return LightOperators.orbit(self, pivot_point_3d, degrees, axis, apply)

    def set_radius(self, radius, apply=False):
        """Set the light's shadow soft size (radius)."""
        return LightOperators.set_radius(self, radius, apply)

    def set_energy(self, energy, apply=False):
        """Set the light's power/energy in watts."""
        return LightOperators.set_energy(self, energy, apply)

    def set_color_temperature(self, temperature, apply=False):
        """Set the light's color temperature in Kelvin."""
        return LightOperators.set_color_temperature(self, temperature, apply)

    def set_color(self, color, apply=False):
        """Set the light's RGB color directly."""
        return LightOperators.set_color(self, color, apply)

    def set_spot_size(self, degrees, apply=False):
        """Set the spot light cone angle in degrees."""
        return LightOperators.set_spot_size(self, degrees, apply)

    def set_spot_blend(self, blend, apply=False):
        """Set the spot light edge softness."""
        return LightOperators.set_spot_blend(self, blend, apply)

    def set_area_size(self, size_x, size_y=None, apply=False):
        """Set the area light dimensions."""
        return LightOperators.set_area_size(self, size_x, size_y, apply)

    def look_at(self, target_pos_3d, apply=False):
        """Orient the light to point at a target position."""
        return LightOperators.look_at(self, target_pos_3d, apply)

    def set_distance_from_pivot(self, pivot_point_3d, distance, apply=False):
        """Move the light along its current pivot ray to a new distance."""
        return LightOperators.set_distance_from_pivot(
            self, pivot_point_3d, distance, apply
        )

    # ---- State management ----

    def sync(self):
        """Sync internal state from Blender object."""
        self._sync_from_blender()
        return self

    def get_state_dict(self):
        """Return light state as a dictionary."""
        state = {
            "name": self.light_obj.name,
            "light_type": self._light_type,
            "location": tuple(self._location),
            "rotation_euler": tuple(self._rotation_euler),
            "rotation_mode": self._rotation_mode,
            "energy": self._energy,
            "color": self._color,
            "color_temperature": self._color_temperature,
            "radius": self._radius,
        }
        if self._light_type == 'SPOT':
            state["spot_size"] = self._spot_size
            state["spot_blend"] = self._spot_blend
        if self._light_type == 'AREA':
            state["area_size_x"] = self._area_size_x
            state["area_size_y"] = self._area_size_y
        return state

    def set_state_dict(self, state_dict):
        """Set light state from a dictionary."""
        self._location = Vector(state_dict["location"])
        self._rotation_mode = state_dict.get("rotation_mode", "XYZ")
        self._rotation_euler = Euler(state_dict["rotation_euler"], self._rotation_mode)
        self._energy = state_dict["energy"]
        self._color = tuple(state_dict["color"])
        self._color_temperature = state_dict.get("color_temperature")
        self._radius = state_dict["radius"]
        if self._light_type == 'SPOT':
            self._spot_size = state_dict.get("spot_size", self._spot_size)
            self._spot_blend = state_dict.get("spot_blend", self._spot_blend)
        if self._light_type == 'AREA':
            self._area_size_x = state_dict.get("area_size_x", self._area_size_x)
            self._area_size_y = state_dict.get("area_size_y", self._area_size_y)
        return self

    # ---- Context manager ----

    def __enter__(self):
        """Enter context manager for batch operations."""
        return self

    def __exit__(self, *args):
        """Exit context manager — apply all changes."""
        self.apply()

    def __repr__(self):
        return f"<LightWrapper '{self.light_obj.name}' type={self._light_type}>"


class LightGroupManager:
    """
    Manages a group of LightWrapper objects.
    Only manages lights created through its own creation methods.
    Does not scan or adopt existing lights from the scene.
    Supports creation, lookup, removal, and batch operations on lights.
    """

    def __init__(self, collection_name=None):
        """
        Initialize the LightManager.

        :param collection_name: Optional Blender collection name to scope light
                                creation to. If None, uses the scene's root
                                collection.
        """
        self._collection_name = collection_name
        self._lights: dict[str, LightWrapper] = {}
        self._active_role_to_object_name: dict[str, str] = {}
        self._active_object_name_to_role: dict[str, str] = {}
        self._active_group_metadata: dict[str, object] = {}

    # ---- Collection helper ----

    def _get_collection(self):
        """Return the target Blender collection."""
        if self._collection_name:
            col = bpy.data.collections.get(self._collection_name)
            if col is None:
                col = bpy.data.collections.new(self._collection_name)
                bpy.context.scene.collection.children.link(col)
            return col
        return bpy.context.scene.collection

    def set_collection_name(self, collection_name=None) -> None:
        """Update the manager's active collection scope."""
        self._collection_name = collection_name

    def _clear_active_group_metadata(self) -> None:
        """Clear the active collection-scoped light-group metadata."""
        self._active_group_metadata = {}

    def _collection_for_metadata(self, collection_name=None):
        """Resolve the collection used for metadata persistence."""
        target_collection = collection_name or self._collection_name
        if not target_collection:
            return None
        return bpy.data.collections.get(target_collection)

    def _persist_group_metadata(
        self,
        *,
        collection_name=None,
        preset="",
        custom_preset=None,
        name_prefix="",
        pivot_point=None,
        scale=1.0,
        rotation=0.0,
        rotation_axis="Z",
        forward_direction=None,
        up_direction=None,
        initial_pivot_point=None,
        initial_forward_direction=None,
        initial_up_direction=None,
        distance_delta=0.0,
        horizontal_angle_delta=0.0,
        vertical_angle_delta=0.0,
        scale_multiplier=1.0,
        pivot_offset_local=None,
    ) -> None:
        """Persist active group metadata onto a Blender collection."""
        pivot_tuple = (
            _coerce_vector3(pivot_point, field_name="pivot_point")
            if pivot_point is not None
            else None
        )
        forward_tuple = (
            _coerce_vector3(forward_direction, field_name="forward_direction")
            if forward_direction is not None
            else None
        )
        up_tuple = (
            _coerce_vector3(up_direction, field_name="up_direction")
            if up_direction is not None
            else None
        )
        initial_pivot_tuple = (
            _coerce_vector3(initial_pivot_point, field_name="initial_pivot_point")
            if initial_pivot_point is not None
            else pivot_tuple
        )
        initial_forward_tuple = (
            _coerce_vector3(
                initial_forward_direction, field_name="initial_forward_direction"
            )
            if initial_forward_direction is not None
            else forward_tuple
        )
        initial_up_tuple = (
            _coerce_vector3(initial_up_direction, field_name="initial_up_direction")
            if initial_up_direction is not None
            else up_tuple
        )
        pivot_offset_tuple = (
            _coerce_vector3(pivot_offset_local, field_name="pivot_offset_local")
            if pivot_offset_local is not None
            else (0.0, 0.0, 0.0)
        )
        rotation_axis_value = _serialize_rotation_axis(rotation_axis)
        normalized_custom_preset = _normalize_custom_preset(custom_preset)

        metadata = {
            "preset": str(preset or ""),
            "custom_preset": normalized_custom_preset,
            "name_prefix": str(name_prefix or ""),
            "pivot_point": pivot_tuple,
            "scale": float(scale),
            "rotation": float(rotation),
            "rotation_axis": (
                tuple(rotation_axis_value)
                if isinstance(rotation_axis_value, list)
                else rotation_axis_value
            ),
            "forward_direction": forward_tuple,
            "up_direction": up_tuple,
            "initial_pivot_point": initial_pivot_tuple,
            "initial_forward_direction": initial_forward_tuple,
            "initial_up_direction": initial_up_tuple,
            "distance_delta": float(distance_delta),
            "horizontal_angle_delta": float(horizontal_angle_delta),
            "vertical_angle_delta": float(vertical_angle_delta),
            "scale_multiplier": float(scale_multiplier),
            "pivot_offset_local": pivot_offset_tuple,
        }
        effective_pivot = _compute_effective_group_pivot(metadata)
        metadata["pivot_point"] = (
            tuple(effective_pivot) if effective_pivot is not None else None
        )
        self._active_group_metadata = metadata

        collection = self._collection_for_metadata(collection_name)
        if collection is None:
            return

        collection[_LIGHT_GROUP_PRESET_PROP] = metadata["preset"]
        if normalized_custom_preset is not None:
            collection[_LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP] = json.dumps(
                normalized_custom_preset,
                separators=(",", ":"),
            )
        else:
            collection.pop(_LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP, None)
        collection[_LIGHT_GROUP_PREFIX_PROP] = metadata["name_prefix"]
        if pivot_tuple is not None:
            collection[_LIGHT_GROUP_PIVOT_PROP] = list(pivot_tuple)
        else:
            collection.pop(_LIGHT_GROUP_PIVOT_PROP, None)
        collection[_LIGHT_GROUP_SCALE_PROP] = metadata["scale"]
        collection[_LIGHT_GROUP_ROTATION_PROP] = metadata["rotation"]
        collection[_LIGHT_GROUP_ROTATION_AXIS_PROP] = (
            list(rotation_axis_value)
            if isinstance(rotation_axis_value, list)
            else rotation_axis_value
        )
        if forward_tuple is not None:
            collection[_LIGHT_GROUP_FORWARD_DIRECTION_PROP] = list(forward_tuple)
        else:
            collection.pop(_LIGHT_GROUP_FORWARD_DIRECTION_PROP, None)
        if up_tuple is not None:
            collection[_LIGHT_GROUP_UP_DIRECTION_PROP] = list(up_tuple)
        else:
            collection.pop(_LIGHT_GROUP_UP_DIRECTION_PROP, None)
        if initial_pivot_tuple is not None:
            collection[_LIGHT_GROUP_INITIAL_PIVOT_PROP] = list(initial_pivot_tuple)
        else:
            collection.pop(_LIGHT_GROUP_INITIAL_PIVOT_PROP, None)
        if initial_forward_tuple is not None:
            collection[_LIGHT_GROUP_INITIAL_FORWARD_PROP] = list(initial_forward_tuple)
        else:
            collection.pop(_LIGHT_GROUP_INITIAL_FORWARD_PROP, None)
        if initial_up_tuple is not None:
            collection[_LIGHT_GROUP_INITIAL_UP_PROP] = list(initial_up_tuple)
        else:
            collection.pop(_LIGHT_GROUP_INITIAL_UP_PROP, None)
        collection[_LIGHT_GROUP_DISTANCE_DELTA_PROP] = metadata["distance_delta"]
        collection[_LIGHT_GROUP_HORIZONTAL_ANGLE_DELTA_PROP] = metadata[
            "horizontal_angle_delta"
        ]
        collection[_LIGHT_GROUP_VERTICAL_ANGLE_DELTA_PROP] = metadata[
            "vertical_angle_delta"
        ]
        collection[_LIGHT_GROUP_SCALE_MULTIPLIER_PROP] = metadata["scale_multiplier"]
        collection[_LIGHT_GROUP_PIVOT_OFFSET_LOCAL_PROP] = list(pivot_offset_tuple)
        collection.pop(_LIGHT_GROUP_FACING_DIRECTION_PROP, None)

    def clear_persisted_group_metadata(self, collection_name=None) -> None:
        """Clear collection-scoped light-group metadata."""
        collection = self._collection_for_metadata(collection_name)
        self._clear_active_group_metadata()
        if collection is None:
            return
        for prop_name in _LIGHT_GROUP_METADATA_CLEAR_PROPERTIES:
            collection.pop(prop_name, None)

    def _sync_group_metadata_from_collection(self, collection_name=None) -> None:
        """Restore active group metadata from a collection's custom props."""
        self._clear_active_group_metadata()
        collection = self._collection_for_metadata(collection_name)
        if collection is None:
            return

        preset = str(collection.get(_LIGHT_GROUP_PRESET_PROP, "") or "").strip()
        custom_preset_raw = collection.get(_LIGHT_GROUP_CUSTOM_PRESET_JSON_PROP, "")
        custom_preset = None
        if custom_preset_raw:
            try:
                custom_preset = _normalize_custom_preset(json.loads(custom_preset_raw))
            except Exception:
                custom_preset = None
        name_prefix = str(collection.get(_LIGHT_GROUP_PREFIX_PROP, "") or "").strip()
        pivot_raw = collection.get(_LIGHT_GROUP_PIVOT_PROP)
        forward_raw = collection.get(_LIGHT_GROUP_FORWARD_DIRECTION_PROP)
        if forward_raw is None:
            forward_raw = collection.get(_LIGHT_GROUP_FACING_DIRECTION_PROP)
        up_raw = collection.get(_LIGHT_GROUP_UP_DIRECTION_PROP)
        pivot_point = (
            _coerce_vector3(pivot_raw, field_name="pivot_point")
            if pivot_raw is not None
            else None
        )
        forward_direction = (
            _coerce_vector3(forward_raw, field_name="forward_direction")
            if forward_raw is not None
            else None
        )
        up_direction = (
            _coerce_vector3(up_raw, field_name="up_direction")
            if up_raw is not None
            else None
        )
        metadata = {
            "preset": preset,
            "custom_preset": custom_preset,
            "name_prefix": name_prefix,
            "pivot_point": pivot_point,
            "scale": float(collection.get(_LIGHT_GROUP_SCALE_PROP, 1.0) or 1.0),
            "rotation": float(collection.get(_LIGHT_GROUP_ROTATION_PROP, 0.0) or 0.0),
            "rotation_axis": _deserialize_rotation_axis(
                collection.get(_LIGHT_GROUP_ROTATION_AXIS_PROP, "Z")
            ),
            "forward_direction": forward_direction,
            "up_direction": up_direction,
            "initial_pivot_point": (
                _coerce_vector3(
                    collection.get(_LIGHT_GROUP_INITIAL_PIVOT_PROP),
                    field_name="initial_pivot_point",
                )
                if collection.get(_LIGHT_GROUP_INITIAL_PIVOT_PROP) is not None
                else pivot_point
            ),
            "initial_forward_direction": (
                _coerce_vector3(
                    collection.get(_LIGHT_GROUP_INITIAL_FORWARD_PROP),
                    field_name="initial_forward_direction",
                )
                if collection.get(_LIGHT_GROUP_INITIAL_FORWARD_PROP) is not None
                else forward_direction
            ),
            "initial_up_direction": (
                _coerce_vector3(
                    collection.get(_LIGHT_GROUP_INITIAL_UP_PROP),
                    field_name="initial_up_direction",
                )
                if collection.get(_LIGHT_GROUP_INITIAL_UP_PROP) is not None
                else up_direction
            ),
            "distance_delta": float(
                collection.get(_LIGHT_GROUP_DISTANCE_DELTA_PROP, 0.0) or 0.0
            ),
            "horizontal_angle_delta": float(
                collection.get(_LIGHT_GROUP_HORIZONTAL_ANGLE_DELTA_PROP, 0.0) or 0.0
            ),
            "vertical_angle_delta": float(
                collection.get(_LIGHT_GROUP_VERTICAL_ANGLE_DELTA_PROP, 0.0) or 0.0
            ),
            "scale_multiplier": float(
                collection.get(_LIGHT_GROUP_SCALE_MULTIPLIER_PROP, 1.0) or 1.0
            ),
            "pivot_offset_local": (
                _coerce_vector3(
                    collection.get(_LIGHT_GROUP_PIVOT_OFFSET_LOCAL_PROP),
                    field_name="pivot_offset_local",
                )
                if collection.get(_LIGHT_GROUP_PIVOT_OFFSET_LOCAL_PROP) is not None
                else (0.0, 0.0, 0.0)
            ),
        }
        effective_pivot = _compute_effective_group_pivot(metadata)
        metadata["pivot_point"] = (
            tuple(effective_pivot) if effective_pivot is not None else None
        )
        self._active_group_metadata = metadata

    @property
    def active_group_metadata(self) -> dict[str, object]:
        """Return a shallow copy of the active light-group metadata."""
        return dict(self._active_group_metadata)

    # ---- Light creation ----

    def create_light(
        self,
        name,
        light_type='POINT',
        location=(0, 0, 0),
        energy=1000,
        radius=0.25,
        color_temperature=None,
        color=None,
        semantic_role=None,
        name_prefix=None,
    ):
        """
        Create a new light and register it in the manager.

        :param name: Name for the new light object
        :param light_type: 'POINT', 'AREA', or 'SPOT'
        :param location: (x, y, z) initial world-space position
        :param energy: Initial power in watts
        :param radius: Initial shadow soft size
        :param color_temperature: Optional initial color temperature in Kelvin
        :param color: Optional (r, g, b) direct color; ignored if color_temperature is set
        :return: LightWrapper for the new light
        """
        if light_type not in SUPPORTED_LIGHT_TYPES:
            raise ValueError(
                f"Unsupported light type '{light_type}'. "
                f"Supported types: {sorted(SUPPORTED_LIGHT_TYPES)}"
            )

        # Create Blender light data and object
        light_data = bpy.data.lights.new(name=name, type=light_type)
        light_data.energy = energy
        light_data.shadow_soft_size = radius

        light_obj = bpy.data.objects.new(name=name, object_data=light_data)
        light_obj.location = Vector(location)

        # Link to collection
        collection = self._get_collection()
        collection.objects.link(light_obj)
        light_obj["static"] = False
        if semantic_role is not None:
            self._set_light_semantic_role(
                light_obj,
                semantic_role=semantic_role,
                name_prefix=name_prefix,
            )

        # Wrap
        wrapper = LightWrapper(light_obj)

        # Apply optional colour settings
        if color_temperature is not None:
            wrapper.set_color_temperature(color_temperature, apply=True)
        elif color is not None:
            wrapper.set_color(color, apply=True)

        self._lights[wrapper.name] = wrapper
        if semantic_role is not None:
            self.update_active_role_mapping(
                semantic_role=semantic_role,
                object_name=wrapper.name,
            )
        return wrapper

    # ---- Retrieval ----

    def get(self, name):
        """
        Get a managed light by name.

        :param name: Light object name
        :return: LightWrapper or None
        """
        return self._lights.get(name)

    @staticmethod
    def _set_light_semantic_role(light_obj, *, semantic_role, name_prefix=None):
        """Persist semantic-role metadata on a Blender light object."""
        light_obj[_LIGHT_ROLE_PROP] = str(semantic_role)
        if name_prefix is not None:
            light_obj[_LIGHT_GROUP_PREFIX_PROP] = str(name_prefix)

    @staticmethod
    def set_light_auto_aim_pivot(light_obj, enabled: bool) -> None:
        """Persist whether a light should re-aim at the active group pivot."""
        light_obj[_LIGHT_AUTO_AIM_PIVOT_PROP] = bool(enabled)

    @staticmethod
    def get_light_auto_aim_pivot(light_obj) -> bool:
        """Return whether the light should re-aim at the active group pivot."""
        return bool(light_obj.get(_LIGHT_AUTO_AIM_PIVOT_PROP, False))

    @staticmethod
    def get_light_semantic_role(light_obj) -> str:
        """Return the stored semantic role for a Blender light object."""
        return str(light_obj.get(_LIGHT_ROLE_PROP, "") or "").strip()

    @staticmethod
    def get_light_group_prefix(light_obj) -> str:
        """Return the stored light-group prefix for a Blender light object."""
        return str(light_obj.get(_LIGHT_GROUP_PREFIX_PROP, "") or "").strip()

    def clear_active_role_mapping(self) -> None:
        """Clear the active semantic light-role mapping."""
        self._active_role_to_object_name.clear()
        self._active_object_name_to_role.clear()

    def replace_active_role_mapping(self, role_to_object_name: dict[str, str]) -> None:
        """Replace the active semantic-role mapping wholesale."""
        self.clear_active_role_mapping()
        for semantic_role, object_name in dict(role_to_object_name or {}).items():
            self.update_active_role_mapping(
                semantic_role=semantic_role,
                object_name=object_name,
            )

    def update_active_role_mapping(self, *, semantic_role: str, object_name: str) -> None:
        """Register or update the object name for one semantic light role."""
        role_key = str(semantic_role or "").strip()
        object_key = str(object_name or "").strip()
        if not role_key:
            raise ValueError("semantic_role must be a non-empty string.")
        if not object_key:
            raise ValueError("object_name must be a non-empty string.")

        previous_object = self._active_role_to_object_name.get(role_key)
        if previous_object:
            self._active_object_name_to_role.pop(previous_object, None)

        previous_role = self._active_object_name_to_role.get(object_key)
        if previous_role and previous_role != role_key:
            self._active_role_to_object_name.pop(previous_role, None)

        self._active_role_to_object_name[role_key] = object_key
        self._active_object_name_to_role[object_key] = role_key

    def get_object_name_for_role(self, semantic_role: str) -> str | None:
        """Return the active Blender object name for a semantic role."""
        return self._active_role_to_object_name.get(str(semantic_role or "").strip())

    def get_role_for_object_name(self, object_name: str) -> str | None:
        """Return the semantic role for an active Blender object name."""
        return self._active_object_name_to_role.get(str(object_name or "").strip())

    def get_effective_group_pivot(self) -> Vector | None:
        """Return the active group pivot derived from the frozen basis metadata."""
        if not self._active_group_metadata:
            return None
        return _compute_effective_group_pivot(self._active_group_metadata)

    def _get_active_group_basis(self) -> tuple[Vector, Vector, Vector]:
        """Return the frozen right/forward/up basis for the active group."""
        metadata = self._active_group_metadata
        return _build_control_basis(
            forward_direction=metadata.get("initial_forward_direction")
            or metadata.get("forward_direction"),
            up_direction=metadata.get("initial_up_direction") or metadata.get("up_direction"),
        )

    def _apply_light_basis_transform(
        self,
        wrapper,
        *,
        pivot_point,
        horizontal_angle_delta=0.0,
        vertical_angle_delta=0.0,
        distance_delta=0.0,
        scale_multiplier=1.0,
        apply=False,
    ):
        """Apply the shared basis-relative transform contract to one light."""
        basis_right, _basis_forward, basis_up = self._get_active_group_basis()
        pivot = Vector(pivot_point)
        arm_vector = wrapper.location - pivot
        new_arm_vector = _apply_spherical_delta_to_vector(
            arm_vector,
            basis_right=basis_right,
            basis_up=basis_up,
            horizontal_angle_delta=horizontal_angle_delta,
            vertical_angle_delta=vertical_angle_delta,
            distance_delta=distance_delta,
            scale_multiplier=scale_multiplier,
        )
        wrapper.set_location(pivot + new_arm_vector, apply=False)
        if self.get_light_auto_aim_pivot(wrapper.light_obj):
            wrapper.look_at(tuple(pivot), apply=False)
        if apply:
            wrapper.apply()
        return wrapper

    def apply_group_transform(
        self,
        *,
        pivot_offset_local=None,
        horizontal_angle_delta=0.0,
        vertical_angle_delta=0.0,
        distance_delta=0.0,
        scale_delta=0.0,
        brightness_delta_ev=0.0,
        color_temperature=None,
        apply=False,
    ) -> dict[str, object]:
        """Apply an in-place incremental transform to the active light group."""
        brightness = group_brightness({str(w.light_obj[DEVICE_ID]): w.energy for w in self._lights.values()
            if w.light_obj.get(ENABLED, True)}, brightness_delta_ev)
        if not self._lights:
            return {"brightness_adjustment": brightness, "no_op": True}
        if color_temperature is not None:
            if isinstance(color_temperature, bool) or not math.isfinite(color_temperature) or not 1000 <= color_temperature <= 40000:
                raise ValueError("color_temperature must be 1000-40000 K.")
        if not self._active_group_metadata:
            raise ValueError("No active lighting group metadata is available.")

        old_pivot = self.get_effective_group_pivot()
        if old_pivot is None:
            raise ValueError("Active light group metadata does not contain a pivot point.")

        current_offset_local = Vector(
            self._active_group_metadata.get("pivot_offset_local") or (0.0, 0.0, 0.0)
        )
        offset_delta_local = Vector(
            _coerce_vector3(
                pivot_offset_local if pivot_offset_local is not None else (0.0, 0.0, 0.0),
                field_name="pivot_offset_local",
            )
        )
        new_offset_local = current_offset_local + offset_delta_local
        scale_multiplier = 1.0 + float(scale_delta)
        if not math.isfinite(scale_multiplier) or scale_multiplier <= 0:
            raise ValueError(
                f"scale_delta would produce an invalid scale multiplier: {scale_delta!r}"
            )

        updated_metadata = dict(self._active_group_metadata)
        updated_metadata["pivot_offset_local"] = tuple(float(v) for v in new_offset_local)
        new_pivot = _compute_effective_group_pivot(updated_metadata)
        if new_pivot is None:
            raise ValueError("Unable to resolve the updated group pivot.")

        pivot_shift = new_pivot - old_pivot
        for wrapper in self._lights.values():
            wrapper.translate(pivot_shift, apply=False)
            self._apply_light_basis_transform(
                wrapper,
                pivot_point=new_pivot,
                horizontal_angle_delta=horizontal_angle_delta,
                vertical_angle_delta=vertical_angle_delta,
                distance_delta=distance_delta,
                scale_multiplier=scale_multiplier,
                apply=False,
            )
            device_id = str(wrapper.light_obj[DEVICE_ID])
            if device_id in brightness['resulting_powers']:
                wrapper.set_energy(brightness['resulting_powers'][device_id], apply=False)
            if color_temperature is not None:
                wrapper.set_color_temperature(color_temperature, apply=False)
            if apply:
                wrapper.apply()

        self._persist_group_metadata(
            preset=updated_metadata.get("preset", ""),
            custom_preset=updated_metadata.get("custom_preset"),
            name_prefix=updated_metadata.get("name_prefix", ""),
            pivot_point=tuple(new_pivot),
            scale=float(updated_metadata.get("scale", 1.0)) * scale_multiplier,
            rotation=float(updated_metadata.get("rotation", 0.0)),
            rotation_axis=updated_metadata.get("rotation_axis", "Z"),
            forward_direction=updated_metadata.get("forward_direction"),
            up_direction=updated_metadata.get("up_direction"),
            initial_pivot_point=updated_metadata.get("initial_pivot_point"),
            initial_forward_direction=updated_metadata.get("initial_forward_direction"),
            initial_up_direction=updated_metadata.get("initial_up_direction"),
            distance_delta=float(updated_metadata.get("distance_delta", 0.0))
            + float(distance_delta),
            horizontal_angle_delta=float(
                updated_metadata.get("horizontal_angle_delta", 0.0)
            )
            + float(horizontal_angle_delta),
            vertical_angle_delta=float(
                updated_metadata.get("vertical_angle_delta", 0.0)
            )
            + float(vertical_angle_delta),
            scale_multiplier=float(updated_metadata.get("scale_multiplier", 1.0))
            * scale_multiplier,
            pivot_offset_local=tuple(float(v) for v in new_offset_local),
        )
        return {**self.active_group_metadata, "brightness_adjustment": brightness}

    @property
    def active_role_mapping(self) -> dict[str, str]:
        """Return a copy of the active semantic-role mapping."""
        return dict(self._active_role_to_object_name)

    def adopt_light_object(self, light_obj, semantic_role=None):
        """Adopt an existing Blender light object into this manager."""
        wrapper = LightWrapper(light_obj)
        self._lights[wrapper.name] = wrapper
        role_key = str(
            semantic_role or self.get_light_semantic_role(light_obj) or ""
        ).strip()
        if role_key:
            self.update_active_role_mapping(
                semantic_role=role_key,
                object_name=wrapper.name,
            )
        return wrapper

    def sync_from_collection(self, collection_name=None):
        """
        Rebuild managed lights and active role mapping from one collection.
        Only lights carrying semantic-role metadata are adopted.
        """
        target_collection = collection_name or self._collection_name
        self.set_collection_name(target_collection)
        self._lights.clear()
        self.clear_active_role_mapping()
        self._sync_group_metadata_from_collection(target_collection)
        if target_collection is None:
            return

        collection = bpy.data.collections.get(target_collection)
        if collection is None:
            return

        for device_id, obj in enumerate_devices(collection).items():
            if obj[DEVICE_KIND] == 'emitter':
                if obj.type != 'LIGHT': raise ValueError('Emitter device is not a light.')
                self.adopt_light_object(obj, semantic_role=device_id)

    # ---- Removal ----

    def remove(self, name, delete_from_scene=True):
        """
        Remove a light from the manager and optionally from the Blender scene.

        :param name: Light object name
        :param delete_from_scene: If True, also delete the Blender object and data
        """
        wrapper = self._lights.pop(name, None)
        if wrapper is None:
            return
        semantic_role = self._active_object_name_to_role.pop(name, None)
        if semantic_role is not None:
            self._active_role_to_object_name.pop(semantic_role, None)
        if delete_from_scene:
            light_data = wrapper.light_obj.data
            if DEVICE_ID in wrapper.light_obj:
                remove_device(self._get_collection(), wrapper.light_obj[DEVICE_ID])
            else:
                bpy.data.objects.remove(wrapper.light_obj, do_unlink=True)
                if light_data.users == 0: bpy.data.lights.remove(light_data)

    def clear(self, delete_from_scene=True):
        """
        Remove all managed lights.

        :param delete_from_scene: If True, also delete Blender objects and data
        """
        for name in list(self._lights.keys()):
            self.remove(name, delete_from_scene=delete_from_scene)

    # ---- Batch operations ----

    def apply_all(self):
        """Apply pending state of every managed light to Blender."""
        for wrapper in self._lights.values():
            wrapper.apply()

    def sync_all(self):
        """Sync all managed lights from Blender state."""
        for wrapper in self._lights.values():
            wrapper.sync()

    def set_all_energy(self, energy, apply=False):
        """Set energy for every managed light."""
        for wrapper in self._lights.values():
            wrapper.set_energy(energy)
        if apply:
            self.apply_all()

    def set_all_color_temperature(self, temperature, apply=False):
        """Set color temperature for every managed light."""
        for wrapper in self._lights.values():
            wrapper.set_color_temperature(temperature)
        if apply:
            self.apply_all()

    def set_all_radius(self, radius, apply=False):
        """Set radius for every managed light."""
        for wrapper in self._lights.values():
            wrapper.set_radius(radius)
        if apply:
            self.apply_all()

    def set_distance_for_role(self, semantic_role: str, distance, apply=False):
        """Set one semantic light's distance from the active pivot point."""
        pivot_point = self._active_group_metadata.get("pivot_point")
        if pivot_point is None:
            raise ValueError(
                "set_distance_for_role requires active group metadata with a pivot_point."
            )
        object_name = self.get_object_name_for_role(semantic_role)
        if not object_name:
            raise ValueError(f"Unknown light role '{semantic_role}'.")
        wrapper = self.get(object_name)
        if wrapper is None:
            raise ValueError(
                f"Managed light '{object_name}' for role '{semantic_role}' was not found."
            )
        wrapper.set_distance_from_pivot(pivot_point, distance, apply=apply)
        return wrapper

    # ---- Presets ----

    def load_preset(
        self,
        pivot_point,
        preset,
        energy=100,
        color_temperature=5500,
        name_prefix="preset",
        scale=1.0,
        rotation=0.0,
        rotation_axis='Z',
        forward_direction=None,
        up_direction=None,
        apply=True,
    ):
        """
        Instantiate a portrait-lighting preset around a pivot point.

        The preset defines a set of lights whose offsets are relative to
        *pivot_point*. Each light's energy is
        ``energy * light_def['energy_scale']`` and its colour temperature is
        ``color_temperature + light_def['temp_offset']``.

        If a light definition has ``orientation`` set to *None* the light is
        automatically aimed at *pivot_point* via ``look_at``.

        Offsets in the preset are defined in a subject-centric frame
        (+X = right, +Y = behind, +Z = up). When *forward_direction* and/or
        *up_direction* are provided the offsets are rotated so the preset
        frame aligns to that world-space orientation. The subject's **-Y**
        axis maps to *forward_direction* and the subject's **+Z** axis maps
        to *up_direction*. After that alignment, an additional rotation is
        applied around *pivot_point* using ``rotation_axis``. ``scale``
        uniformly scales the preset offsets and area/radius dimensions.

        :param pivot_point: (x, y, z) world-space anchor for the lighting rig
        :param preset: Either a preset name string (looked up from the
                       registry, e.g. ``'rembrandt'``) or a raw preset dict.
        :param energy: Base power in watts applied to every light (scaled
                       per-light by ``energy_scale``).
        :param color_temperature: Base colour temperature in Kelvin
                                  (shifted per-light by ``temp_offset``).
        :param name_prefix: Prefix used when naming the created Blender
                            objects (e.g. ``"preset"`` → ``"preset_key"``).
        :param scale: Uniform scalar applied to preset offsets and light size
                      dimensions. Must be finite and > 0.
        :param rotation: Rotation in degrees around the pivot point after
                         facing alignment.
        :param rotation_axis: Rotation axis for ``rotation``. Supports
                              ``'X'``, ``'Y'``, ``'Z'`` or a 3D vector.
                              Defaults to world Z to preserve prior behavior.
        :param forward_direction: Optional (x, y, z) vector indicating which
                                  way the subject faces in world space.
                                  Defaults to the preset frame's native
                                  forward ``(0, -1, 0)`` when omitted.
        :param up_direction: Optional (x, y, z) vector indicating the
                             subject's up axis in world space. Defaults to
                             world up ``(0, 0, 1)`` when omitted.
        :param apply: If True, apply all changes to Blender immediately.
        :return: List of dicts with keys: role, object_name, wrapper.
        """
        pivot_point = Vector(pivot_point)
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError(
                f"load_preset: scale must be a positive finite number, got {scale!r}"
            )
        if not math.isfinite(rotation):
            raise ValueError(
                f"load_preset: rotation must be a finite number, got {rotation!r}"
            )

        axis_value = rotation_axis
        if isinstance(axis_value, str):
            axis_key = axis_value.strip().upper()
            if axis_key not in {"X", "Y", "Z"}:
                raise ValueError(
                    "load_preset: rotation_axis string must be one of "
                    f"'X', 'Y', or 'Z', got {rotation_axis!r}"
                )
            normalized_rotation_axis = axis_key
        else:
            axis_vector = Vector(axis_value)
            if axis_vector.length < 0.0001:
                raise ValueError(
                    "load_preset: rotation_axis vector must be non-zero."
                )
            normalized_rotation_axis = axis_vector.normalized()

        # Build rotation matrix from subject-centric frame to world frame.
        subject_rot_mat = _build_subject_frame_rotation(
            forward_direction=forward_direction,
            up_direction=up_direction,
        )

        user_rot_mat = Matrix.Rotation(
            math.radians(rotation),
            3,
            normalized_rotation_axis,
        )
        rot_mat = user_rot_mat @ subject_rot_mat

        custom_preset = None
        preset_name = preset if isinstance(preset, str) else "custom"

        # Resolve preset
        if isinstance(preset, str):
            preset = get_preset(preset)
        else:
            custom_preset = _normalize_custom_preset(preset)

        energy = preset_base_power(energy, [float(d.get('energy_scale', 1.0)) for d in preset['lights']])
        owner = self._get_collection()
        ids = [str(d['name_suffix']) for d in preset['lights']]
        if len(ids) != len(set(ids)): raise ValueError('Duplicate preset device IDs.')
        for device_id in ids: find_device(owner, device_id, 'emitter')
        self.clear(delete_from_scene=True)
        created = []
        role_mapping: dict[str, str] = {}
        for light_def in preset["lights"]:
            semantic_role = str(light_def["name_suffix"])
            light_name = f"{name_prefix}_{semantic_role}"
            light_type = light_def["light_type"]
            offset_scaled = Vector(light_def["offset"]) * scale
            offset_rotated = rot_mat @ offset_scaled
            location = pivot_point + offset_rotated
            light_energy = energy * light_def.get("energy_scale", 1.0)
            temp = color_temperature + light_def.get("temp_offset", 0)
            temp = max(1000, min(40000, temp))  # clamp to valid range
            radius = light_def.get("radius", 0.25) * scale

            wrapper = self.create_light(
                name=light_name,
                light_type=light_type,
                location=tuple(location),
                energy=light_energy,
                radius=radius,
                color_temperature=temp,
                semantic_role=semantic_role,
                name_prefix=name_prefix,
            )

            register_device(owner, wrapper.light_obj, semantic_role, "emitter")

            # Spot-specific settings
            if light_type == 'SPOT':
                if "spot_size" in light_def:
                    wrapper.set_spot_size(light_def["spot_size"])
                if "spot_blend" in light_def:
                    wrapper.set_spot_blend(light_def["spot_blend"])

            # Area-specific settings
            if light_type == 'AREA' and "area_size" in light_def:
                sx, sy = light_def["area_size"]
                wrapper.set_area_size(sx * scale, sy * scale)

            # Orient the light
            orientation = light_def.get("orientation")
            if orientation is not None:
                base_rot = Euler(
                    (
                        math.radians(orientation[0]),
                        math.radians(orientation[1]),
                        math.radians(orientation[2]),
                    ),
                    'XYZ',
                ).to_matrix()
                wrapper._set_rotation_from_matrix((rot_mat @ base_rot).to_4x4())
                self.set_light_auto_aim_pivot(wrapper.light_obj, False)
            else:
                wrapper.look_at(tuple(pivot_point))
                self.set_light_auto_aim_pivot(wrapper.light_obj, True)

            if apply:
                wrapper.apply()

            role_mapping[semantic_role] = wrapper.name
            created.append(
                {
                    "role": semantic_role,
                    "object_name": wrapper.name,
                    "wrapper": wrapper,
                }
            )

        self.replace_active_role_mapping(role_mapping)
        self._persist_group_metadata(
            preset=preset_name,
            custom_preset=custom_preset,
            name_prefix=name_prefix,
            pivot_point=tuple(pivot_point),
            scale=scale,
            rotation=rotation,
            rotation_axis=normalized_rotation_axis,
            forward_direction=(
                tuple(forward_direction) if forward_direction is not None else None
            ),
            up_direction=(
                tuple(up_direction) if up_direction is not None else None
            ),
            initial_pivot_point=tuple(pivot_point),
            initial_forward_direction=(
                tuple(forward_direction) if forward_direction is not None else None
            ),
            initial_up_direction=(
                tuple(up_direction) if up_direction is not None else None
            ),
            distance_delta=0.0,
            horizontal_angle_delta=0.0,
            vertical_angle_delta=0.0,
            scale_multiplier=1.0,
            pivot_offset_local=(0.0, 0.0, 0.0),
        )
        return created

    # ---- Iteration / info ----

    @property
    def lights(self):
        """Return a dict copy of managed lights {name: LightWrapper}."""
        return dict(self._lights)

    def __len__(self):
        return len(self._lights)

    def __iter__(self):
        return iter(self._lights.values())

    def __contains__(self, name):
        return name in self._lights

    def __repr__(self):
        names = list(self._lights.keys())
        return (
            f"<LightGroupManager collection={self._collection_name!r} "
            f"lights={names} roles={self._active_role_to_object_name} "
            f"metadata={self._active_group_metadata}>"
        )


def serialize_light_group_spec(manager, collection_name):
    """Serialize managed lighting without binding a camera or modifying the scene."""
    metadata = manager.active_group_metadata
    lights = {}
    for role, object_name in manager.active_role_mapping.items():
        wrapper = manager.get(object_name)
        if wrapper is None:
            continue
        lights[role] = {**wrapper.get_state_dict(), "enabled": bool(wrapper.light_obj.get(ENABLED, True)), "device_id": role}
    devices = {key: {**state, 'kind': 'emitter'} for key,state in lights.items()}
    devices.update({key: {**state, 'kind': 'reflector'} for key,state in read_light_reflectors(collection_name).items()})
    devices.update({key: {**state, 'kind': 'black_flag'} for key,state in read_light_occluders(collection_name).items()})
    return {
        "lighting_contract": CONTRACT,
        "semantic_pivot_point": manager._get_collection().get("a3pose_lighting_anchor", "head"),
        "devices": devices,
        "collection_name": collection_name,
        "preset": str(metadata.get("preset", "") or ""),
        "name_prefix": str(metadata.get("name_prefix", "") or ""),
        "pivot_point": metadata.get("pivot_point"),
        "scale": metadata.get("scale"),
        "rotation": metadata.get("rotation"),
        "rotation_axis": metadata.get("rotation_axis"),
        "forward_direction": metadata.get("forward_direction"),
        "up_direction": metadata.get("up_direction"),
        "initial_pivot_point": metadata.get("initial_pivot_point"),
        "initial_forward_direction": metadata.get("initial_forward_direction"),
        "initial_up_direction": metadata.get("initial_up_direction"),
        "transform_state": {
            "distance_delta": metadata.get("distance_delta", 0.0),
            "horizontal_angle_delta": metadata.get("horizontal_angle_delta", 0.0),
            "vertical_angle_delta": metadata.get("vertical_angle_delta", 0.0),
            "scale_multiplier": metadata.get("scale_multiplier", 1.0),
            "pivot_offset_local": metadata.get("pivot_offset_local", (0.0, 0.0, 0.0)),
        },
        "light_roles": manager.active_role_mapping,
        "lights": lights,
        "occluders": read_light_occluders(collection_name),
        "reflectors": read_light_reflectors(collection_name),
    }


def read_light_group_spec(collection_name):
    """Read a collection using an independent, scene-neutral light manager."""
    if bpy.data.collections.get(collection_name) is None:
        raise ValueError(f"Lighting collection not found: {collection_name!r}")
    manager = LightGroupManager(collection_name=collection_name)
    manager.sync_from_collection(collection_name)
    return serialize_light_group_spec(manager, collection_name)
