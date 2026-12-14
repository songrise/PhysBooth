"""Recognize supported character rigs and their authored render visibility."""

from ..pose import FINGERS


def _mixamo_mapping():
    names = dict(
        pelvis="Hips",
        spine1="Spine",
        spine2="Spine1",
        spine3="Spine2",
        neck="Neck",
        head="Head",
    )
    limbs = dict(
        hip="UpLeg",
        knee="Leg",
        ankle="Foot",
        foot="ToeBase",
        collar="Shoulder",
        shoulder="Arm",
        elbow="ForeArm",
        wrist="Hand",
    )
    for side in ("left", "right"):
        for key, suffix in limbs.items():
            names[f"{side}_{key}"] = side.title() + suffix
        for finger in FINGERS:
            names[f"{side}_{finger}"] = side.title() + "Hand" + finger.title()
    return {key: "mixamorig:" + name for key, name in names.items()}


MIXAMO_BONES = _mixamo_mapping()
AUTHORED_HIDE_RENDER = "a3pose_actor_authored_hide_render_v1"
GENESIS9_BONES = frozenset(
    {
        "hip",
        "pelvis",
        "spine1",
        "spine4",
        "head",
        "l_upperarm",
        "r_upperarm",
        "l_forearm",
        "r_forearm",
        "l_hand",
        "r_hand",
        "l_thigh",
        "r_thigh",
        "l_shin",
        "r_shin",
        "l_foot",
        "r_foot",
        "l_toes",
        "r_toes",
    }
)


def rig_kind(armature):
    names = {
        bone.name for bone in getattr(getattr(armature, "data", None), "bones", ())
    }
    if GENESIS9_BONES <= names:
        return "genesis9"
    if names.issuperset(MIXAMO_BONES.values()):
        return "mixamo"
    return None


def rig_components(objects, target):
    """Keep rig-owned geometry, bone-parented hair and its surface dependencies."""

    def owned(obj):
        parent = obj
        while parent is not None:
            if parent is target:
                return True
            parent = parent.parent
        return any(
            getattr(modifier, "type", None) == "ARMATURE" and modifier.object is target
            for modifier in obj.modifiers
        )

    result = [obj for obj in objects if owned(obj)]
    surfaces = set(result)
    result.extend(
        obj
        for obj in objects
        if obj not in surfaces
        and obj.type == "CURVES"
        and getattr(obj.data, "surface", None) in surfaces
    )
    return result
