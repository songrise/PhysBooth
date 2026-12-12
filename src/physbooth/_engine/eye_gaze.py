"""One-shot eye direction on a checkpoint-owned, frozen Genesis 9 actor."""

import math

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

from physbooth._engine.rig_profiles import rig_kind

EYE_NAMES = ("l_eye", "r_eye")
MAX_ANGLE_DEG = 30.0
MAX_ERROR_DEG = 1.0
ROTATION_CHANNELS = {
    "QUATERNION": "rotation_quaternion",
    "AXIS_ANGLE": "rotation_axis_angle",
}


def _owned_rig(collection, expected=None):
    objects = collection.objects
    rigs = [obj for obj in objects if obj.type == "ARMATURE" and rig_kind(obj) == "genesis9"]
    if len(rigs) != 1:
        return None, "no_unique_genesis9_rig"
    return rigs[0], ""


def _rotation_channel(bone):
    return ROTATION_CHANNELS.get(bone.rotation_mode, "rotation_euler")


def _supported_eyes(rig):
    eyes = [rig.pose.bones.get(name) for name in EYE_NAMES]
    if any(eye is None or eye.parent is None for eye in eyes):
        return None, "missing_eye_bones"
    animation = rig.animation_data
    eye_paths = tuple(eye.path_from_id() for eye in eyes)
    if (any(eye.constraints for eye in eyes) or not rig.is_editable
            or (animation and (animation.action or animation.nla_tracks or any(
                curve.data_path.startswith(eye_paths) for curve in animation.drivers)))):
        return None, "eyes_not_independently_posable"
    return eyes, ""


def _eligible_rig(collection, expected=None):
    rig, reason = _owned_rig(collection, expected)
    if rig is None:
        return None, None, reason
    if set(rig.users_collection) != {collection} or rig.hide_viewport or rig.hide_get():
        return None, None, "eye_rig_not_private_and_active"
    eyes, reason = _supported_eyes(rig)
    return rig, eyes, reason


def available(collection, expected=None):
    _, eyes, _ = _eligible_rig(collection, expected)
    return eyes is not None


def _direction(matrix):
    return (matrix.to_3x3() @ Vector((0, 1, 0))).normalized()


def _result(reason, measurements=(), *, applied=False):
    return {"eye_gaze": {"applied": applied, "reason": reason, "eyes": list(measurements)}}


def _finite_vector(vector):
    return all(math.isfinite(value) for value in vector)


def look_at_camera(collection, scene, camera, expected=None):
    rig, eyes, reason = _eligible_rig(collection, expected)
    if eyes is None:
        return _result(reason)
    if camera is None or camera.type != "CAMERA" or camera.data.type != "PERSP":
        return _result("perspective_camera_required")
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = rig.evaluated_get(depsgraph)
    world = evaluated.matrix_world.copy()
    try:
        world_inverse = world.inverted()
    except ValueError:
        return _result("invalid_eye_rig_transform")
    view = camera.evaluated_get(depsgraph)
    target = view.matrix_world.translation.copy()
    rotations = []
    measurements = []

    for bone in eyes:
        eye = evaluated.pose.bones[bone.name]
        pivot = world @ eye.head
        uv = world_to_camera_view(scene, view, pivot)
        if not (_finite_vector(uv) and uv.z >= view.data.clip_start
                and uv.z <= view.data.clip_end and 0 <= uv.x <= 1 and 0 <= uv.y <= 1):
            return _result("eyes_outside_frame")
        ray = target - pivot
        if not _finite_vector(ray) or ray.length_squared < 1e-12:
            return _result("invalid_eye_target")
        desired = ray.normalized()
        eye_world = world @ eye.matrix
        current = _direction(eye_world)
        # Recompute the neutral axis with the current parent pose. Comparing
        # against the already edited direction would allow repeated drift.
        neutral_basis = Matrix.Translation(bone.location) @ Matrix.Diagonal((*bone.scale, 1.0))
        neutral_pose = bone.bone.convert_local_to_pose(
            neutral_basis, bone.bone.matrix_local, parent_matrix=eye.parent.matrix,
            parent_matrix_local=eye.parent.bone.matrix_local,
        )
        neutral = _direction(world @ neutral_pose)
        if min(neutral.length_squared, current.length_squared) < 1e-12:
            return _result("invalid_eye_axis")
        offset = math.degrees(neutral.angle(desired))
        measurements.append({"bone": bone.name, "neutral_offset_deg": offset,
                             "requested_rotation_deg": math.degrees(current.angle(desired))})
        if offset > MAX_ANGLE_DEG:
            return _result("eye_rotation_limit", measurements)
        correction = current.rotation_difference(desired)
        pose_world = (Matrix.Translation(pivot) @ correction.to_matrix().to_4x4()
                      @ Matrix.Translation(-pivot) @ eye_world)
        local = rig.convert_space(pose_bone=bone, matrix=world_inverse @ pose_world,
                                  from_space="POSE", to_space="LOCAL")
        rotation = local.to_quaternion().normalized()
        channel = _rotation_channel(bone)
        before = tuple(getattr(bone, channel))
        if channel == "rotation_euler":
            rotation = rotation.to_euler(bone.rotation_mode, bone.rotation_euler)
        elif channel == "rotation_axis_angle":
            axis, angle = rotation.to_axis_angle()
            rotation = (angle, *axis)
        if not _finite_vector(rotation):
            return _result("invalid_eye_rotation")
        rotations.append((bone, channel, before, rotation, desired))

    if all(row["requested_rotation_deg"] <= 0.01 for row in measurements):
        for row in measurements:
            row["remaining_error_deg"] = row["requested_rotation_deg"]
        return _result("already_aligned", measurements, applied=True)

    accepted = False
    try:
        for bone, channel, _, rotation, _ in rotations:
            setattr(bone, channel, rotation)
        bpy.context.view_layer.update()
        evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        for row, (bone, _, _, _, desired) in zip(measurements, rotations):
            actual = _direction(evaluated.matrix_world @ evaluated.pose.bones[bone.name].matrix)
            row["remaining_error_deg"] = math.degrees(actual.angle(desired, math.pi))
        accepted = all(row["remaining_error_deg"] <= MAX_ERROR_DEG for row in measurements)
    finally:
        if not accepted:
            for bone, channel, before, _, _ in rotations:
                setattr(bone, channel, before)
            bpy.context.view_layer.update()
    return _result("aligned" if accepted else "eye_alignment_failed", measurements, applied=accepted)
