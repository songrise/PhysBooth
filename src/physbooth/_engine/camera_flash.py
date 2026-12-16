"""Configured camera-mounted flash; pulse state lives on camera data.

The generic profile is illustrative radiant energy, not measured commercial
flash calibration. No registry, persistent light object, or frame loop. TTL is resolved per capture.
"""
from physbooth.profiling import span as _timed
from contextlib import contextmanager, nullcontext
from copy import deepcopy
import json
import math
import re
import uuid

STATE_KEY = 'a3pose_camera_flash_v1'
REFERENCE_POWER_W = 200.0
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


def default_state(profile):
    return dict(version=2, enabled=False, output_level=profile['default_output_level'], sync=profile['default_sync'], ttl_enabled=False)


def validate_state(state, profile=None):
    if not isinstance(state,dict) or set(state)!={'version','enabled','output_level','sync','ttl_enabled'} or type(state['version']) is not int or state['version']!=2:
        raise ValueError('Invalid camera flash state; expected contract v2')
    if type(state['enabled']) is not bool or type(state['ttl_enabled']) is not bool or state['sync'] not in ('front','rear'):
        raise ValueError('Invalid camera flash enabled/sync/TTL state')
    level_fraction(state['output_level'])
    if profile is not None:
        validate_update(profile,enabled=state['enabled'],output_level=state['output_level'],sync=state['sync'],ttl_enabled=state['ttl_enabled'],require_available=False)
        if state['enabled'] and not profile['available']:raise ValueError('This camera has no configured flash')
    return deepcopy(state)


def validate_update(profile, *, enabled=None, output_level=None, sync=None, ttl_enabled=None, require_available=True):
    if require_available and not profile['available']:raise ValueError('This camera has no configured flash')
    if enabled is not None and type(enabled) is not bool:raise ValueError('Flash enabled must be boolean')
    if output_level is not None and (not isinstance(output_level,str) or output_level not in profile['output_levels']):
        raise ValueError('Flash output_level must be one of '+', '.join(profile['output_levels']))
    if ttl_enabled is not None and type(ttl_enabled) is not bool:raise ValueError('Flash ttl_enabled must be boolean')
    if sync is not None and sync not in ('front','rear'):raise ValueError('Flash sync must be front or rear')


