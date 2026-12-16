"""Blender RGB adapter: optional shutter-linked motion, sensor response and sRGB output.

Raw EXRs and metering bypass this adapter. Private nodes and images live only
in the worker and are discarded before user checkpoints.
"""
from physbooth.profiling import span as _timed
import json
from pathlib import Path
import tempfile
import time

from .camera_optics import meter_rgb
from physbooth._engine.camera_motion import motion_settings, scene_time, shutter_frames

import bpy
from .render_buffers import read_pixels
import numpy as np

from physbooth._engine.camera_sensor import capture_settings, sensor_capture, scene_capture_settings

SETTINGS_KEY = "a3pose_camera_capture_v1"


def configure_current_scene(settings=None):
    bpy.context.scene[SETTINGS_KEY] = json.dumps(capture_settings(settings), sort_keys=True)
    from physbooth._engine.camera_aperture import apply_camera_optics
    scene = bpy.context.scene
    if scene.camera is not None:
        apply_camera_optics(scene.camera.data, capture_settings(settings))


def _linear_pixels(manager, output, temporary, name, *, motion_blur=False):
    """Read exactly one unclipped render, with independent names for prepass/final."""
    output.file_slots[0].path = name + '_'
    if motion_blur:
        manager._render_with_context(write_still=False, motion_blur=True)
    else:
        manager._render_with_context(write_still=False)
    files = list(Path(temporary).glob(name + '_*.exr'))
    if len(files) != 1:
        raise RuntimeError("Camera capture requires exactly one fresh linear EXR")
    pixels = read_pixels(manager.buffers.load("linear", files[0]))
    if pixels.shape[2] != 4:
        raise RuntimeError("Expected an RGBA sensor pass")
    return pixels


@_timed("meter.prepass")
def _motion_meter(manager, output, temporary, method, cache=None, uv_point=None):
    """Fresh bounded instantaneous meter; its caller owns the exposure trace."""
    from physbooth._engine.camera_metering import evaluate_auto_exposure
    scene = manager.scene
    render = scene.render
    old = {key: getattr(render, key) for key in
           ('resolution_x', 'resolution_y', 'resolution_percentage')}
    quality = {key: getattr(scene.cycles, key) for key in
               ('samples', 'use_denoising', 'use_adaptive_sampling')}
    try:
        width = max(1, round(render.resolution_x * render.resolution_percentage / 100))
        height = max(1, round(render.resolution_y * render.resolution_percentage / 100))
        scale = min(1., 320 / width)
        render.resolution_x = max(1, round(width * scale))
        render.resolution_y = max(1, round(height * scale))
        render.resolution_percentage = 100
        scene.cycles.samples = 8
        scene.cycles.use_denoising = False
        scene.cycles.use_adaptive_sampling = False
        pixels = _linear_pixels(manager, output, temporary, 'meter')
        if cache is not None:
            from physbooth._engine.flash_metering import stationary_signature
            cache.update(pixels=pixels,signature=stationary_signature(scene))
        return evaluate_auto_exposure(meter_rgb(scene, pixels), method, uv_point)
    finally:
        for key, value in old.items():
            setattr(render, key, value)
        for key, value in quality.items():
            setattr(scene.cycles, key, value)


def _manual_meter_selection(scene, settings):
    from physbooth._engine.camera_exposure import read_state
    from physbooth._engine.camera_meter_target import camera_meter_selection
    state = read_state(scene)
    if state.get('ae_lock_enabled') and (state.get('meter_reference') or {}).get('origin') == 'explicit':
        return camera_meter_selection(scene, state, settings)
    method = settings['auto_exposure_metering']
    return dict(method='spot' if method == 'center' else method, available=True,
                uv_point=[.5, .5] if method == 'center' else None, reason='configured_meter')


@_timed("meter.manual")
def _manual_meter_reading(scene, pixels, settings):
    from physbooth._engine.camera_metering import evaluate_auto_exposure
    from physbooth._engine.camera_exposure import read_state
    from physbooth._engine.camera_meter_target import make_reference
    selection = _manual_meter_selection(scene, settings)
    if not selection['available']: return None
    reading = evaluate_auto_exposure(meter_rgb(scene, pixels), selection['method'], selection.get('uv_point'))
    state = read_state(scene)
    explicit = state.get('ae_lock_enabled') and (state.get('meter_reference') or {}).get('origin') == 'explicit'
    reading['meter_reference'] = state['meter_reference'] if explicit else make_reference(scene, selection['method'], selection.get('uv_point'))
    return reading


