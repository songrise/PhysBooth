# SPDX-License-Identifier: GPL-3.0-or-later
"""Scoped Blender render settings. No asset traversal or session-owned buffers.

Each scope snapshots live values on entry, including values set by enclosing
scopes. The table order is the restore order, independent of argument order.
Only scalar RNA properties belong here. Time and shutter curves need explicit
handling because Blender evaluates the scene or recomputes curve handles.
"""

from contextlib import contextmanager
import logging
from operator import attrgetter

from ..rendering import PRESETS

ENGINE = "engine"
OUTPUT = "output"
FRAME = "frame"
QUALITY = "quality"
DENOISING = "denoising"
DISPLAY = "display"
PIPELINE = "pipeline"
MOTION = "motion"
TIMELINE = "timeline"
BLUR = "blur"

# Changing the engine, file format or display transform may reset dependent
# values even if the caller did not assign those fields directly.
_GROUPS = {
    ENGINE: {
        "render": "engine use_simplify simplify_subdivision_render",
        "cycles": "device blur_glossy caustics_reflective caustics_refractive "
        "use_fast_gi max_bounces diffuse_bounces sample_clamp_direct sample_clamp_indirect",
        "eevee": "use_ssr use_ssao",
        "display.shading": "color_type light",
    },
    QUALITY: {
        "cycles": "samples seed time_limit use_adaptive_sampling",
        "eevee": "taa_render_samples",
    },
    DENOISING: {
        "cycles": "use_denoising denoiser preview_denoiser denoising_use_gpu preview_denoising_use_gpu",
        "render": "compositor_denoise_device",
    },
    FRAME: {
        "render": "resolution_x resolution_y resolution_percentage use_border use_crop_to_border "
        "border_min_x border_max_x border_min_y border_max_y",
    },
    OUTPUT: {
        "render": "filepath film_transparent use_file_extension",
        "render.image_settings": "file_format color_mode color_depth exr_codec",
    },
    PIPELINE: {"render": "use_compositing use_sequencer"},
    DISPLAY: {
        "display_settings": "display_device",
        "view_settings": "view_transform look exposure gamma use_curve_mapping",
    },
    BLUR: {"render": "use_motion_blur motion_blur_shutter motion_blur_position"},
}
_FIELDS = {
    group: [(path, attrgetter(path), fields.split()) for path, fields in owners.items()]
    for group, owners in _GROUPS.items()
}


class RenderStateError(RuntimeError):
    """The worker cannot safely process another request after failed cleanup."""


def set_if_changed(owner, field, value):
    # Even assigning an unchanged camera can invalidate the Cycles BVH.
    if getattr(owner, field) != value:
        setattr(owner, field, value)


class RenderStateGuard:
    """Restore only the selected groups, even on a partial setup failure.

    Use the narrowest scope that owns the writes. The guard never snapshots
    scene geometry, compositor nodes, buffer ownership or camera AE properties.
    """

    def __init__(self, scene, *groups):
        self.scene = scene
        self._stack = []
        self.groups = set(groups)
        unknown = self.groups.difference(_FIELDS, {TIMELINE, MOTION})
        if unknown or not groups:
            raise ValueError(f"Invalid render state groups: {groups}")
        if MOTION in self.groups:
            self.groups.update((TIMELINE, BLUR))

    def __enter__(self):
        scene = self.scene
        saved = []
        timeline = None
        points = []
        for group, owners in _FIELDS.items():
            if group not in self.groups:
                continue
            for path, resolve, fields in owners:
                try:
                    owner = resolve(scene)
                except AttributeError:
                    continue  # Engine-specific options vary with Blender builds.
                for field in fields:
                    value = getattr(owner, field, None)
                    if value is not None:
                        saved.append((path, owner, field, value))
        if TIMELINE in self.groups:
            timeline = scene.frame_current, scene.frame_subframe, scene.camera
        if MOTION in self.groups:
            mapping = scene.render.motion_blur_shutter_curve
            mapping.initialize()
            points = [
                (p, tuple(p.location), p.handle_type)
                for curve in mapping.curves
                for p in curve.points
            ]
        self._stack.append((saved, timeline, points))
        return self

    def __exit__(self, exc_type, exc, tb):
        scene = self.scene
        saved, timeline, points = self._stack.pop()
        failures = []

        def restore(path, operation, *args, **kwargs):
            try:
                operation(*args, **kwargs)
            except Exception as error:
                failures.append((path, error))
                logging.getLogger(__name__).exception("Unable to restore %s", path)

        if timeline is not None:
            frame, subframe, camera = timeline
            if (
                scene.frame_current != frame
                or abs(scene.frame_subframe - subframe) > 1e-7
            ):
                restore("scene.frame", scene.frame_set, frame, subframe=subframe)
            # A frame marker can switch cameras during frame_set.
            restore("scene.camera", set_if_changed, scene, "camera", camera)
        if points:
            for i, (point, location, handle) in enumerate(points):
                restore(f"shutter[{i}].location", _restore_location, point, location)
                restore(
                    f"shutter[{i}].handle_type",
                    set_if_changed,
                    point,
                    "handle_type",
                    handle,
                )
            restore("shutter.update", scene.render.motion_blur_shutter_curve.update)
        for path, owner, field, value in saved:
            restore(f"{path}.{field}", set_if_changed, owner, field, value)
        if failures:
            fields = ", ".join(path for path, _ in failures)
            raise RenderStateError(f"Failed to restore {fields}") from failures[0][1]


def _restore_location(point, location):
    if tuple(point.location) != location:
        point.location = location


@contextmanager
def probe_quality(scene):
    """Stationary preview shared by the motion meter and TTL preflash."""
    with RenderStateGuard(scene, FRAME, QUALITY, DENOISING, BLUR):
        render = scene.render
        width = max(1, round(render.resolution_x * render.resolution_percentage / 100))
        height = max(1, round(render.resolution_y * render.resolution_percentage / 100))
        scale = min(1.0, 320 / width)
        set_if_changed(render, "resolution_x", max(1, round(width * scale)))
        set_if_changed(render, "resolution_y", max(1, round(height * scale)))
        set_if_changed(render, "resolution_percentage", 100)
        set_if_changed(render, "use_motion_blur", False)
        set_if_changed(scene.cycles, "samples", 8)
        set_if_changed(scene.cycles, "use_denoising", False)
        set_if_changed(scene.cycles, "use_adaptive_sampling", False)
        yield


def render_capture(manager, path, *, name, samples):
    """Apply the draft time limit only while rendering this capture."""
    preset = PRESETS[name]
    if preset is not None:
        return manager.render_image(path, preset=preset, samples=samples)

    with RenderStateGuard(manager.scene, QUALITY):
        set_if_changed(manager.scene.cycles, "time_limit", 10.0)
        return manager.render_image(path, samples=samples)
