"""Native time integration around RGB capture; no sensor gain is applied here."""
from contextlib import contextmanager
import math


def scene_time(scene):
    return dict(frame=int(scene.frame_current), subframe=float(scene.frame_subframe),
                fps=int(scene.render.fps), fps_base=float(scene.render.fps_base))


def shutter_frames(seconds, fps, fps_base=1.):
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or
           not math.isfinite(x) or x <= 0 for x in (seconds, fps, fps_base)):
        raise ValueError("Shutter duration and animation frame rate must be positive and finite")
    return seconds * fps / fps_base


def validate_scene_time(recorded, scene):
    current = scene_time(scene)
    if set(recorded) != set(current) or any(
            not isinstance(recorded[k], (int, float)) or isinstance(recorded[k], bool)
            or not math.isfinite(recorded[k]) or abs(recorded[k] - current[k]) > 1e-6
            for k in current):
        raise ValueError("Replay scene time/frame rate mismatch")


@contextmanager
def motion_settings(scene, *, seconds=None):
    """Temporarily disable blur, or use a centered uniform physical shutter.

    Preserve an authored shutter curve, scene time and unrelated render settings.
    No object visibility or animation data is changed.
    """
    render = scene.render
    time = scene_time(scene)
    old = (render.use_motion_blur, render.motion_blur_shutter, render.motion_blur_position)
    points = []
    try:
        render.use_motion_blur = seconds is not None
        if seconds is not None:
            if render.engine != 'CYCLES':
                raise ValueError('Physical motion blur requires the Cycles render engine')
            render.motion_blur_shutter = shutter_frames(seconds, render.fps, render.fps_base)
            render.motion_blur_position = 'CENTER'
            mapping = render.motion_blur_shutter_curve
            mapping.initialize()
            for curve in mapping.curves:
                for point in curve.points:
                    points.append((point, tuple(point.location), point.handle_type))
                    point.location[1] = 1.
                    point.handle_type = 'VECTOR'
            mapping.update()
        yield
    finally:
        for point, location, handle_type in points:
            point.location = location
            point.handle_type = handle_type
        if points:
            render.motion_blur_shutter_curve.update()
        render.use_motion_blur, render.motion_blur_shutter, render.motion_blur_position = old
        if scene.frame_current != time['frame'] or abs(scene.frame_subframe-time['subframe']) > 1e-7:
            scene.frame_set(time['frame'], subframe=time['subframe'])
