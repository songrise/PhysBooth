# SPDX-License-Identifier: Apache-2.0
"""Body/lens capabilities and discrete manual controls; no Blender dependency."""
from copy import deepcopy
import math
import re

from physbooth.optics import (PHONE_LENS, RX_LENS, RX_STOPS, aperture_at, linked_limits,
                              normalize_rx_limits, phone_equivalent_mm, rx_equivalent_mm)

AUTO_FOCUS_KEY = "pb_auto_focus_enabled"

# Nominal one-third-stop selections for the manual camera action.
MANUAL_ISO_VALUES = (100, 125, 160, 200, 250, 320, 400, 500, 640, 800, 1000, 1250, 1600, 2000, 2500, 3200, 4000, 5000, 6400, 8000, 10000, 12800)
DEFAULT_SHUTTER_SPEEDS = ('1/8000','1/4000','1/2000','1/1000','1/500','1/250',
                          '1/125','1/60','1/30','1/15','1/8','1/4')


DEFAULT_LEVELS = ['1/1','1/2','1/4','1/8','1/16','1/32','1/64','1/128']


def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError('camera flash '+name+' must be positive and finite')
    return float(value)


def level_fraction(level):
    if not isinstance(level, str) or not re.fullmatch(r'1/[1-9][0-9]*', level):
        raise ValueError('Flash output_level must be a configured fraction such as 1/8')
    denominator = int(level[2:])
    if denominator > 1024 or denominator & (denominator-1):
        raise ValueError('Flash output denominators must be powers of two up to 1024')
    return 1.0 / denominator


def flash_settings(value=None):
    supplied = value is not None
    if value is None:value = {}
    if not isinstance(value, dict):raise ValueError('camera_capture.flash must be a mapping')
    defaults = dict(available=supplied, profile='generic_manual_on_camera', full_energy_j=10.,
        full_duration_seconds=.001, minimum_duration_seconds=.00005,
        output_levels=DEFAULT_LEVELS, default_output_level='1/8', default_sync='front',
        mount_offset_m=[.05,.12,-.05], source_size_m=.06,
        beam_angle_deg=80., color_temperature=5500.)
    if set(value)-set(defaults):raise ValueError('Unknown camera flash options: '+', '.join(sorted(set(value)-set(defaults))))
    result = {**deepcopy(defaults), **deepcopy(value)}
    if type(result['available']) is not bool:raise ValueError('flash.available must be boolean')
    if not isinstance(result['profile'], str) or not result['profile'].strip():raise ValueError('flash.profile must be a nonempty name')
    for key in ('full_energy_j','full_duration_seconds','minimum_duration_seconds','source_size_m','beam_angle_deg','color_temperature'):
        result[key] = _positive(result[key], key)
    if result['minimum_duration_seconds'] > result['full_duration_seconds']:
        raise ValueError('Minimum flash duration exceeds full-output duration')
    if not 0 < result['beam_angle_deg'] <= 180:raise ValueError('Flash beam angle must be in (0, 180]')
    if not 1000 <= result['color_temperature'] <= 40000:raise ValueError('Flash color temperature must be 1000-40000 K')
    levels = result['output_levels']
    if not isinstance(levels, list) or not levels or len(set(levels)) != len(levels):
        raise ValueError('Flash output_levels must be a nonempty unique list')
    fractions = [level_fraction(level) for level in levels]
    if fractions != sorted(fractions, reverse=True):raise ValueError('Flash levels must be ordered strongest to weakest')
    if result['default_output_level'] not in levels:raise ValueError('Default flash output is not configured')
    if result['default_sync'] not in ('front','rear'):raise ValueError('Flash sync must be front or rear')
    offset = result['mount_offset_m']
    if not isinstance(offset, (list, tuple)) or len(offset) != 3 or any(
        isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in offset):
        raise ValueError('flash.mount_offset_m must contain three finite camera-local coordinates')
    result['mount_offset_m'] = [float(x) for x in offset]
    return result


def pair(value, name):
    if not isinstance(value,(list,tuple)) or len(value)!=2:
        raise ValueError(name+' must contain [minimum, maximum]')
    if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<=0 for x in value) or value[0]>value[1]:
        raise ValueError(name+' requires ordered positive finite limits')
    return [float(x) for x in value]


