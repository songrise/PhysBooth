"""Stationary, scene-linear preflash estimates and discrete TTL selection.

No sensor readout or camera/flash state is changed by metering. The reference is
an isolated on-camera light pass, scaled by the actual finite pulse fluence.
"""
from physbooth.profiling import span as _timed
from contextlib import contextmanager
from copy import deepcopy
import math
import time

import numpy as np

from physbooth._engine.camera_flash import REFERENCE_POWER_W, level_fraction, pulse_window
from physbooth._engine.camera_metering import evaluate_auto_exposure


def rgb_values(pixels):
    values = np.asarray(pixels, dtype=np.float64)
    if values.ndim != 3 or values.shape[2] not in (3, 4) or not np.isfinite(values).all():
        raise ValueError('Preflash requires finite HxWx3/4 linear pixels')
    if values.shape[2] == 4:
        alpha = values[..., 3:4]
        return np.divide(values[..., :3], alpha, out=np.zeros_like(values[..., :3]), where=alpha > 1e-8)
    return values


def deviation_ev(rgb, state, method, uv_point=None):
    from physbooth._engine.camera_exposure import (exposure_ev, METER_CALIBRATION, SENSOR_INPUT_EV)
    reading = evaluate_auto_exposure(rgb, method, uv_point)
    compensation = state['exposure_compensation_ev'] if state['mode'] in ('A', 'S') else 0.
    return float(reading['ev100'] - METER_CALIBRATION + SENSOR_INPUT_EV
                 + exposure_ev(state['shutter_seconds'], state['f_stop'])
                 + math.log2(state['iso']/100.) - math.log2(.18) - compensation)


def effective_flash(saved, profile, level):
    fraction = level_fraction(level)
    return dict(saved, output_level=level, manual_output_level=saved['output_level'],
                effective_output_level=level, energy_j=profile['full_energy_j']*fraction,
                pulse_duration_seconds=max(profile['minimum_duration_seconds'],
                                           profile['full_duration_seconds']*fraction))


def evaluate_preflash(ambient, reference, *, state, saved_flash, profile, method, uv_point=None):
    ambient, reference = rgb_values(ambient), rgb_values(reference)
    if ambient.shape != reference.shape:
        raise ValueError('Ambient and preflash grids differ')
    ambient_ev = deviation_ev(ambient, state, method, uv_point)
    levels = profile['output_levels'] if saved_flash['ttl_enabled'] else [saved_flash['output_level']]
    candidates = []
    for level in levels:
        value = effective_flash(saved_flash, profile, level)
        pulse = pulse_window(value, state['shutter_seconds'])
        scale = pulse['effective_energy_j']/(REFERENCE_POWER_W*state['shutter_seconds'])
        total_ev = deviation_ev(ambient + reference*scale, state, method, uv_point)
        candidates.append(dict(output_level=level, deviation_ev=total_ev,
                               effective_energy_j=pulse['effective_energy_j']))
    selected = min(candidates, key=lambda c: (abs(c['deviation_ev']), level_fraction(c['output_level'])))
    limited = None
    if saved_flash['ttl_enabled']:
        if min(c['deviation_ev'] for c in candidates) > 0:
            limited = 'ambient_above_target' if ambient_ev >= 0 else 'minimum_output'
        elif max(c['deviation_ev'] for c in candidates) < 0:
            limited = 'maximum_output'
    return dict(version=1, available=True, estimate='stationary_preflash',
                metering_method=method, metering_uv=list(uv_point) if uv_point is not None else None, ambient_deviation_ev=ambient_ev,
                total_deviation_ev=selected['deviation_ev'], ttl_enabled=saved_flash['ttl_enabled'],
                manual_output_level=saved_flash['output_level'],
                effective_output_level=selected['output_level'], ttl_limit=limited,
                target='current_camera_meter',
                target_compensation_ev=state['exposure_compensation_ev'] if state['mode'] in ('A','S') else 0.,
                candidates=candidates, probe_width=ambient.shape[1], probe_height=ambient.shape[0],
                reference_power_w=REFERENCE_POWER_W,
                excluded_effects=['exposure_motion','scene_motion','handheld_shake','sensor_noise','ISP'])


def stationary_signature(scene):
    camera = scene.camera
    return dict(matrix_world=[list(row) for row in camera.matrix_world], focal_length_mm=float(camera.data.lens),
                f_stop=float(camera.data.dof.aperture_fstop), shift_x=float(camera.data.shift_x),
                shift_y=float(camera.data.shift_y), frame=int(scene.frame_current), subframe=float(scene.frame_subframe))


