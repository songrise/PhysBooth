# SPDX-License-Identifier: GPL-3.0-or-later
"""Temporary calibrated, actor-free views. The session restores a private snapshot."""

import math
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

from .camera_calibration import effective_intrinsics
from .render_state import render_capture


def prepare(session, count, uv):
    if type(count) is not int or not 1 <= count <= 3:
        raise ValueError("Invalid staging view count")
    actor = session.manager.actor
    if actor.kind in ("genesis9", "mixamo"):
        # Validate the local rig and add-on before any external proposal requests.
        from .rokoko import _register
        from .realization import _source

        _register()
        _source(actor)
    scene = actor.scene
    camera = scene.camera
    marker = actor._support(uv) if uv is not None else None
    if marker is not None:
        focus = marker + Vector((0, 0, 0.9))
    elif actor.placed:
        focus = actor.rig.matrix_world @ actor.joints["pelvis"].head
    else:
        # A virtual pivot for auxiliary views, independent of the hidden
        # rig origin. It does not set or constrain the recovered placement.
        world = camera.matrix_world
        focus = world.translation - world.col[2].xyz.normalized() * 3.0
    for obj in actor.mount.children_recursive:
        obj.hide_render = True
    original = camera.matrix_world.copy()
    views = []
    for i, angle in enumerate((0, 18, -18)[:count]):
        camera.matrix_world = (
            Matrix.Translation(focus)
            @ Matrix.Rotation(math.radians(angle), 4, "Z")
            @ Matrix.Translation(-focus)
            @ original
        )
        bpy.context.view_layer.update()
        matrix = camera.matrix_world.copy()
        point = None
        if marker is not None:
            u, v, z = world_to_camera_view(scene, camera, marker)
            if z <= 0 or not 0 <= u <= 1 or not 0 <= v <= 1:
                raise ValueError("Support point outside staging view")
            point = [u, v]
        intr = effective_intrinsics(camera.data, scene)
        intr.update(
            image_width=scene.render.resolution_x,
            image_height=scene.render.resolution_y,
        )
        extr = dict(
            location=list(matrix.translation),
            rotation_euler_deg=[math.degrees(a) for a in matrix.to_euler("XYZ")],
        )
        render_capture(
            session.manager.scene_manager,
            str(session.folder / f"stage_{i}.png"),
            name=session.config["preview_preset"],
            samples=session.config["samples"],
        )
        views.append(dict(camera=dict(intrinsics=intr, extrinsics=extr), marker=point))
    return views
