# SPDX-License-Identifier: GPL-3.0-or-later
"""Relative physical exposure, camera state and deterministic replay boundaries.

No bpy dependency. Calibration is fixed at f/4, 1/1000 s, ISO100; it is
relative to renderer RGB, not a measured lux/second calibration. AEL locks a
meter reference, independently of compensation and the manually selected ISO.
"""
from copy import deepcopy
from physbooth import white_balance
from physbooth._engine.camera_controls import MANUAL_ISO_VALUES
import json
import math
from pathlib import Path

STATE_KEY = "a3pose_physical_exposure_v2"
LOCK_KEY = "a3pose_ae_lock_enabled"
SETTINGS_KEY = "a3pose_camera_capture_v1"
REFERENCE_F_STOP = 4.0
REFERENCE_SECONDS = .001
METER_CALIBRATION = 3.0
# Shared renderer-to-sensor scale; independent of ISO, aperture and profile.
SENSOR_INPUT_SCALE = 0.01
SENSOR_INPUT_EV = math.log2(SENSOR_INPUT_SCALE)
_trace_path = None
_events = []
_replay = None
_cursor = 0


def positive(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(label + " must be positive and finite")
    return float(value)


def validate_iso(value):
    if type(value) is not int or not 100 <= value <= 12800:
        raise ValueError("ISO must be an integer from 100 to 12800")
    return value


def validate_iso_selection(value):
    """Validate a manual camera selection; sensor state keeps its numeric range."""
    validate_iso(value)
    if value not in MANUAL_ISO_VALUES:
        raise ValueError("set_iso must be one of: " + ", ".join(map(str, MANUAL_ISO_VALUES)))
    return value


def physical_enabled(scene):
    from physbooth._engine.camera_sensor import scene_capture_settings
    settings = scene_capture_settings(scene)
    return settings["enabled"] and settings["exposure_model"] == "physical"


def limits(scene):
    from physbooth._engine.camera_sensor import scene_capture_settings
    settings = scene_capture_settings(scene)
    return settings["shutter_min_seconds"], settings["shutter_max_seconds"]


def default_state(mode='A'):
    return dict(version=2, mode=mode, ae_lock_enabled=False, iso=100,
                nd_stops=0, diffusion_filter=None, white_balance=white_balance.neutral(),
                shutter_seconds=REFERENCE_SECONDS, f_stop=REFERENCE_F_STOP,
                exposure_compensation_ev=0., metered_ev100=None, locked_ev100=None,
                exposure_error_ev=0., meter_provenance="unmetered")


def validate_state(value):
    if not isinstance(value,dict) or value.get('version')!=2:
        raise ValueError('Unsupported exposure state; expected camera-mode contract v2')
    from physbooth.optics import filter_state
    state=deepcopy(value)
    state.update(filter_state(state))
    state["white_balance"] = white_balance.setting(state.get("white_balance", white_balance.neutral()))
    if state.get('mode') not in ('A','S','M') or type(state.get('ae_lock_enabled')) is not bool:
        raise ValueError('Explicit camera mode and ae_lock_enabled are required')
    validate_iso(state['iso'])
    positive(state['shutter_seconds'],'shutter_seconds');positive(state['f_stop'],'f_stop')
    for key in ('exposure_compensation_ev','exposure_error_ev','metered_ev100','locked_ev100'):
        v=state[key]
        if v is None and key in ('metered_ev100','locked_ev100'):continue
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v):
            raise ValueError(key+' must be finite')
    if abs(state['exposure_compensation_ev'])>2:raise ValueError('Compensation must be within +/-2 EV')
    from physbooth._engine.camera_meter_target import validate_reference
    for key in ('meter_reference', 'locked_meter_reference'):
        if key in state: state[key] = validate_reference(state[key])
    return state


def exposure_ev(shutter_seconds, f_stop):
    return math.log2(positive(shutter_seconds,'shutter_seconds')/REFERENCE_SECONDS)-2*math.log2(positive(f_stop,'f_stop')/REFERENCE_F_STOP)


def needs_meter(state):
    return state['mode'] in ('A','S') and not state['ae_lock_enabled']