def render_sensor_image(manager, filepath):
    """Preserve the caller's current render dimensions/quality and exposure.

The sensor reads the ungraded Render Layers image. Camera output owns its fixed
global ISP curve, so optional scene compositor grading/AgX cannot restore HDR.
Compositor nodes are kept intact for disabled-camera captures and diagnostics.
"""
    scene = manager.scene
    settings = scene_capture_settings(scene)
    from physbooth._engine.camera_aperture import apply_scene_aperture
    apply_scene_aperture(scene)
    from physbooth._engine.camera_exposure import capture_boundary, STATE_KEY, LOCK_KEY, read_state
    from physbooth._engine.camera_metering import evaluate_auto_exposure
    capture_state = None
    saved_properties = [(owner, key, owner.get(key)) for owner, keys in
                        ((scene, (STATE_KEY, LOCK_KEY)), (scene.camera.data, (STATE_KEY,)))
                        for key in keys]
    original_aperture = scene.camera.data.dof.aperture_fstop
    from physbooth._engine import camera_exposure_motion as exposure_motion
    explicit_motion = (settings['exposure_model']=='physical' and exposure_motion.effective(exposure_motion.read_state(scene)))
    if explicit_motion:
        exposure_motion.validate_path(exposure_motion.read_state(scene),scene.camera.data.lens,settings)
        if scene.render.engine != 'CYCLES':raise ValueError('Exposure motion requires Cycles')
    motion_diagnostics = None
    motion_request = None
    from physbooth._engine.camera_flash import describe as describe_flash, shared_flash
    flash_state = describe_flash(scene)
    pre_resolve = settings["exposure_model"] == "physical" and (flash_state['enabled'] or explicit_motion or settings["motion_blur"] or read_state(scene)["mode"] in {"S","M"})
    completed = False
    started = time.monotonic()
    motion = settings["motion_blur"]
    flash_pixels = None
    flash_meter = None
    effective_flash = None
    ambient_meter_cache = {}
    flash_diagnostics = dict(**flash_state, fired=False, render_count=0)
    if flash_state['enabled'] and scene.render.engine != 'CYCLES':
        raise ValueError('Camera flash requires the Cycles render engine')
    if motion and scene.render.engine != "CYCLES":
        raise ValueError("Physical motion blur requires the Cycles render engine")
    timing = dict(metering_prepass_count=0, metering_seconds=0., render_count=0, render_seconds=0.)
    view = scene.view_settings
    old_view = {key: getattr(view, key) for key in ("view_transform", "look", "exposure", "gamma", "use_curve_mapping")}
    old_display = scene.display_settings.display_device
    old_flags = dict(use_compositing=scene.render.use_compositing,
                     use_sequencer=scene.render.use_sequencer,
                     use_file_extension=scene.render.use_file_extension)
    shared_profile = settings["flash"] if flash_state["enabled"] and not explicit_motion else None
    with (tempfile.TemporaryDirectory(prefix="a3pose_sensor_") as temporary,
          motion_settings(scene), manager.buffers.capture_nodes(temporary) as (layer, output),
          shared_flash(manager.buffers, shared_profile)):
        try:
            scene.render.use_compositing = True
            scene.render.use_sequencer = False
            # Private EXR lookup and the returned capture path require suffixes.
            scene.render.use_file_extension = True
            if pre_resolve:
                def meter_reading():
                    before = time.monotonic()
                    method, uv = settings['auto_exposure_metering'], None
                    if read_state(scene)['mode'] == 'M':
                        selection = _manual_meter_selection(scene, settings)
                        if not selection['available']: return None
                        method, uv = selection['method'], selection.get('uv_point')
                    reading = _motion_meter(manager, output, temporary, method,
                        cache=ambient_meter_cache if flash_state['enabled'] else None, uv_point=uv)
                    if read_state(scene)['mode'] == 'M':
                        from physbooth._engine.camera_meter_target import make_reference
                        current = read_state(scene).get('meter_reference')
                        reading['meter_reference'] = current if current and current.get('origin') == 'explicit' and read_state(scene)['ae_lock_enabled'] else make_reference(scene, method, uv)
                    timing['metering_prepass_count'] += 1
                    timing['metering_seconds'] += time.monotonic() - before
                    return reading
                # Resolve before rendering. Replayed/AEL captures never invoke the callback.
                capture_state = capture_boundary(scene, meter_reading=meter_reading)
                motion_request = capture_state.pop('_exposure_motion_request',None)
                if explicit_motion and capture_state['mode']=='M':
                    from physbooth._engine.camera_exposure import finalize_manual_meter
                    capture_state = finalize_manual_meter(scene,capture_state,meter_reading)
            if flash_state['enabled']:
                from physbooth._engine.flash_metering import (measure_preflash, effective_flash as resolve_flash,
                    capture_signature, validate_receipt)
                from physbooth._engine.camera_exposure import flash_meter_boundary
                signature = capture_signature(scene,capture_state,settings,flash_state)
                preflash_replayed = '_flash_meter_replay' in capture_state
                flash_meter = flash_meter_boundary(capture_state,
                    lambda: measure_preflash(manager,layer,output,temporary,settings=settings,
                        state=capture_state,saved_flash=flash_state,ambient_cache=ambient_meter_cache),
                    lambda receipt: validate_receipt(receipt,signature))
                level = flash_meter['effective_output_level']
                effective_flash = resolve_flash(flash_state,settings['flash'],level)
                flash_diagnostics = dict(effective_flash,fired=False,render_count=0)
            before = time.monotonic()
            if explicit_motion:
                pixels, flash_pixels, flash_diagnostics, motion_diagnostics = exposure_motion.render_exposure(
                    manager, layer, output, temporary, request=motion_request, settings=settings, effective_flash=effective_flash)
            elif motion:
                with motion_settings(scene, seconds=capture_state['shutter_seconds']):
                    pixels = _linear_pixels(manager, output, temporary, 'sensor', motion_blur=True)
            else:
                pixels = _linear_pixels(manager, output, temporary, 'sensor')
            timing['render_count'] += motion_diagnostics['render_count'] if explicit_motion else 1
            timing['render_seconds'] = time.monotonic() - before
            height, width = pixels.shape[:2]
            if settings["exposure_model"] == "physical" and not pre_resolve:
                capture_state = capture_boundary(scene, meter_reading=lambda: evaluate_auto_exposure(
                    meter_rgb(scene, pixels), settings["auto_exposure_metering"]))
            if not explicit_motion and capture_state is not None and capture_state['mode']=='M':
                from physbooth._engine.camera_exposure import finalize_manual_meter
                capture_state=finalize_manual_meter(scene,capture_state,
                    lambda:_manual_meter_reading(scene,pixels,settings))
            if flash_state['enabled'] and not explicit_motion:
                from physbooth._engine.camera_flash import render_flash_frame
                before = time.monotonic()
                flash_pixels, flash_diagnostics = render_flash_frame(manager, layer, output, temporary,
                    settings=settings, capture_state=capture_state, effective_flash=effective_flash)
                timing['render_count'] += 1
                flash_diagnostics['render_seconds'] = time.monotonic()-before
                timing['render_seconds'] += flash_diagnostics['render_seconds']
            # The lens PSF spans rows, even when ISP and handheld shake are off.
            # The sensor readout itself still processes bounded strips.
            from physbooth._engine.camera_handheld import optical_state
            sensor_state = dict(capture_state or {}, **optical_state(scene.camera.data, scene, width))
            frame = pixels[::-1]
            alpha = frame[..., 3:4]
            rgb = np.divide(frame[..., :3], alpha, out=np.zeros_like(frame[..., :3]), where=alpha > 1e-8)
            captured, diagnostics = sensor_capture(
                rgb, exposure_ev=old_view["exposure"], settings=settings, capture_state=sensor_state,
                flash_rgb=flash_pixels[::-1] if flash_pixels is not None else None,
                flash_time_window=flash_diagnostics.get("handheld_time_window"))
            frame[..., :3] = captured * alpha
            diagnostics["simulation"] = dict(
                sensor=settings["sensor"], noise=settings["noise"], isp=settings["isp"]["enabled"],
                handheld_blur=settings["handheld_blur"], motion_blur=settings["motion_blur"],
            )
            diagnostics['camera_flash'] = flash_diagnostics
            if flash_state['enabled']:
                diagnostics['flash_metering'] = flash_meter
                diagnostics['exposure_preflash'] = dict(
                    render_count=0 if preflash_replayed else flash_meter['render_count'],
                    render_seconds=0. if preflash_replayed else flash_meter['render_seconds'],
                    replayed=preflash_replayed,
                )
            if motion_diagnostics is not None:diagnostics['exposure_motion'] = motion_diagnostics
            if capture_state is not None:
                diagnostics["capture_state"] = capture_state
                diagnostics["exposure_preparation"] = dict(mode=capture_state["mode"], **timing)
            if motion:
                timeline = scene_time(scene)
                duration = shutter_frames(capture_state['shutter_seconds'], timeline['fps'], timeline['fps_base'])
                center = timeline['frame'] + timeline['subframe']
                diagnostics['motion_blur'] = dict(enabled=True, scene_time=timeline,
                    shutter_seconds=capture_state['shutter_seconds'], shutter_frames=duration,
                    shutter_position='CENTER', shutter_curve='uniform',
                    interval_frames=[center-duration/2, center+duration/2], **timing)
            result = manager.buffers.display(width, height)
            result.pixels.foreach_set(pixels.reshape(-1))
            result.update()
            if old_display != "sRGB":
                scene.display_settings.display_device = "sRGB"
            view.view_transform = "Standard"
            view.look = "None"
            view.exposure = 0.
            view.gamma = 1.
            view.use_curve_mapping = False
            result.save_render(str(filepath), scene=scene)
            completed = True
            if motion:
                diagnostics["motion_blur"]["capture_seconds"] = time.monotonic() - started
            return diagnostics
        finally:
            if not completed:
                scene.camera.data.dof.aperture_fstop = original_aperture
                for owner, key, value in saved_properties:
                    if value is None:
                        if key in owner:
                            del owner[key]
                    else:
                        owner[key] = value
            elif capture_state is not None:
                from physbooth._engine.camera_exposure import exposure_ev
                old_view["exposure"] = exposure_ev(capture_state["shutter_seconds"], capture_state["f_stop"])
            scene.render.use_compositing = old_flags["use_compositing"]
            scene.render.use_sequencer = old_flags["use_sequencer"]
            scene.render.use_file_extension = old_flags["use_file_extension"]
            if scene.display_settings.display_device != old_display:
                scene.display_settings.display_device = old_display
            # Restore transform before its dependent look enumeration.
            for key, value in old_view.items():
                setattr(view, key, value)
