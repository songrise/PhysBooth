# SPDX-License-Identifier: GPL-3.0-or-later
"""Private, offline Blender entry point for the PhysBooth setup command."""

import math
import os
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

sys.dont_write_bytecode = True
# Prefer Blender's bundled native modules over the host wheel's Python ABI.
sys.path.append(str(Path(__file__).resolve().parents[2]))
from physbooth._engine.actor import _blue_ybot  # noqa: E402
from physbooth._engine.manager import Manager  # noqa: E402
from physbooth._engine.rig_profiles import MIXAMO_BONES, rig_kind  # noqa: E402


def _parts(bot, objects, rig):
    prefix = {"XBot": "Beta", "YBot": "Alpha"}[bot]
    parts = {o.name.split(".")[0]: o for o in objects if o.type == "MESH"}
    names = [prefix + "_Surface", prefix + "_Joints"]
    if not all(n in parts for n in names):
        raise ValueError(
            f"Expected the {bot} body and joints. Download {bot[0]} Bot with skin."
        )
    for name in names:
        obj = parts[name]
        if not (
            obj.data.polygons
            and obj.vertex_groups
            and not obj.hide_render
            and any(m.type == "ARMATURE" and m.object == rig for m in obj.modifiers)
        ):
            raise ValueError(f"Missing visible, skinned geometry on {name}")
    return [parts[n] for n in names]


def convert(bot, path, source):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    result = bpy.ops.import_scene.fbx(
        filepath=source,
        use_anim=False,
        use_custom_props=False,
        use_image_search=False,
        automatic_bone_orientation=False,
        global_scale=1.0,
    )
    objects = list(bpy.context.scene.objects)
    rigs = [o for o in objects if o.type == "ARMATURE"]
    if "FINISHED" not in result or len(rigs) != 1 or rigs[0].parent:
        raise ValueError("Download one skinned Mixamo character as FBX Binary")
    rig = rigs[0]
    if rig_kind(rig) != "mixamo":
        missing = sorted(set(MIXAMO_BONES.values()) - set(rig.data.bones.keys()))
        raise ValueError(f"Missing required Mixamo joints: {', '.join(missing[:4])}")
    surface, joints = _parts(bot, objects, rig)
    for obj in objects:
        if obj not in (rig, surface, joints):
            raise ValueError(
                f"Unexpected object {obj.name}. Use the original Mixamo character FBX."
            )
        obj.animation_data_clear()
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    if bot == "YBot":
        _blue_ybot([surface, joints])
    else:
        for mat in joints.data.materials:
            if mat and mat.use_nodes:
                for node in mat.node_tree.nodes:
                    if node.type == "BSDF_PRINCIPLED":
                        node.inputs["Metallic"].default_value = 0.6
                        node.inputs["Roughness"].default_value = 0.2
    bpy.ops.file.pack_all()
    for img in bpy.data.images:
        if img.source == "FILE" and img.users and not img.packed_file:
            raise ValueError(f"Cannot pack {img.name}. Check the FBX texture files.")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=path, compress=True):
        raise RuntimeError("Could not save the converted character")


def verify(bot, path):
    # Append the saved asset through the same binding code used by reset().
    # Changes here are only in the disposable studio, never in the installed file.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    config = dict(
        actor=bot,
        actor_file=path,
        camera_name="MainCamera",
        equipment={"settings": {}},
        seed=0,
        width=128,
        device="cpu",
        correction=dict(anatomical=False, collision=False, contact=False),
    )
    actor = Manager(config, fresh=True).actor
    if actor.kind != "mixamo" or set(actor.joints) != set(MIXAMO_BONES):
        raise ValueError("Expected a complete Mixamo rig with 52 controllable joints")
    _parts(bot, actor.owner.objects, actor.rig)
    height = (actor.rig.matrix_world @ actor.joints["head"].head).z - actor._lowest_z()
    if not 1.2 < height < 2.1:
        raise ValueError(
            "Unexpected character scale or orientation. Use the original Mixamo FBX."
        )
    actor.set_pose({"joints": {"left_elbow": [30, 0, 0], "right_index1": [10, 0, 0]}})
    actor.scene.frame_set(12)
    for joint, degrees in (("left_elbow", 30), ("right_index1", 10)):
        if not math.isclose(
            actor.joints[joint].rotation_quaternion.angle,
            math.radians(degrees),
            abs_tol=1e-5,
        ):
            raise ValueError(f"Could not control {joint} on the saved rig")


if __name__ == "__main__":
    os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
    bot, path, *fbx = sys.argv[sys.argv.index("--") + 1 :]
    if fbx:
        convert(bot, path, fbx[0])
    verify(bot, path)
    print("PHYSBOOTH_BOT_OK", flush=True)