def resolve(state, f_stop, *, meter_ev100=None, shutter_min_seconds=1/8000,
            shutter_max_seconds=.25, aperture_range=(1.4,22.), variable_stop=False):
    state=validate_state(state);state['f_stop']=positive(f_stop,'f_stop')
    low,high=positive(shutter_min_seconds,'shutter_min_seconds'),positive(shutter_max_seconds,'shutter_max_seconds')
    amin,amax=aperture_range
    if low>high or amin>amax:raise ValueError('Reversed exposure bounds')
    if state['mode']=='S' and amin==amax and not variable_stop:raise ValueError('S mode requires adjustable aperture')
    if state['mode']!='A' and not low-1e-10<=state['shutter_seconds']<=high+1e-10:
        raise ValueError('Selected shutter is outside configured bounds')
    if meter_ev100 is not None:
        if isinstance(meter_ev100,bool) or not math.isfinite(meter_ev100):raise ValueError('Meter must be finite')
        state.update(metered_ev100=float(meter_ev100),meter_provenance='measured')
    meter=state['locked_ev100'] if state['ae_lock_enabled'] and state['mode']!='M' else state['metered_ev100']
    if meter is None:
        meter=METER_CALIBRATION+math.log2(.18)-SENSOR_INPUT_EV-exposure_ev(state['shutter_seconds'],f_stop)-math.log2(state['iso']/100)
        state['meter_provenance']='initial_capture_reference'
    compensation=state['exposure_compensation_ev'] if state['mode']!='M' else 0.
    target=math.log2(.18)+METER_CALIBRATION-meter+compensation-math.log2(state['iso']/100)-SENSOR_INPUT_EV
    if state['mode']=='A':
        requested=math.log2(REFERENCE_SECONDS)+2*math.log2(f_stop/REFERENCE_F_STOP)+target
        state['shutter_seconds']=2**min(math.log2(high),max(math.log2(low),requested))
    elif state['mode']=='S':
        requested=math.log2(REFERENCE_F_STOP)+.5*(math.log2(state['shutter_seconds']/REFERENCE_SECONDS)-target)
        state['f_stop']=2**min(math.log2(amax),max(math.log2(amin),requested))
    elif not low-1e-10<=state['shutter_seconds']<=high+1e-10:
        raise ValueError('Manual shutter is outside configured bounds')
    if not amin-1e-6<=state['f_stop']<=amax+1e-6:raise ValueError('Aperture is outside configured lens bounds')
    state['exposure_error_ev']=target-exposure_ev(state['shutter_seconds'],state['f_stop'])
    return state


