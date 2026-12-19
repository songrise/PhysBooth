"""Static action metadata shared by the SDK and Blender worker.

Declaration order is part of the planner interface. Field names ending in "?"
are optional. Task, equipment and live scene constraints stay in permissions.
"""

from dataclasses import KW_ONLY, dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class ActionSpec:
    name: str
    fields: str = ""
    requires: str = ""
    _: KW_ONLY
    needs_actor: bool = False
    modes: tuple[str, ...] = ()
    transaction: Literal["full", "camera", "camera_settings"] = "full"
    batchable: bool = False
    check_light_placement: bool = False


# Opt into camera-only undo explicitly. Batching controls implicit metering
# independently of rollback. An empty requires string allows field-level checks.
ACTION_REGISTRY = (
    # Composition
    ActionSpec("pan", "direction degree", "camera.orientation", transaction="camera", batchable=True),
    ActionSpec("tilt", "direction degree", "camera.orientation", transaction="camera", batchable=True),
    ActionSpec("roll", "direction degree", "camera.orientation", transaction="camera", batchable=True),
    ActionSpec("truck", "distance", "camera.position", transaction="camera", batchable=True),
    ActionSpec("dolly", "distance", "camera.position", transaction="camera", batchable=True),
    ActionSpec("pedestal", "distance", "camera.position", transaction="camera", batchable=True),
    ActionSpec("zoom", "focal_length", "camera.focal_length", transaction="camera", batchable=True),
    ActionSpec(
        "dolly_zoom",
        "focal_length subject?",
        "camera.position camera.focal_length",
        needs_actor=True,
        transaction="camera",
        batchable=True,
    ),
    ActionSpec(
        "orbit",
        "direction degree subject?",
        "camera.position camera.orientation",
        needs_actor=True,
        transaction="camera",
        batchable=True,
    ),
    ActionSpec(
        "place_spherical",
        "pivot_point? radius? azimuth? elevation?",
        "camera.position camera.orientation",
        needs_actor=True,
        transaction="camera",
        batchable=True,
    ),
    ActionSpec(
        "look_at_body_part",
        "subject screen_pos_2d?",
        "camera.orientation",
        needs_actor=True,
        transaction="camera",
        batchable=True,
    ),
    ActionSpec(
        "rule_of_thirds",
        "subject grid_index",
        "camera.orientation",
        needs_actor=True,
        transaction="camera",
    ),
    ActionSpec("set_subject_gaze_to_camera", "", "actor.gaze", needs_actor=True),
    # Camera settings, focus and metering
    ActionSpec("set_camera_mode", "mode", "exposure.mode", transaction="camera_settings"),
    ActionSpec("set_iso", "iso", "exposure.iso", transaction="camera_settings"),
    ActionSpec("set_white_balance", "mode? kelvin?", "isp.white_balance", transaction="camera_settings"),
    ActionSpec("set_nd_filter", "stops", "exposure.nd", transaction="camera_settings"),
    ActionSpec(
        "set_diffusion_filter",
        "kind strength?",
        "exposure.diffusion",
        transaction="camera_settings",
    ),
    ActionSpec(
        "set_aperture",
        "f_stop",
        "exposure.aperture",
        modes=("A", "M"),
        transaction="camera_settings",
    ),
    ActionSpec(
        "set_shutter_speed",
        "speed",
        "exposure.shutter",
        modes=("M", "S"),
        transaction="camera_settings",
    ),
    ActionSpec("set_ae_lock", "locked", "exposure.metering", transaction="camera_settings"),
    ActionSpec("set_auto_focus", "enabled", "camera.focus", transaction="camera"),
    ActionSpec("set_focus_distance", "distance_m", "camera.focus", transaction="camera"),
    ActionSpec("focus_uv", "uv_point", "camera.focus", transaction="camera"),
    ActionSpec(
        "adjust_exposure_compensation",
        "ev_compensation",
        "exposure.compensation",
        modes=("A", "S"),
        transaction="camera_settings",
    ),
    ActionSpec(
        "set_camera_flash",
        "enabled? output_level? sync? ttl_enabled?",
        transaction="camera_settings",
    ),
    ActionSpec(
        "set_exposure_motion",
        "enabled? zoom_delta_mm? pan_delta_deg? tilt_delta_deg? roll_delta_deg?",
        transaction="camera_settings",
    ),
    ActionSpec("camera_meter_spot", "uv_point", "exposure.metering", transaction="camera"),
    ActionSpec("camera_meter_matrix", "", "exposure.metering", transaction="camera"),
    ActionSpec("camera_meter_human", "subject adjust_exposure?", needs_actor=True, transaction="camera"),
    ActionSpec(
        "camera_meter_uv",
        "uv_point adjust_exposure? lock_exposure? include_luminance?",
        transaction="camera",
    ),
    # Portable lighting
    ActionSpec(
        "apply_lighting_preset",
        "preset body_part? energy? color_temperature? rotation? scale?",
        "lighting.deployment lighting.placement lighting.power lighting.temperature "
        "lighting.modifiers",
        needs_actor=True,
        check_light_placement=True,
    ),
    ActionSpec(
        "control_light_group",
        "distance_delta? horizontal_angle_delta? vertical_angle_delta? scale_delta? "
        "brightness_delta_ev? color_temperature?",
        check_light_placement=True,
    ),
    ActionSpec(
        "set_light",
        "device_id light_type? energy? color_temperature? size? distance? azimuth? "
        "elevation? enabled?",
        needs_actor=True,
        check_light_placement=True,
    ),
    ActionSpec(
        "set_reflector",
        "device_id width? height? tint? roughness? distance? azimuth? elevation? yaw? "
        "pitch? roll? pivot_point? enabled?",
        "lighting.modifiers",
        needs_actor=True,
        check_light_placement=True,
    ),
    ActionSpec(
        "set_black_flag",
        "device_id position? width? height? rotation_euler? enabled?",
        "lighting.modifiers",
        check_light_placement=True,
    ),
    ActionSpec("remove_lighting_device", "device_id", "lighting.deployment"),
    # Staging
    ActionSpec("set_pose", "pose", needs_actor=True),
    ActionSpec("set_props", "props", "actor.placement actor.pose actor.hands"),
    ActionSpec("apply_pose_preset", "preset props?", "actor.placement actor.pose actor.hands", needs_actor=True),
)


# A duplicate would overwrite the wire schema but merge the transaction sets.
if len({spec.name for spec in ACTION_REGISTRY}) != len(ACTION_REGISTRY):
    raise ValueError("Duplicate action name in PhysBooth action registry")