def lens_settings(value, profile):
    from physbooth.optics import lens_profile
    if value is None:
        return lens_profile(None, profile)
    if not isinstance(value, dict):
        raise ValueError("Expected lens settings")
    result = lens_profile(value.get("profile"), profile)
    if value.keys() - result.keys():
        raise ValueError("Unexpected lens fields")
    for key in ("psf", "aperture_blades", "min_focus_m", "tele_focus_m", "corner_ev"):
        if key in value and value[key] != result[key]:
            raise ValueError("Inconsistent lens profile " + key)
    for key in ("focal_length_mm", "aperture_range"):
        lo, hi = result[key]
        limits = pair(value.get(key, result[key]), "camera_capture.lens." + key)
        if limits[0] < lo or limits[1] > hi:
            raise ValueError("Outside lens profile " + key)
        result[key] = limits
    if result["profile"] == PHONE_LENS:
        derived = linked_limits(result)
        if "aperture_range" in value and result["aperture_range"] != derived:
            raise ValueError("Phone aperture range must follow focal limits")
        result["aperture_range"] = derived
    if result["profile"] == RX_LENS:
        normalize_rx_limits(result)
    return result


def shutter_seconds(label):
    if not isinstance(label,str) or not re.fullmatch(r'(?:1/[1-9][0-9]*|[0-9]+(?:\.[0-9]+)?)',label):
        raise ValueError('Shutter speed must be a configured string, such as 1/125')
    seconds=1/int(label[2:]) if label.startswith('1/') else float(label)
    if not math.isfinite(seconds) or seconds<=0:raise ValueError('Invalid shutter speed')
    return seconds


def shutter_settings(value=None):
    if value is None:value=DEFAULT_SHUTTER_SPEEDS
    if not isinstance(value,(list,tuple)) or not value:raise ValueError('shutter_speeds must be a nonempty list')
    seconds=[shutter_seconds(x) for x in value]
    if len(set(seconds))!=len(seconds) or seconds!=sorted(seconds):
        raise ValueError('shutter_speeds must be unique and ordered fastest to slowest')
    return list(value)


def capabilities(settings):
    lens=settings['lens'];lo,hi=lens['aperture_range']
    coupled = lens["profile"] == PHONE_LENS
    adjustable = lo < hi and not coupled
    cap = dict(modes=['A','S','M'] if adjustable else ['A','M'],
        focal_length_mm=list(lens['focal_length_mm']),aperture_range=[lo,hi],
        adjustable_focal_length=lens['focal_length_mm'][0]<lens['focal_length_mm'][1],
        adjustable_aperture=adjustable,shutter_speeds=list(settings['shutter_speeds']))
    if coupled:
        cap.update(aperture_coupled_to_zoom=True,
                   equivalent_focal_length_mm=[phone_equivalent_mm(f) for f in lens["focal_length_mm"]])
    if lens["profile"] == RX_LENS:
        start, end = lens["focal_length_mm"]
        cap["equivalent_focal_length_mm"] = [rx_equivalent_mm(f) for f in (start, end)]
        cap["min_f_stop_by_focal_mm"] = [
            [f, aperture_at(lens, f)[0]]
            for f in [start, *(mm for mm, _ in RX_STOPS if start < mm <= end)]
        ]
    return cap


def validate_mode(mode, settings):
    if not isinstance(mode,str) or mode not in capabilities(settings)['modes']:
        raise ValueError('Camera mode must be one of '+', '.join(capabilities(settings)['modes']))
    return mode


def validate_shutter(speed, settings):
    if not isinstance(speed,str) or speed not in settings['shutter_speeds']:
        raise ValueError('speed must be one of: '+', '.join(settings['shutter_speeds']))
    return shutter_seconds(speed)


def validate_focal(value, settings, *, adjustable=False):
    lo,hi=settings['lens']['focal_length_mm']
    if adjustable and lo==hi:raise ValueError('This lens has fixed focal length')
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo-1e-6<=value<=hi+1e-6:
        raise ValueError(f'focal_length must be within {lo:g}–{hi:g} mm')
    return min(hi,max(lo,float(value)))


def filter_skills(skills, settings):
    omit=set()
    if (not settings['enabled'] or settings['exposure_model']!='physical'
            or not settings.get('flash',{}).get('available',False)):
        omit.add('set_camera_flash')
    if not settings['enabled'] or settings['exposure_model']!='physical':
        omit.update(('set_camera_mode','set_shutter_speed','set_ae_lock','set_iso','set_exposure_motion'))
    if not settings['enabled']:return [x for x in skills if x not in omit]
    cap=capabilities(settings)
    if not cap['adjustable_focal_length']:omit.update(('zoom','dolly_zoom'))
    if not cap['adjustable_aperture']:omit.add('set_aperture')
    return [x for x in skills if x not in omit]
