"""Apply a canonical, already lifted pose without any proposal/model service."""

import json
import math
import os
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion, Vector

from ..profiling import span
from ..pose import SMPLXPose, BODY, FINGERS
from ..protocol import SUPPORT_MODES
from .actor import _import_rig
from .support_contact import place

HANDS = tuple(side + finger for side in ("left_", "right_") for finger in FINGERS)
JOINTS = ("pelvis", *BODY, "jaw", "left_eye_smplhf", "right_eye_smplhf", *HANDS)


def _source(actor):
    if actor.kind == "smplx":
        return actor.rig
    proxy = next((o for o in actor.owner.objects if o.get("pb_proxy")), None)
    if proxy is None:
        proxy = _import_rig(actor.owner, {"actor": "smplx"})
        del proxy["pb_kind"]
        proxy["pb_proxy"] = True
        proxy.parent = actor.mount
        for obj in [proxy, *proxy.children_recursive]:
            obj.hide_render = True
    return proxy


def _shape(rig, pose):
    mesh = next(o for o in rig.children if o.type == "MESH")
    keys = mesh.data.shape_keys.key_blocks
    changed = False
    for prefix, values in (("Shape", pose.betas), ("Exp", pose.expression)):
        for i, value in enumerate(values):
            key = keys[f"{prefix}{i:03d}"]
            if prefix == "Shape" and key.value != value:
                changed = True
            key.value = value
    if not changed:
        return
    path = (
        Path(os.environ["PHYSBOOTH_SMPLX_DATA"])
        / "smplx_betas_to_joints_neutral_300.json"
    )
    data = json.loads(path.read_text())
    betas = np.asarray([k.value for k in keys if k.name.startswith("Shape")])
    positions = np.asarray(data["betasJ_regr"]) @ betas + data["template_J"]
    layer = bpy.context.view_layer
    current = layer.objects.active
    layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        for name, (x, y, z) in zip(JOINTS, positions, strict=True):
            bone = rig.data.edit_bones[name]
            bone.translate(Vector((x, -z, y)) - bone.head)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
        layer.objects.active = current


def _pelvis(rig):
    bpy.context.view_layer.update()
    return rig.matrix_world @ rig.pose.bones["pelvis"].head


@span("actor.realize")
def realize(actor, payload):
    if set(payload) - {"smplx", "target_uv", "support"}:
        raise ValueError("A canonical pose cannot be mixed with local joint controls")
    if payload.get("support", "auto") not in SUPPORT_MODES:
        raise ValueError("Unknown support mode")
    pose = SMPLXPose(**payload["smplx"])
    options = actor.correction
    anchor = actor._support(payload["target_uv"]) if "target_uv" in payload else None
    bpy.context.view_layer.update()
    previous = actor.rig.matrix_world @ actor.joints["pelvis"].head
    rig = _source(actor)
    actor.mount.rotation_euler = (0, 0, 0)
    _shape(rig, pose)
    # Blender's SMPL-X rest bones use the +90 degree X basis.
    basis = Quaternion((1, 0, 0), math.pi / 2)
    rotations = (
        pose.global_orient,
        *pose.body_pose,
        pose.jaw_pose,
        pose.left_eye_pose,
        pose.right_eye_pose,
        *pose.left_hand_pose,
        *pose.right_hand_pose,
    )
    for name, rv in zip(JOINTS, rotations, strict=True):
        bone = rig.pose.bones[name]
        bone.rotation_mode = "QUATERNION"
        q = Quaternion(Vector(rv))
        bone.rotation_quaternion = (
            basis.inverted() @ q @ basis if name == "pelvis" else q
        )

    if options["anatomical"]:
        with span("actor.anatomical_correction"):
            from .utils.anatomical import GeometricElbowResolver

            bpy.context.view_layer.update()
            GeometricElbowResolver().resolve(rig)
    actor.mount["pb_body_orientation"] = list(pose.global_orient)
    target = Vector(pose.translation) if pose.translation is not None else previous
    actor.mount.location += target - _pelvis(rig)
    bpy.context.view_layer.update()
    contacts, seated = place(actor, rig, target, anchor, payload.get("support", "auto"))
    results = {}
    if options["collision"]:
        with span("actor.collision_resolution"):
            from .utils.collision_solver import CollisionSolver

            meshes = actor.collision_meshes(rig)
            if meshes:
                results = CollisionSolver(rig).resolve(
                    scene_meshes=meshes, seated=seated
                )
    elif seated:
        seated.fit(lambda side: {})
    if seated:
        seated.verify(results)
    if actor.kind != "smplx":
        with span("actor.retargeting"):
            from .rokoko import transfer

            transfer(rig, actor.rig, actor.joints)
            if (
                actor.kind == "mixamo"
                and contacts["mode"] == "standing"
                and contacts["status"] == "fitted"
            ):
                # The Bot's leg length differs from the canonical source. Move
                # only the visible rig, keeping the fitted proxy on its support.
                shift = actor.mount["support_z"] - actor._lowest_z()
                actor.rig.location.z += shift
                contacts["retarget_offset_mm"] = round(shift * 1000, 3)
    bpy.context.view_layer.update()
    return {"applied": True, "contact": contacts}