def read_state(scene, camera=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    config=scene_capture_settings(scene);camera=camera or getattr(scene,'camera',None)
    raw=scene.get(STATE_KEY)
    if raw is None and camera is not None:raw=camera.data.get(STATE_KEY)
    state=validate_state(json.loads(raw)) if raw is not None else default_state(config['mode'])
    if camera is not None:state['f_stop']=float(camera.data.dof.aperture_fstop)
    if raw is None:
        state['shutter_seconds']=min(config['shutter_max_seconds'],max(config['shutter_min_seconds'],state['shutter_seconds']))
    return state


def write_state(scene, state, camera=None):
    state=validate_state(state);camera=camera or getattr(scene,'camera',None)
    raw=json.dumps(state,sort_keys=True)
    scene[STATE_KEY]=raw;scene[LOCK_KEY]=state['ae_lock_enabled']
    if camera is not None:
        camera.data[STATE_KEY]=raw
        camera.data.dof.aperture_fstop=state['f_stop']
        scene.view_settings.exposure=exposure_ev(state['shutter_seconds'],state['f_stop'])
    return state


def resolve_scene(scene, *, meter_ev100=None):
    from physbooth._engine.camera_sensor import scene_capture_settings
    from physbooth._engine.camera_controls import validate_mode
    cfg=scene_capture_settings(scene);state=read_state(scene)
    from physbooth.optics import RX_LENS, aperture_at
    validate_mode(state['mode'],cfg)
    focal = scene.camera.data.lens
    variable = cfg['lens']['profile'] == RX_LENS
    if variable and state['mode'] == 'S':
        # Use a constant achievable stop throughout a zoom exposure.
        from .camera_exposure_motion import read_state as read_motion
        sweep = read_motion(scene)
        if sweep['enabled']:
            focal = max(focal, focal - sweep['zoom_delta_mm'])
    state=resolve(state,scene.camera.data.dof.aperture_fstop,meter_ev100=meter_ev100,
                  shutter_min_seconds=cfg['shutter_min_seconds'],shutter_max_seconds=cfg['shutter_max_seconds'],
                  aperture_range=aperture_at(cfg['lens'], focal), variable_stop=variable)
    return write_state(scene,state)


def set_filters(scene, **changes):
    from physbooth.optics import check_filters
    from .camera_sensor import scene_capture_settings
    state = read_state(scene)
    active = check_filters({**state, **changes}, scene_capture_settings(scene)["filters"])
    # Cached readings are through the lens. Shift a recent reading by the
    # exact ND delta, but never replace a locked reference or force a render.
    if state["metered_ev100"] is not None:
        state["metered_ev100"] += state["nd_stops"] - active["nd_stops"]
    state.update(active)
    write_state(scene, state)
    resolve_scene(scene)
    return active


def set_ae_lock(scene, locked):
    if type(locked) is not bool:raise ValueError('locked must be boolean')
    state=read_state(scene)
    reference=state['metered_ev100']
    if locked and reference is None:
        reference=METER_CALIBRATION+math.log2(.18)-SENSOR_INPUT_EV-exposure_ev(state['shutter_seconds'],state['f_stop'])-math.log2(state['iso']/100)
        state['meter_provenance']='initial_capture_reference'
    if locked:
        state['locked_meter_reference'] = deepcopy(state.get('meter_reference'))
    else:
        state['locked_meter_reference'] = None
    state.update(ae_lock_enabled=locked,locked_ev100=reference if locked else None)
    return write_state(scene,state)


def set_mode(scene, mode):
    from physbooth._engine.camera_sensor import scene_capture_settings
    from physbooth._engine.camera_controls import validate_mode
    validate_mode(mode,scene_capture_settings(scene))
    state=read_state(scene);state['mode']=mode
    return write_state(scene,state)


def describe(scene):
    from physbooth._engine.camera_sensor import scene_capture_settings
    from physbooth._engine.camera_controls import capabilities
    from physbooth._engine.camera_flash import describe as describe_flash
    from physbooth._engine.camera_exposure_motion import describe as describe_motion
    state=read_state(scene);seconds=state['shutter_seconds']
    from physbooth._engine.camera_meter_target import reference_for_state
    reference = reference_for_state(state)
    return dict(metering_method=reference['method'] if reference else None, iso=state['iso'],shutter_seconds=seconds,
                shutter_speed=f'1/{1/seconds:.6g}' if seconds<.1 else f'{seconds:.6g} s',
                f_stop=state['f_stop'],camera_mode=state['mode'],
                exposure_mode={'A':'aperture_priority','S':'shutter_priority','M':'manual'}[state['mode']],
                ae_lock_enabled=state['ae_lock_enabled'],ael_active=state['ae_lock_enabled'] and state['mode']!='M',
                automatic_parameter={'A':'shutter','S':'aperture','M':None}[state['mode']],
                exposure_compensation_ev=state['exposure_compensation_ev'],
                compensation_active=state['mode']!='M',gain_ev=math.log2(state['iso']/100),
                exposure_error_ev=state['exposure_error_ev'],camera_capabilities=capabilities(scene_capture_settings(scene)),
                camera_flash=describe_flash(scene, shutter_seconds=seconds),
                exposure_motion=describe_motion(scene))


def start_trace(path, replay_events=None, enabled=True):
    global _trace_path, _events, _replay, _cursor
    _trace_path = Path(path) if path and enabled else None
    _events = []
    _replay = deepcopy(replay_events)
    _cursor = 0
    if _trace_path is not None:
        _trace_path.parent.mkdir(parents=True, exist_ok=True)
        _trace_path.write_text(json.dumps(dict(version=2, events=[])))


def _event(value):
    _events.append(deepcopy(value))
    if _trace_path is not None:
        _trace_path.write_text(json.dumps(dict(version=2, events=_events), indent=2))


def _next(kind):
    global _cursor
    if _replay is None:
        return None
    if _cursor >= len(_replay) or _replay[_cursor].get("kind") != kind:
        raise ValueError("Replay exposure boundary order mismatch: " + kind)
    event = deepcopy(_replay[_cursor])
    _cursor += 1
    return event


def replay_meter(uv=None, *, mode="spot"):
    event = _next("meter")
    if event is None:
        return None
    if event.get("mode", "spot") != mode:
        raise ValueError("Replay meter mode mismatch")
    if mode == "spot" and (uv is None or len(uv) != len(event["uv"])
            or any(abs(a-b) > 1e-5 for a, b in zip(uv, event["uv"]))):
        raise ValueError("Replay meter identity mismatch")
    _event(event)
    return event["reading"]


def record_meter(uv, ev100, luminance, *, mode="spot", diagnostics=None):
    reading = dict(diagnostics or {}, ev100=ev100, luminance=luminance)
    event = dict(kind="meter", reading=reading)
    if mode == "spot":
        event["uv"] = list(uv)
    elif mode == "matrix":
        event["mode"] = "matrix"
    else:
        raise ValueError("Unknown meter mode")
    _event(event)


def meter_reference_boundary(scene, method, uv=None, *, origin='automatic'):
    """Attach locators to existing meter events; never create another boundary."""
    from physbooth._engine.camera_meter_target import make_reference
    method = 'spot' if method == 'center' else method
    event = _events[-1] if _events and _events[-1]['kind'] == 'meter' else None
    if event is not None:
        matches = event.get('mode', 'spot') == method
        if method == 'spot': matches = matches and list(uv or (.5,.5)) == event.get('uv')
        if not matches: event = None
    if _replay is not None:
        return deepcopy(event['reading'].get('meter_reference')) if event else None
    ref = make_reference(scene, method, uv, origin=origin)
    if event is not None:
        event['reading']['meter_reference'] = deepcopy(ref)
        if _trace_path is not None:
            _trace_path.write_text(json.dumps(dict(version=2, events=_events), indent=2))
    return ref


def capture_boundary(scene, *, meter_reading=None):
    """Resolve live exposure before capture; replay uses recorded decisions.

    The optional callback uses the final raw frame for A or a bounded prepass
    when required. Replay consumes recorded decisions without fresh metering.
    """
    if meter_reading is not None and needs_meter(read_state(scene)):
        from physbooth._engine.camera_sensor import scene_capture_settings
        matrix = scene_capture_settings(scene)["auto_exposure_metering"] == "matrix"
        mode, uv = ("matrix", None) if matrix else ("spot", (.5, .5))
        if _replay is None:
            reading = meter_reading()
            diagnostics = reading if matrix else {"metering_algorithm": "capture_center_v1"}
            from physbooth._engine.camera_meter_target import make_reference
            diagnostics = dict(diagnostics, meter_reference=make_reference(scene, mode, uv))
            record_meter(uv, reading["ev100"], reading["luminance"], mode=mode,
                         diagnostics=diagnostics)
            resolve_scene(scene, meter_ev100=reading["ev100"])
            state = read_state(scene); state['meter_reference'] = diagnostics['meter_reference']; write_state(scene, state)
        elif _cursor < len(_replay) and _replay[_cursor].get("kind") == "meter":
            reading = replay_meter(uv, mode=mode)
            resolve_scene(scene, meter_ev100=reading["ev100"])
            # New meter events carry their original scene-bound locator.
            if 'meter_reference' in reading:
                state = read_state(scene); state['meter_reference'] = deepcopy(reading['meter_reference']); write_state(scene, state)
    from physbooth._engine.camera_sensor import scene_capture_settings
    from physbooth._engine.camera_motion import scene_time, validate_scene_time
    from physbooth._engine.camera_flash import describe as describe_flash
    flash = describe_flash(scene)
    from physbooth._engine import camera_exposure_motion as exposure_motion
    motion_state = exposure_motion.read_state(scene)
    timeline = scene_time(scene) if scene_capture_settings(scene)["motion_blur"] or flash['enabled'] or exposure_motion.effective(motion_state) else None
    f_stop = float(scene.camera.data.dof.aperture_fstop)
    event = _next("capture")
    if event is not None:
        from physbooth.optics import filter_state
        if event["state"].get("white_balance") != read_state(scene)["white_balance"]:
            raise ValueError("Replay white balance mismatch")
        if filter_state(event["state"]) != filter_state(read_state(scene)):
            raise ValueError("Replay optical filter mismatch")
        if event.get('camera_flash') != (flash if flash['available'] else None):
            raise ValueError('Replay camera flash mismatch')
        if event["state"].get("mode") != read_state(scene)["mode"]:
            raise ValueError("Replay camera mode mismatch")
        if event["state"]["mode"] != "S" and abs(event["f_stop"]-f_stop) > 1e-5:
            raise ValueError("Replay aperture mismatch")
        if "scene_time" in event:
            validate_scene_time(event["scene_time"], scene)
        write_state(scene, event["state"])
    state = read_state(scene) if event is not None else resolve_scene(scene)
    f_stop = float(scene.camera.data.dof.aperture_fstop)
    motion_request = None
    if exposure_motion.effective(motion_state):
        recorded_backend = (event.get('exposure_motion') or {}).get('backend') if event is not None else None
        selected_backend = None if exposure_motion._BACKEND_EXPLICIT else recorded_backend
        motion_request = exposure_motion.resolve(scene, scene_capture_settings(scene), state,backend=selected_backend)
        if event is not None:
            if not exposure_motion.request_matches(event.get('exposure_motion'),motion_request):
                raise ValueError('Replay exposure-motion mismatch')
            motion_request = deepcopy(event['exposure_motion'])
    elif event is not None and event.get('exposure_motion'):
        if event['exposure_motion'].get('state',exposure_motion.default_state()) != motion_state:
            raise ValueError('Replay exposure-motion mismatch')
    record = dict(kind="capture", f_stop=f_stop, state=state)
    if motion_request is not None:
        record['exposure_motion'] = motion_request
    elif exposure_motion.STATE_KEY in scene.camera.data:
        record['exposure_motion'] = dict(state=motion_state, effective=False)
    if flash['available']:record['camera_flash'] = flash
    if timeline is not None:
        record["scene_time"] = timeline
    _event(record)
    result = dict(state, f_stop=f_stop)
    if motion_request is not None:result['_exposure_motion_request'] = motion_request
    if event is not None and flash['enabled']:
        if not isinstance(event.get('flash_metering'), dict):
            raise ValueError('Missing recorded preflash measurement')
        result['_flash_meter_replay'] = deepcopy(event['flash_metering'])
    return result


def finalize_manual_meter(scene, capture_state, meter_reading):
    """Read the final raw frame in M for its meter display, without an actuator."""
    if capture_state['mode']!='M' or _replay is not None:return capture_state
    reading=meter_reading()
    if reading is None: return capture_state
    state=resolve_scene(scene,meter_ev100=reading['ev100'])
    if 'meter_reference' in reading: state['meter_reference'] = deepcopy(reading['meter_reference'])
    state['meter_provenance']='measured_final_frame'
    write_state(scene,state)
    if _events and _events[-1]['kind']=='capture':
        _events[-1]['state']=deepcopy(state)
        _events[-1]['manual_meter']=reading
        if _trace_path is not None:_trace_path.write_text(json.dumps(dict(version=2,events=_events),indent=2))
    return dict(state,f_stop=float(scene.camera.data.dof.aperture_fstop))


def flash_meter_boundary(capture_state, measure, validate):
    """Validate and reuse the preflash result recorded for this capture."""
    recorded=capture_state.pop('_flash_meter_replay',None)
    result=deepcopy(recorded) if recorded is not None else measure()
    validate(result)
    if _events and _events[-1]['kind']=='capture':
        _events[-1]['flash_metering']=deepcopy(result)
        if _trace_path is not None:_trace_path.write_text(json.dumps(dict(version=2,events=_events),indent=2))
    return result


def export_trace(path):
    """Export a private copy after execution without enabling per-event file writes."""
    path.write_text(json.dumps(dict(version=2, events=_events), allow_nan=False))


def finish_trace():
    if _replay is not None and _cursor != len(_replay):
        raise ValueError("Unused recorded exposure boundaries")
