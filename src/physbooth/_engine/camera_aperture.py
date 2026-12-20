"""Shared profile/lens aperture contract, usable without Blender.

Explicit actions reject invalid apertures. Scene setup/capture adapts inherited
optics to the configured lens, so zoom-linked phone optics also govern DOF and photons.
"""
import math

from physbooth.optics import PHONE_LENS, RX_LENS, aperture_at, linked_aperture, minimum_focus_m

from physbooth._engine.camera_sensor import PROFILES, capture_settings, scene_capture_settings


def aperture_limits(settings=None, *, focal_mm=None):
    config = capture_settings(settings)
    if not config["enabled"]:
        return None
    if focal_mm is not None:
        return aperture_at(config["lens"], focal_mm)
    return tuple(config["lens"]["aperture_range"])


def validate_aperture(value, settings=None, *, focal_mm=None):
    """Validate explicit input, allowing only RNA floating-point roundoff."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("f_stop must be a positive finite number")
    limits = aperture_limits(settings, focal_mm=focal_mm)
    if limits is None:
        return float(value)
    low, high = limits
    if value < low - 1e-6 or value > high + 1e-6:
        if low == high:
            raise ValueError(f"This camera has a fixed aperture of f/{low:g}")
        raise ValueError(f"f_stop must be within f/{low:g}–f/{high:g} for this camera/lens")
    return min(high, max(low, float(value)))


def initial_aperture(value, settings=None, *, focal_mm=None):
    """Adapt an inherited scene/default aperture when binding a camera profile."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("f_stop must be a positive finite number")
    config = capture_settings(settings)
    if not config["enabled"]:
        return float(value)
    lens = config["lens"]
    if lens["profile"] == PHONE_LENS:
        if focal_mm is None:
            focal_mm = lens["focal_length_mm"][1]
        return linked_aperture(lens, focal_mm)
    low, high = aperture_at(lens, focal_mm if focal_mm is not None else lens["focal_length_mm"][0])
    return min(high, max(low, float(value)))



def apply_camera_optics(data, settings=None):
    """Bind physical sensor size and declared lens limits without moving the camera.

    Blender uses sensor height for VERTICAL fit, width for HORIZONTAL/AUTO.
    Focal length remains physical millimetres; output aspect/crop is kept.
    Comparing RNA values makes this idempotent across requests and save/reopen.
    """
    config = capture_settings(settings)
    if not config["enabled"]:
        return data.dof.aperture_fstop
    profile = PROFILES[config["profile"]]
    dof = data.dof
    width, height = profile.sensor_width_mm, profile.sensor_height_mm
    lo, hi = config["lens"]["focal_length_mm"]
    data.lens = min(hi, max(lo, data.lens))
    value = initial_aperture(dof.aperture_fstop, config, focal_mm=data.lens)
    dof.aperture_blades = config["lens"]["aperture_blades"]
    # Also constrain inherited focus when starting without a subject.
    minimum = minimum_focus_m(config["lens"], data.lens)
    if dof.focus_distance < minimum and not math.isclose(dof.focus_distance, minimum, rel_tol=1e-6):
        dof.focus_distance = minimum
        data["pb_focus_limited"] = True
    if not math.isclose(data.sensor_width, width, rel_tol=1e-6):
        data.sensor_width = width
    if not math.isclose(data.sensor_height, height, rel_tol=1e-6):
        data.sensor_height = height
    if abs(dof.aperture_fstop - value) > 1e-7:
        dof.aperture_fstop = value
    return value


def apply_scene_aperture(scene):
    """Enforce aperture before capture, preserving temporary diagnostic optics."""
    if scene.camera is None:
        return None
    dof = scene.camera.data.dof
    value = initial_aperture(dof.aperture_fstop, scene_capture_settings(scene), focal_mm=scene.camera.data.lens)
    if abs(dof.aperture_fstop - value) > 1e-7:
        dof.aperture_fstop = value
    return value


def aperture_guidance(settings=None):
    config = capture_settings(settings)
    limits = aperture_limits(config)
    if limits is None:
        return ""
    low, high = limits
    profile = PROFILES[config["profile"]]
    sensor = f"Sensor {profile.sensor_width_mm:g} × {profile.sensor_height_mm:g} mm. Focal lengths are actual lens millimetres, not full-frame equivalents."
    if config["lens"]["profile"] == RX_LENS:
        return f"RX100 VII: f/{low:g}–f/{high:g}. Zooming in may raise the minimum f-number to f/4.5. {sensor}"
    if config["lens"]["profile"] == PHONE_LENS:
        return f"Camera/lens: phone zoom. Aperture follows focal length automatically (2.125 mm at f/2.4 to 4.25 mm at f/1.8). {sensor}"
    if low == high:
        return f"Camera/lens: {config['profile']}, fixed aperture f/{low:g}. Aperture cannot be adjusted; use ISO, exposure compensation and metering. {sensor}"
    return f"Camera/lens: {config['profile']}, adjustable aperture f/{low:g}–f/{high:g} (inclusive). {sensor}"


def camera_guidance(settings=None):
    from physbooth._engine.camera_controls import capabilities
    config=capture_settings(settings)
    if not config['enabled']:return ''
    cap=capabilities(config);lo,hi=cap['focal_length_mm']
    focal=f'fixed {lo:g} mm' if lo==hi else f'{lo:g}–{hi:g} mm'
    handheld = (' When shooting handheld, camera unsteadiness may soften fine detail.' if config['handheld_blur'] else ' The camera is supported and steady.')
    if cap.get("aperture_coupled_to_zoom"):
        return aperture_guidance(config)+handheld+f" Focal length: {focal}. A calculates shutter. M holds shutter. ISO remains manual."
    return aperture_guidance(config)+handheld+f" Focal length: {focal}. Modes: {', '.join(cap['modes'])}. Manual shutter choices: {', '.join(cap['shutter_speeds'])}. Mode and AE-L are independent. A calculates shutter; S calculates aperture; M holds both. ISO remains manual."
