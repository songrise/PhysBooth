"""Optional static transfer through a host-installed Rokoko Blender add-on."""

import importlib.util
import os
from pathlib import Path
import shutil
import sys

import bpy
from mathutils import Matrix, Quaternion

from ..pose import BODY
from .realization import HANDS


def _register():
    package = "physbooth_rokoko"
    if hasattr(bpy.types.Scene, "rsl_retargeting_armature_source"):
        return
    default = (
        Path.home()
        / ".config/blender"
        / bpy.app.version_string.split()[0].rsplit(".", 1)[0]
        / "scripts/addons/rokoko-studio-live-blender-master"
    )
    addon = Path(os.environ.get("PHYSBOOTH_ROKOKO_ADDON", default))
    if not (addon / "__init__.py").is_file():
        raise RuntimeError("Set PHYSBOOTH_ROKOKO_ADDON to the installed add-on")
    # Isolate the add-on's library manager and its saved bone lists. Never copy
    # credentials, run the installer or register any login or streaming services.
    dest = Path.cwd() / package
    dest.mkdir(exist_ok=True)
    for group in ("", "core", "core/auto_detect_lists", "operators", "panels"):
        (dest / group).mkdir(exist_ok=True)
        for file in (addon / group).glob("*.py"):
            shutil.copyfile(file, dest / group / file.name)
    (dest / "resources/custom_bones").mkdir(parents=True, exist_ok=True)
    tag = f"python{sys.version_info.major}{sys.version_info.minor}"
    sys.path.insert(0, str(addon / "Rokoko Libraries" / tag))
    spec = importlib.util.spec_from_file_location(package, dest / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[package] = module
    spec.loader.exec_module(module)
    item = module.panels.retargeting.BoneListItem
    bpy.utils.register_class(item)
    bpy.utils.register_class(module.operators.retargeting.RetargetAnimation)
    scene = bpy.types.Scene
    scene.rsl_retargeting_armature_source = bpy.props.PointerProperty(
        type=bpy.types.Object
    )
    scene.rsl_retargeting_armature_target = bpy.props.PointerProperty(
        type=bpy.types.Object
    )
    scene.rsl_retargeting_bone_list = bpy.props.CollectionProperty(type=item)
    scene.rsl_retargeting_auto_scaling = bpy.props.BoolProperty(default=False)
    scene.rsl_retargeting_use_pose = bpy.props.StringProperty(default="REST")
    module.core.detection_manager.load_detection_lists()


def _copy(rig):
    arm = rig.copy()
    arm.data = rig.data.copy()
    arm.parent = None
    arm.matrix_world = Matrix.Identity(4)
    arm.animation_data_clear()
    bpy.context.scene.collection.objects.link(arm)
    arm.hide_viewport = False
    arm.hide_select = False
    arm.hide_set(False)
    return arm


def transfer(source, target, joints):
    """Bake only copies. Keep the real character's data, modifiers and rig."""
    _register()
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    frame, subframe = scene.frame_current, scene.frame_subframe
    auto = scene.tool_settings.use_keyframe_insert_auto
    active = layer.objects.active
    selected = list(bpy.context.selected_objects)
    actions = set(bpy.data.actions)
    rigs = set(bpy.data.armatures)
    src, dst = _copy(source), _copy(target)
    keys = ("pelvis", *BODY, *HANDS)
    try:
        if target.get("pb_kind") == "mixamo":
            # _copy strips object transforms. Bake the FBX axis conversion and
            # centimetre scale into the scratch rest rig, excluding placement.
            dst.data.transform(target.matrix_local.to_3x3().to_4x4())
            layer.update()
        for key in keys:
            bone = src.pose.bones[key]
            q = bone.matrix_basis.to_quaternion()
            bone.rotation_mode = "QUATERNION"
            for f, rot in ((0, Quaternion()), (1, q)):
                bone.rotation_quaternion = rot
                bone.keyframe_insert(data_path="rotation_quaternion", frame=f)
            dst.pose.bones[joints[key].name].matrix_basis = Matrix.Identity(4)
        scene.frame_set(0)
        scene.rsl_retargeting_armature_source = src
        scene.rsl_retargeting_armature_target = dst
        mapping = scene.rsl_retargeting_bone_list
        mapping.clear()
        for key in keys:
            item = mapping.add()
            item.bone_name_source = key
            item.bone_name_target = joints[key].name
        layer.objects.active = src
        if "FINISHED" not in bpy.ops.rsl.retarget_animation():
            raise RuntimeError("Rokoko failed to transfer pose")
        scene.frame_set(1)
        for key in keys:
            bone = joints[key]
            bone.rotation_mode = "QUATERNION"
            bone.rotation_quaternion = dst.pose.bones[
                bone.name
            ].matrix_basis.to_quaternion()
    finally:
        scene.rsl_retargeting_bone_list.clear()
        scene.rsl_retargeting_armature_source = None
        scene.rsl_retargeting_armature_target = None
        scene.frame_set(frame, subframe=subframe)
        scene.tool_settings.use_keyframe_insert_auto = auto
        for obj in (src, dst):
            bpy.data.objects.remove(obj, do_unlink=True)
        for rig in set(bpy.data.armatures) - rigs:
            if not rig.users:
                bpy.data.armatures.remove(rig)
        for action in set(bpy.data.actions) - actions:
            if not action.users:
                bpy.data.actions.remove(action)
        layer.objects.active = active
        for obj in selected:
            obj.select_set(True)
    layer.update()
    point = source.matrix_world @ source.pose.bones["pelvis"].head
    delta = point - target.matrix_world @ joints["pelvis"].head
    target.location += target.parent.matrix_world.to_3x3().inverted() @ delta
    layer.update()
