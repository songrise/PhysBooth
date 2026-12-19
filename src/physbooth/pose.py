# SPDX-License-Identifier: Apache-2.0
"""Canonical actor inputs. No Blender, networking or inference dependencies."""

from dataclasses import asdict, dataclass, fields
from math import isfinite
from numbers import Real

BODY = tuple(
    (
        "left_hip right_hip spine1 left_knee right_knee spine2 left_ankle right_ankle "
        "spine3 left_foot right_foot neck left_collar right_collar head left_shoulder "
        "right_shoulder left_elbow right_elbow left_wrist right_wrist"
    ).split()
)
FINGERS = tuple(
    f"{finger}{i}"
    for finger in ("index", "middle", "pinky", "ring", "thumb")
    for i in (1, 2, 3)
)
ZERO = (0.0, 0.0, 0.0)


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


def vector(value, size):
    try:
        items = tuple(value)
    except TypeError as exc:
        raise ValueError("Expected a numeric vector") from exc
    if len(items) != size or not all(
        isinstance(x, Real) and not isinstance(x, bool) and isfinite(x) for x in items
    ):
        raise ValueError(f"Expected {size} finite numbers")
    return tuple(map(float, items))


@dataclass(frozen=True)
class SMPLXPose:
    """World pelvis in metres, global rotation relative to Blender upright rest.
    All joint rotations are axis-angle radians, fingers relative to flat hands.
    Omitted translation keeps the existing placement anchor. On first placement,
    supply target_uv or allow the scene standing fallback.
    """

    body_pose: tuple = (ZERO,) * 21
    global_orient: tuple = ZERO
    translation: tuple | None = None
    left_hand_pose: tuple = (ZERO,) * 15
    right_hand_pose: tuple = (ZERO,) * 15
    jaw_pose: tuple = ZERO
    left_eye_pose: tuple = ZERO
    right_eye_pose: tuple = ZERO
    betas: tuple = (0.0,) * 10
    expression: tuple = (0.0,) * 10

    def __post_init__(self):
        for field in fields(self):
            key = field.name
            value = getattr(self, key)
            if key == "translation" and value is None:
                continue
            if key in ("body_pose", "left_hand_pose", "right_hand_pose"):
                count = 21 if key == "body_pose" else 15
                if not hasattr(value, "__len__") or len(value) != count:
                    raise ValueError(f"Expected {count} rotations for {key}")
                value = tuple(vector(v, 3) for v in value)
            else:
                value = vector(value, 10 if key in ("betas", "expression") else 3)
            object.__setattr__(self, key, value)

    def to_dict(self):
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass(frozen=True)
class PoseCorrection:
    anatomical: bool = True
    collision: bool = True
    contact: bool = True

    def __post_init__(self):
        if any(type(x) is not bool for x in asdict(self).values()):
            raise ValueError("Correction switches must be booleans")


@dataclass(frozen=True)
class Rokoko:
    """Opt in to the installed Blender add-on for mapped Genesis 9 and Mixamo rigs."""