def capture_signature(scene, state, settings, saved_flash):
    from physbooth._engine.camera_meter_target import camera_meter_selection
    result = dict(nominal_camera=stationary_signature(scene),
                exposure={key:state[key] for key in ('mode','iso','shutter_seconds','f_stop','exposure_compensation_ev')},
                metering_method=settings['auto_exposure_metering'],
                requested_flash=deepcopy(saved_flash), profile=deepcopy(settings['flash']))
    from physbooth.optics import filter_state
    result["optics"] = dict(lens=settings["lens"], **filter_state(state))
    result['metering_selection'] = camera_meter_selection(scene, state, settings)
    return result


def validate_receipt(receipt, signature):
    if not isinstance(receipt, dict) or receipt.get('version') != 2 or type(receipt.get('available')) is not bool:
        raise ValueError('Invalid recorded flash preflash measurement')
    def match(a,b):
        if isinstance(a,dict) and isinstance(b,dict):
            return a.keys()==b.keys() and all(match(a[k],b[k]) for k in a)
        if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(match(x,y) for x,y in zip(a,b))
        if isinstance(a,(int,float)) and not isinstance(a,bool) and isinstance(b,(int,float)) and not isinstance(b,bool):
            return math.isfinite(a) and math.isfinite(b) and math.isclose(a,b,rel_tol=1e-6,abs_tol=1e-5)
        return a==b
    if not match(receipt.get('signature'), signature):
        raise ValueError('Replay flash preflash signature mismatch')
    if not receipt['available']:
        if (not receipt.get('fallback_reason')
                or receipt.get('effective_output_level') != signature['requested_flash']['output_level']
                or signature.get('metering_selection', {}).get('available') is not False):
            raise ValueError('Invalid unavailable preflash fallback')
        return
    for key in ('ambient_deviation_ev','total_deviation_ev'):
        value=receipt.get(key)
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
            raise ValueError('Invalid recorded preflash EV')
    if receipt.get('effective_output_level') not in signature['profile']['output_levels']:
        raise ValueError('Invalid recorded effective flash level')


@contextmanager
def probe_quality(scene):
    render=scene.render
    old={key:getattr(render,key) for key in ('resolution_x','resolution_y','resolution_percentage','use_motion_blur')}
    quality={key:getattr(scene.cycles,key) for key in ('samples','use_denoising','use_adaptive_sampling')}
    try:
        width=max(1,round(render.resolution_x*render.resolution_percentage/100))
        height=max(1,round(render.resolution_y*render.resolution_percentage/100))
        scale=min(1.,320/width)
        render.resolution_x=max(1,round(width*scale));render.resolution_y=max(1,round(height*scale))
        render.resolution_percentage=100;render.use_motion_blur=False
        scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.cycles.use_adaptive_sampling=False
        yield
    finally:
        for key,value in old.items():setattr(render,key,value)
        for key,value in quality.items():setattr(scene.cycles,key,value)


@_timed("meter.preflash")
def measure_preflash(manager, layer, output, temporary, *, settings, state, saved_flash, ambient_cache=None):
    scene=manager.scene;signature=capture_signature(scene,state,settings,saved_flash)
    started=time.monotonic();renders=0
    selection=signature['metering_selection']
    if not selection['available']:
        return dict(version=2, available=False, signature=signature,
                    metering_method=selection['method'], metering_uv=None,
                    fallback_reason=selection['reason'], effective_output_level=saved_flash['output_level'],
                    manual_output_level=saved_flash['output_level'], ttl_enabled=saved_flash['ttl_enabled'],
                    ttl_applied=False, ambient_deviation_ev=None, total_deviation_ev=None,
                    render_count=0, render_seconds=0., estimate='unavailable_target')
    from physbooth._engine.camera_capture import _linear_pixels
    from physbooth._engine.camera_flash import _flash_source
    with probe_quality(scene):
        # Cache belongs only to this capture; no cross-image freshness inference.
        if ambient_cache and ambient_cache.get('signature')==signature['nominal_camera']:
            ambient=ambient_cache['pixels']
        else:
            ambient=_linear_pixels(manager,output,temporary,'preflash_ambient');renders+=1
        with _flash_source(scene,settings['flash'],layer=layer,output=output,buffers=manager.buffers):
            reference=_linear_pixels(manager,output,temporary,'preflash_reference');renders+=1
    from .camera_optics import meter_rgb
    result=evaluate_preflash(meter_rgb(scene, rgb_values(ambient)),
                            meter_rgb(scene, rgb_values(reference)),state=state,saved_flash=saved_flash,
                            profile=settings['flash'],method=selection['method'],uv_point=selection.get('uv_point'))
    result.update(version=2,ttl_applied=bool(saved_flash['ttl_enabled']),signature=signature,render_count=renders,render_seconds=time.monotonic()-started,
                  probe_samples=8,ambient_prepass_reused=renders==1)
    return result