def read_state(scene, camera=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    profile = scene_capture_settings(scene)['flash']
    data = getattr(camera or scene.camera, 'data', None)
    raw = data.get(STATE_KEY) if data is not None else None
    return validate_state(json.loads(raw), profile) if raw is not None else default_state(profile)


def write_state(scene, state, camera=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    validated = validate_state(state, scene_capture_settings(scene)['flash'])
    (camera or scene.camera).data[STATE_KEY] = json.dumps(validated, sort_keys=True)
    return validated


def set_camera_flash(scene, *, enabled=None, output_level=None, sync=None, ttl_enabled=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    settings = scene_capture_settings(scene)
    if not settings['enabled'] or settings['exposure_model'] != 'physical':
        raise ValueError('Camera flash requires physical capture')
    validate_update(settings['flash'], enabled=enabled, output_level=output_level, sync=sync, ttl_enabled=ttl_enabled)
    state = read_state(scene)
    for key,value in dict(enabled=enabled,output_level=output_level,sync=sync,ttl_enabled=ttl_enabled).items():
        if value is not None:state[key] = value
    write_state(scene, state)
    return describe(scene)


def describe(scene, *, shutter_seconds=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    settings = scene_capture_settings(scene);profile = settings['flash'];state = read_state(scene)
    fraction = level_fraction(state['output_level'])
    result = dict(**state, available=profile['available'] and settings['enabled'] and settings['exposure_model']=='physical',
        profile=profile['profile'], energy_j=profile['full_energy_j']*fraction,
        pulse_duration_seconds=max(profile['minimum_duration_seconds'],profile['full_duration_seconds']*fraction),
        output_levels=list(profile['output_levels']), mount='camera', metering=('TTL preflash; ambient meters exclude flash' if state['ttl_enabled'] else 'manual; ambient meters exclude flash'))
    if shutter_seconds is not None and result['available'] and result['enabled']:
        result.update(pulse_window(result, shutter_seconds))
    return result


def pulse_window(flash, shutter_seconds):
    """Uniform global shutter and box pulse; account for clipped long pulses."""
    shutter = _positive(shutter_seconds, 'shutter duration')
    duration = _positive(flash['pulse_duration_seconds'], 'pulse duration')
    overlap = min(duration, shutter);fraction = overlap/shutter
    window = [-.5,-.5+fraction] if flash['sync']=='front' else [.5-fraction,.5]
    return dict(pulse_overlap_seconds=overlap, effective_energy_j=flash['energy_j']*overlap/duration,
        pulse_clipped=duration>shutter, handheld_time_window=window,
        center_offset_seconds=sum(window)*.5*shutter)


@contextmanager
def _rig(scene, profile, buffers):
    """One temporary, normally unpowered light group for the current exposure."""
    import bpy
    from physbooth._engine.lighting_tools import _kelvin_to_rgb

    view_layer = scene.view_layers[0]
    group = view_layer.lightgroups.add(name='_A3PoseFlash_'+uuid.uuid4().hex[:12])
    data = obj = None
    try:
        data = bpy.data.lights.new(group.name, 'AREA')
        data.energy = 0.
        data.shape = 'DISK'
        data.size = profile['source_size_m']
        data.spread = math.radians(profile['beam_angle_deg'])
        data.color = _kelvin_to_rgb(profile['color_temperature'])
        obj = bpy.data.objects.new(group.name, data)
        scene.collection.objects.link(obj)
        obj.parent = scene.camera
        obj.lightgroup = group.name
        bpy.context.view_layer.update()
        view_layer.update_render_passes()
        if scene.cycles.use_denoising:
            buffers.flash_denoise()
        yield obj
    finally:
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.lights.remove(data)
        view_layer.lightgroups.remove(group)
        view_layer.update_render_passes()


@contextmanager
def shared_flash(buffers, profile):
    # Deliberate motion swaps cameras. There, each pulse must retain the
    # lifetime of its own camera, including its motion blur flags.
    if profile is None:
        yield
        return
    with _rig(buffers.scene, profile, buffers) as light:
        buffers.flash = light
        try:
            yield
        finally:
            buffers.flash = None


@contextmanager
def _flash_source(scene, profile, *, layer, output, buffers):
    import bpy
    from mathutils import Matrix

    rig = nullcontext(buffers.flash) if buffers.flash is not None else _rig(scene, profile, buffers)
    with rig as obj:
        obj.matrix_world = scene.camera.matrix_world.normalized() @ Matrix.Translation(profile['mount_offset_m'])
        bpy.context.view_layer.update()
        socket = layer.outputs.get('Combined_' + obj.lightgroup)
        if socket is None:
            raise RuntimeError('Cycles camera-flash light-group output is unavailable')
        denoise_node = None
        links = scene.node_tree.links
        try:
            obj.data.energy = REFERENCE_POWER_W
            diagnostics = dict(applied=False, algorithm=None, hdr=True,
                stage='scene_linear_flash_before_energy_scaling_and_sensor', device=None)
            if scene.cycles.use_denoising:
                # Light-group Combined outputs do not inherit beauty-pass denoising.
                # Use the flash image alone: ambient guide passes can be at a different
                # time/pose than this pulse. Sensor noise is introduced later.
                denoise_node = buffers.flash_denoise()
                scene.node_tree.links.new(socket, denoise_node.inputs['Image'])
                scene.node_tree.links.new(denoise_node.outputs['Image'], output.inputs[0])
                from physbooth._engine.render_denoising import denoising_device
                with denoising_device(scene) as device:
                    diagnostics.update(applied=True, algorithm='OPENIMAGEDENOISE', device=device['device'])
                    yield diagnostics
            else:
                scene.node_tree.links.new(socket, output.inputs[0])
                yield diagnostics
        finally:
            obj.data.energy = 0.
            if denoise_node is not None:
                for link in list(denoise_node.inputs['Image'].links):
                    links.remove(link)
            links.new(layer.outputs["Image"], output.inputs[0])


@_timed("render.flash")
def render_flash_frame(manager, layer, output, temporary, *, settings, capture_state, effective_flash=None):
    """One additional native render for the finite pulse, no temporal frame loop."""
    from physbooth._engine.camera_capture import _linear_pixels
    from physbooth._engine.camera_motion import motion_settings, scene_time
    scene = manager.scene;flash = dict(effective_flash) if effective_flash is not None else describe(scene)
    if not flash['enabled']:return None, dict(**flash, fired=False, render_count=0)
    if not flash['available']:raise ValueError('Enabled flash requires configured physical capture')
    if scene.render.engine != 'CYCLES':raise ValueError('Camera flash requires the Cycles render engine')
    window = pulse_window(flash, capture_state['shutter_seconds'])
    timeline = scene_time(scene);camera = scene.camera
    trigger = timeline['frame']+timeline['subframe']
    moving = settings['motion_blur']
    if moving:trigger += window['center_offset_seconds']*timeline['fps']/timeline['fps_base']
    try:
        if moving:
            frame = math.floor(trigger);scene.frame_set(frame, subframe=trigger-frame);scene.camera = camera
        with _flash_source(scene, settings['flash'], layer=layer, output=output, buffers=manager.buffers) as denoising:
            with motion_settings(scene, seconds=window['pulse_overlap_seconds'] if moving else None):
                raw = _linear_pixels(manager, output, temporary, 'flash', motion_blur=moving)
        # One common sensor exposure follows: convert pulse fluence to mean radiance.
        rgb = raw[...,:3]*(window['effective_energy_j']/(REFERENCE_POWER_W*capture_state['shutter_seconds']))
        return rgb, dict(**flash, **window, fired=True, render_count=1, reference_power_w=REFERENCE_POWER_W,
            denoising=denoising,
            trigger_frame=trigger, scene_time=timeline, native_pulse_motion_blur=moving,
            light_motion_model='camera-mounted source evaluated at pulse midpoint',
            integration='flash-only mean radiance added before one sensor/ISP readout')
    finally:
        scene.camera = camera
        if scene.frame_current != timeline['frame'] or abs(scene.frame_subframe-timeline['subframe'])>1e-7:
            scene.frame_set(timeline['frame'],subframe=timeline['subframe']);scene.camera = camera
