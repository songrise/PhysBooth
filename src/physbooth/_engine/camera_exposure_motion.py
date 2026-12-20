"""Exposure-only camera trajectories and interchangeable radiance backends.

Persistent intent lives on nominal camera data. Render cameras, animation and
motion flags are private and temporary; no sampled pose enters camera wrappers.
"""
from physbooth.profiling import span as _timed
from contextlib import contextmanager
from .render_state import QUALITY, TIMELINE, RenderStateGuard, set_if_changed
from copy import deepcopy
import json
import math
import time
import uuid

STATE_KEY = 'a3pose_exposure_motion_v1'
DELTA_KEYS = ('zoom_delta_mm', 'pan_delta_deg', 'tilt_delta_deg', 'roll_delta_deg')
_BACKEND = 'cycles_native'
_BACKEND_EXPLICIT = False
_BACKENDS = {}


def default_state():
    return dict(version=1, enabled=False, **dict.fromkeys(DELTA_KEYS, 0.))


def validate_update(*, enabled=None, **deltas):
    if set(deltas)-set(DELTA_KEYS):
        raise ValueError('Unknown exposure-motion parameters')
    if enabled is not None and type(enabled) is not bool:
        raise ValueError('Exposure-motion enabled must be boolean')
    for key, value in deltas.items():
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(key+' must be a finite signed number')
        if key != 'zoom_delta_mm' and abs(value) > 180:
            raise ValueError(key+' must be within -180 to +180 degrees')


def validate_state(state):
    if (not isinstance(state, dict) or set(state) != set(default_state())
            or type(state['version']) is not int or state['version'] != 1):
        raise ValueError('Invalid exposure-motion state; expected contract v1')
    if type(state['enabled']) is not bool or any(state[k] is None for k in DELTA_KEYS):
        raise ValueError('Incomplete exposure-motion state')
    validate_update(enabled=state['enabled'], **{k:state[k] for k in DELTA_KEYS})
    return dict(version=1, enabled=state['enabled'], **{k:float(state[k]) for k in DELTA_KEYS})


def read_state(scene, camera=None):
    data = getattr(camera or getattr(scene,'camera',None),'data',None)
    raw = data.get(STATE_KEY) if data is not None else None
    return validate_state(json.loads(raw)) if raw is not None else default_state()


def write_state(scene, state, camera=None):
    state = validate_state(state)
    (camera or scene.camera).data[STATE_KEY] = json.dumps(state, sort_keys=True)
    return state


def effective(state):
    return state['enabled'] and any(state[k] != 0 for k in DELTA_KEYS)


def validate_path(state, focal, settings, *, f_stop=None):
    from physbooth._engine.camera_controls import validate_focal
    from physbooth.optics import PHONE_LENS, RX_LENS, aperture_at
    if settings['lens']['profile'] == PHONE_LENS and state['zoom_delta_mm'] != 0:
        raise ValueError('Zoom-linked aperture only supports zoom between exposures')
    validate_focal(focal, settings)
    validate_focal(focal-state['zoom_delta_mm'], settings)
    if settings['lens']['profile'] == RX_LENS and f_stop is not None and state['zoom_delta_mm']:
        slowest = max(focal, focal-state['zoom_delta_mm'])
        minimum = aperture_at(settings['lens'], slowest)[0]
        if f_stop < minimum - 1e-6:
            raise ValueError(f"Exposure zoom to {slowest:g} mm requires f/{minimum:g} or narrower")
    if settings['lens']['focal_length_mm'][0] == settings['lens']['focal_length_mm'][1] and state['zoom_delta_mm'] != 0:
        raise ValueError('Exposure zoom requires adjustable optics; fixed lenses allow rotation only')


