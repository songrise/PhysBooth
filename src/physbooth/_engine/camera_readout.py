"""Capture-time camera readout; pure Python, with no rendering or scene writes."""
from copy import deepcopy
from .._legacy import read_property
from .camera_controls import AUTO_FOCUS_KEY
from physbooth.optics import PHONE_LENS, RX_LENS, phone_equivalent_mm, rx_equivalent_mm
import math


def _number(value, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or (positive and value <= 0):
        return None
    return value


def readout_from_metadata(metadata):
    """Adapt current sidecars and older physical captures without inventing data."""
    if not isinstance(metadata, dict):
        raise ValueError('Capture metadata must be an object')
    if isinstance(metadata.get('camera_state'), dict):
        saved=deepcopy(metadata['camera_state'])
        if 'flash_metering' in metadata:saved['flash_metering']=deepcopy(metadata['flash_metering'])
        return saved
    state = metadata.get('capture_state') or {}
    if not isinstance(state, dict):
        raise ValueError('capture_state must be an object')
    physical = metadata.get('exposure_model') == 'physical' and metadata.get('enabled') is not False
    mode = state.get('mode') if physical else None
    locked = state.get('ae_lock_enabled') if physical else None
    if type(locked) is not bool:locked = None
    motion = metadata.get('motion_blur')
    motion = motion.get('enabled') if isinstance(motion, dict) else motion
    from physbooth._engine.camera_meter_target import reference_for_state
    reference = reference_for_state(state) if physical else None
    method = reference['method'] if reference else None
    if method is None and physical and not locked:
        method = {'center':'spot', 'matrix':'matrix'}.get(metadata.get('auto_exposure_metering'))
    return dict(
        metering_method=method, meter_reference=reference,
        schema_version=2, camera_mode=mode,
        exposure_mode={'A':'aperture_priority','S':'shutter_priority','M':'manual'}.get(mode),
        iso=_number(state.get('iso', metadata.get('iso'))) if physical else None,
        shutter_seconds=_number(state.get('shutter_seconds', metadata.get('shutter_seconds')), positive=True) if physical else None,
        f_stop=_number(state.get('f_stop', metadata.get('f_stop')), positive=True) if physical else None,
        exposure_compensation_ev=_number(state.get('exposure_compensation_ev')) if physical else None,
        exposure_error_ev=_number(state.get('exposure_error_ev')) if physical else None,
        meter_deviation_ev=-state['exposure_error_ev'] if physical and state.get('exposure_error_ev') is not None else None,
        ael_enabled=locked,
        ael_active=locked and mode != "M" if locked is not None else None,
        automatic_parameter={"A":"shutter","S":"aperture","M":None}.get(mode),
        auto_metering_mode=metadata.get('auto_exposure_metering') if physical else None,
        focal_length_mm=None, focal_length_exposure_mm=None, aperture_diameter_mm=None,
        focus_mode=None, focus_distance=None, dof_enabled=None,
        motion_blur_enabled=motion if type(motion) is bool else None,
        profile=metadata.get('profile'),
        lens_profile=metadata.get("optics", {}).get("lens_profile"),
        nd_stops=state.get("nd_stops", 0),
        diffusion_filter=deepcopy(state.get("diffusion_filter")),
        camera_flash=deepcopy(metadata.get('camera_flash')) if physical else None,
        flash_metering=deepcopy(metadata.get('flash_metering')) if physical else None,
        exposure_motion=deepcopy(metadata.get('exposure_motion')) if physical else None,
    )



def _focal_length_exposure(data, metadata):
    """Opening/closing focal lengths from the capture's exact shutter interval.

    Evaluate direct lens keyframes without advancing the scene or touching
    animation state. Unsupported NLA/driver blends retain the nominal readout.
    """
    executed = metadata.get('exposure_motion') or {}
    if executed.get('state',{}).get('enabled'):
        values = executed.get('focal_length_exposure_mm')
        if isinstance(values,list) and len(values)==2 and all(_number(v,positive=True) is not None for v in values):
            return deepcopy(values) if not math.isclose(*values,rel_tol=1e-6,abs_tol=1e-5) else None
    motion = metadata.get('motion_blur')
    if not isinstance(motion, dict) or motion.get('enabled') is not True:
        return None
    interval = motion.get('interval_frames')
    if (not isinstance(interval, (list, tuple)) or len(interval) != 2
            or any(_number(frame) is None for frame in interval) or interval[1] <= interval[0]):
        return None
    animation = getattr(data, 'animation_data', None)
    action = getattr(animation, 'action', None)
    if action is None:
        return None
    if (any(not getattr(track, 'mute', False) for track in getattr(animation, 'nla_tracks', ()))
            or any(getattr(curve, 'data_path', '') == 'lens' for curve in getattr(animation, 'drivers', ()))
            or getattr(animation, 'action_blend_type', 'REPLACE') != 'REPLACE'
            or not math.isclose(getattr(animation, 'action_influence', 1.), 1.)):
        return None
    curves = getattr(action, 'fcurves', ())
    # Slotted actions expose channel bags; use only this camera's action slot.
    slot = getattr(animation, 'action_slot', None)
    if slot is not None and getattr(action, 'is_action_layered', False):
        curves = []
        for layer in action.layers:
            for strip in layer.strips:
                if getattr(strip, 'type', '') == 'KEYFRAME':
                    bag = strip.channelbag(slot)
                    if bag is not None:
                        curves.extend(bag.fcurves)
    curve = next((curve for curve in curves if curve.data_path == 'lens'
                  and not getattr(curve, 'mute', False) and getattr(curve, 'is_valid', True)), None)
    if curve is None:
        return None
    values = [_number(curve.evaluate(frame), positive=True) for frame in interval]
    if any(value is None for value in values) or math.isclose(*values, rel_tol=1e-6, abs_tol=1e-5):
        return None
    return values


def capture_camera_readout(scene, metadata):
    """Freeze camera optics alongside the exposure that produced this image.

    Camera mode and AE-L are independent; the capture state is authoritative.
    No camera configuration or process-local API state is changed.
    """
    result = readout_from_metadata(metadata)
    data = getattr(getattr(scene, 'camera', None), 'data', None)
    wb = metadata.get("isp", {}).get("white_balance")
    if wb is not None:
        result["white_balance"] = deepcopy(wb)
    if data is None:
        return result
    dof = getattr(data, 'dof', None)
    result['focal_length_mm'] = _number(getattr(data, 'lens', None), positive=True)
    if result.get('lens_profile') == PHONE_LENS and result['focal_length_mm']:
        result['equivalent_focal_length_mm'] = round(phone_equivalent_mm(result['focal_length_mm']), 5)
    if result.get('lens_profile') == RX_LENS and result['focal_length_mm']:
        result['equivalent_focal_length_mm'] = round(rx_equivalent_mm(result['focal_length_mm']), 5)
    result['focal_length_exposure_mm'] = _focal_length_exposure(data, metadata)
    result['sensor_width_mm'] = _number(getattr(data, 'sensor_width', None), positive=True)
    result['sensor_height_mm'] = _number(getattr(data, 'sensor_height', None), positive=True)
    if result['f_stop'] is None:
        result['f_stop'] = _number(getattr(dof, 'aperture_fstop', None), positive=True)
    if result['f_stop'] and result['focal_length_mm']:
        result['aperture_diameter_mm'] = result['focal_length_mm'] / result['f_stop']
    enabled = getattr(dof, 'use_dof', None)
    result['dof_enabled'] = enabled if type(enabled) is bool else None
    # Match the live API's enabled-by-default focus controller. DOF simulation
    # is independent of whether the photographer tracks the human or focuses manually.
    autofocus = read_property(data, AUTO_FOCUS_KEY, True) if hasattr(data, 'get') else True
    result['schema_version'] = 3
    result['focus_mode'] = 'AF-C' if autofocus else 'MF'
    if hasattr(data, 'get') and data.get('pb_focus_limited', False):
        result['focus_limited'] = True
    result['focus_distance'] = _number(getattr(dof, 'focus_distance', None), positive=True)
    from physbooth._engine.camera_meter_target import resolve_reference
    result['meter_overlay'] = resolve_reference(scene, result.get('meter_reference'))
    return result