def set_exposure_motion(scene, *, enabled=None, zoom_delta_mm=None, pan_delta_deg=None,
                        tilt_delta_deg=None, roll_delta_deg=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    settings = scene_capture_settings(scene)
    if not settings['enabled'] or settings['exposure_model'] != 'physical':
        raise ValueError('Exposure motion requires physical capture')
    values = dict(enabled=enabled, zoom_delta_mm=zoom_delta_mm, pan_delta_deg=pan_delta_deg,
                  tilt_delta_deg=tilt_delta_deg, roll_delta_deg=roll_delta_deg)
    validate_update(**values)
    state = read_state(scene)
    state.update({k:v for k,v in values.items() if v is not None})
    state = validate_state(state)
    if state['enabled'] or zoom_delta_mm is not None:
        validate_path(state, scene.camera.data.lens, settings, f_stop=scene.camera.data.dof.aperture_fstop)
    write_state(scene, state)
    return describe(scene)


def describe(scene):
    state = read_state(scene)
    focal = getattr(getattr(getattr(scene,'camera',None),'data',None),'lens',None)
    focal_range = [float(focal)-state['zoom_delta_mm'],float(focal)] if isinstance(focal,(int,float)) and not isinstance(focal,bool) and math.isfinite(focal) else None
    return dict(**state, effective=effective(state), anchor='exposure_end',
                focal_length_exposure_mm=focal_range,
                backend=_BACKEND, rotation_order='local pan, tilt, roll')


def resolve(scene, settings, capture_state, *, backend=None):
    """Freeze the exact executed request before any temporary camera exists."""
    from physbooth._engine.camera_motion import scene_time
    state = read_state(scene)
    focal = float(scene.camera.data.lens)
    validate_path(state, focal, settings, f_stop=capture_state.get("f_stop"))
    if getattr(scene.camera.data, 'type', 'PERSP') != 'PERSP':
        raise ValueError('Exposure motion requires a perspective camera')
    selected = backend or _BACKEND
    if selected not in _BACKENDS:raise ValueError('Replay exposure-motion mismatch: unknown backend')
    return dict(version=1, state=state, backend=selected, anchor='exposure_end',
                nominal_matrix=[list(row) for row in scene.camera.matrix_world],
                focal_length_exposure_mm=[focal-state['zoom_delta_mm'], focal],
                shutter_seconds=float(capture_state['shutter_seconds']),
                scene_time=scene_time(scene), authored_scene_motion=settings['motion_blur'],
                rotation_order='local pan, tilt, roll', uniform_shutter=True)


def request_matches(recorded, current):
    if isinstance(current, bool):
        return type(recorded) is bool and recorded is current
    if isinstance(current, dict):
        return isinstance(recorded, dict) and set(recorded)==set(current) and all(request_matches(recorded[k],v) for k,v in current.items())
    if isinstance(current, list):
        return isinstance(recorded, list) and len(recorded)==len(current) and all(request_matches(a,b) for a,b in zip(recorded,current))
    if isinstance(current, (float,int)) and not isinstance(current,bool):
        return not isinstance(recorded,bool) and isinstance(recorded,(float,int)) and math.isclose(recorded,current,rel_tol=1e-6,abs_tol=1e-6)
    return recorded == current


def pose_at(request, progress):
    from mathutils import Matrix, Quaternion
    nominal = Matrix(request['nominal_matrix'])
    state = request['state']
    def delta(u):
        return (Quaternion((0,1,0), -math.radians(state['pan_delta_deg'])*u)
                @ Quaternion((1,0,0), math.radians(state['tilt_delta_deg'])*u)
                @ Quaternion((0,0,1), math.radians(state['roll_delta_deg'])*u))
    rotation = nominal.to_quaternion() @ delta(1).inverted() @ delta(progress)
    matrix = Matrix.LocRotScale(nominal.translation, rotation, nominal.to_scale())
    start, end = request['focal_length_exposure_mm']
    return matrix, start+(end-start)*progress


@contextmanager
def use_backend(name):
    """Host-only selection for reproducible comparisons; never a planner action."""
    global _BACKEND, _BACKEND_EXPLICIT
    if name not in _BACKENDS:
        raise ValueError('Unknown exposure-motion backend: '+str(name))
    previous, previous_explicit = _BACKEND, _BACKEND_EXPLICIT
    _BACKEND = name
    _BACKEND_EXPLICIT = True
    try:
        yield
    finally:
        _BACKEND, _BACKEND_EXPLICIT = previous, previous_explicit



def _action_curves(owner):
    animation = owner.animation_data
    action = animation.action
    slot = getattr(animation,'action_slot',None)
    if slot is not None and getattr(action,'is_action_layered',False):
        return [curve for layer in action.layers for strip in layer.strips
                if getattr(strip,'type','')=='KEYFRAME'
                for bag in [strip.channelbag(slot)] if bag is not None for curve in bag.fcurves]
    return action.fcurves


class CaptureCamera:
    def __init__(self, scene, request):
        self.scene = scene
        self.request = request
        self.camera = None
        self.actions = []

    def clear_animation(self):
        import bpy
        for owner in (self.camera, self.camera.data):
            animation = owner.animation_data
            if animation and animation.action and animation.action not in self.actions:
                self.actions.append(animation.action)
            owner.animation_data_clear()
        for action in list(self.actions):
            if action.users == 0:
                bpy.data.actions.remove(action)
                self.actions.remove(action)

    def _set_frame(self, frame):
        self.scene.frame_set(math.floor(frame), subframe=frame-math.floor(frame))
        set_if_changed(self.scene, "camera", self.camera)

    def configure_interval(self, start, end):
        """Camera phase is independent of the authored scene clock."""
        from physbooth._engine.camera_motion import shutter_frames
        request = self.request
        timeline = request['scene_time']
        center = (start+end)*.5
        length = shutter_frames(request['shutter_seconds'], timeline['fps'], timeline['fps_base'])
        reference = timeline['frame']+timeline['subframe']
        if request['authored_scene_motion']:
            reference += (center-.5)*length
        self.clear_animation()
        previous = None
        for i in range(17):
            u = i/16
            matrix, focal = pose_at(request, u)
            q = matrix.to_quaternion()
            if previous is not None and q.dot(previous) < 0:
                q.negate()
            previous = q.copy()
            self.camera.location = matrix.translation
            self.camera.rotation_quaternion = q
            self.camera.scale = matrix.to_scale()
            frame = reference+(u-center)*length
            self.camera.keyframe_insert(data_path='rotation_quaternion', frame=frame)
            self.camera.data.lens = focal
            self.camera.data.keyframe_insert(data_path='lens', frame=frame)
        for owner in (self.camera, self.camera.data):
            action = owner.animation_data.action
            if action not in self.actions:
                self.actions.append(action)
            for curve in _action_curves(owner):
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'
                curve.update()
        self._set_frame(reference)
        return reference

    def configure_sample(self, progress):
        from physbooth._engine.camera_motion import shutter_frames
        self.clear_animation()
        timeline = self.request['scene_time']
        reference = timeline['frame']+timeline['subframe']
        if self.request['authored_scene_motion']:
            reference += (progress-.5)*shutter_frames(self.request['shutter_seconds'], timeline['fps'], timeline['fps_base'])
        self._set_frame(reference)
        matrix, focal = pose_at(self.request, progress)
        self.camera.matrix_world = matrix
        self.camera.data.lens = focal
        return reference


@contextmanager
def temporary_camera(scene, request):
    import bpy
    source = scene.camera
    original_matrix = source.matrix_world.copy()
    optics = dict(lens=source.data.lens, aperture_fstop=source.data.dof.aperture_fstop,
                  focus_distance=source.data.dof.focus_distance)
    session = CaptureCamera(scene, request)
    flags = []
    data = None
    try:
        data = source.data.copy()
        data.animation_data_clear()
        proxy = bpy.data.objects.new('_A3PoseExposure_'+uuid.uuid4().hex[:12], data)
        session.camera = proxy
        scene.collection.objects.link(proxy)
        proxy.rotation_mode = 'QUATERNION'
        proxy.matrix_world = original_matrix
        proxy.cycles.use_motion_blur = True
        proxy.cycles.motion_steps = 4
        if not request['authored_scene_motion']:
            for obj in scene.objects:
                if obj == proxy:
                    continue
                cycles = getattr(obj, 'cycles', None)
                if cycles is not None and hasattr(cycles, 'use_motion_blur'):
                    flags.append((cycles, cycles.use_motion_blur, cycles.use_deform_motion))
                    cycles.use_motion_blur = False
                    cycles.use_deform_motion = False
        with RenderStateGuard(scene, TIMELINE):
            scene.camera = proxy
            yield session
    finally:
        for cycles, blur, deform in flags:
            cycles.use_motion_blur = blur
            cycles.use_deform_motion = deform
        # Frame evaluation can update an authored source camera too. Restore its
        # nominal RNA values without touching its animation or wrapper caches.
        if source.matrix_world != original_matrix:
            source.matrix_world = original_matrix
        for key,value in optics.items():
            owner = source.data if key=='lens' else source.data.dof
            if getattr(owner,key) != value:
                setattr(owner,key,value)
        if session.camera is not None:
            session.clear_animation()
            bpy.data.objects.remove(session.camera, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.cameras.remove(data)


class NativeBackend:
    name = 'cycles_native'

    def interval(self, session, io, start, end, name, *, pulse=False):
        from physbooth._engine.camera_motion import motion_settings
        session.configure_interval(start, end)
        seconds = session.request['shutter_seconds']*(end-start)
        with motion_settings(session.scene, seconds=seconds):
            return io(name, motion_blur=True), dict(render_count=1, interval=[start,end])


@_timed("render.motion")
def render_exposure(manager, layer, output, temporary, *, request, settings, effective_flash=None):
    """Resolved request -> linear ambient/flash contributions and provenance."""
    from physbooth._engine.camera_capture import _linear_pixels
    from physbooth._engine.camera_flash import describe as flash_description, pulse_window, _flash_source, REFERENCE_POWER_W
    backend = _BACKENDS[request['backend']]
    scene = manager.scene
    flash = dict(effective_flash) if effective_flash is not None else flash_description(scene)
    flash_rgb = None
    flash_info = dict(**flash, fired=False, render_count=0)
    def io(name, **kwargs):
        return _linear_pixels(manager, output, temporary, name, **kwargs)
    started = time.monotonic()
    with temporary_camera(scene, request) as session:
        before = time.monotonic()
        ambient, ambient_info = backend.interval(session, io, 0., 1., 'motion_ambient')
        ambient_seconds = time.monotonic()-before
        if flash['enabled']:
            window = pulse_window(flash, request['shutter_seconds'])
            start, end = [v+.5 for v in window['handheld_time_window']]
            # Configure before mounting the source, so its midpoint transform
            # follows the same camera trajectory as the ambient exposure.
            session.configure_interval(start,end)
            before = time.monotonic()
            with _flash_source(scene, settings['flash'], layer=layer, output=output, buffers=manager.buffers) as denoising:
                raw, pulse_info = backend.interval(session, io, start, end, 'motion_flash',pulse=True)
            flash_rgb = raw[...,:3]*(window['effective_energy_j']/(REFERENCE_POWER_W*request['shutter_seconds']))
            flash_info = dict(**flash, **window, fired=True, **pulse_info, denoising=denoising,
                render_seconds=time.monotonic()-before, reference_power_w=REFERENCE_POWER_W,
                integration='flash-only mean radiance before one sensor/ISP readout',
                light_motion_model=('camera-mounted source evaluated at pulse midpoint' if request['backend']=='cycles_native'
                                    else 'camera-mounted source evaluated at each pulse sample'))
    metadata = dict(**deepcopy(request), ambient=ambient_info, ambient_render_seconds=ambient_seconds,
                    render_count=ambient_info['render_count']+flash_info['render_count'],
                    render_seconds=time.monotonic()-started)
    return ambient, flash_rgb, flash_info, metadata



class SampledBackend:
    """Uniform optical-time accumulation; host-only comparison implementation."""
    name = 'sampled_accumulation'

    def interval(self, session, io, start, end, name, *, pulse=False):
        import numpy as np
        from physbooth._engine.camera_motion import motion_settings
        scene = session.scene
        count = max(3, math.ceil(48*min(1.,end-start))) if pulse else 48
        budget, seed = scene.cycles.samples, scene.cycles.seed
        per_time = max(1, math.ceil(budget/count))
        total = None
        with RenderStateGuard(scene, QUALITY):
            scene.cycles.samples = per_time
            for i in range(count):
                progress = start+(end-start)*(i+.5)/count
                session.configure_sample(progress)
                scene.cycles.seed = seed+i
                with motion_settings(scene):
                    frame = io(name+'_'+str(i).zfill(3), motion_blur=False)
                if total is None:
                    total = np.zeros_like(frame,dtype=np.float64)
                total += frame/count
            return total.astype(np.float32), dict(render_count=count,interval=[start,end],
                temporal_samples=count,samples_per_time=per_time,nominal_ray_budget=budget,
                actual_ray_budget=count*per_time)


_BACKENDS['cycles_native'] = NativeBackend()
_BACKENDS['sampled_accumulation'] = SampledBackend()
