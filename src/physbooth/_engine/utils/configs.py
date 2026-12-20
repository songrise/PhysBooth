# SPDX-License-Identifier: Apache-2.0
"""
Configuration for SMPL Collision Solver

Defines default limb configurations, bone name alternatives, anatomical joint
limits, and render presets.
"""

import math
import sys
from dataclasses import dataclass
from typing import Optional, Dict, List, Tuple


@dataclass
class LimbConfig:
    """Configuration for a limb's collision handling."""

    parent_bone: str
    parent_joint: str
    child_bone: str
    child_joint: str
    end_bone: Optional[str] = None
    cleanup_bone: Optional[str] = None

    parent_min_angle: float = math.radians(-45)
    parent_max_angle: float = math.radians(45)
    parent_rotation_axis: Tuple[float, float, float] = (1, 0, 0)

    child_min_angle: float = math.radians(0)
    child_max_angle: float = math.radians(150)
    child_rotation_axis: Tuple[float, float, float] = (1, 0, 0)

    phase3_min_angle: float = math.radians(-45)
    phase3_max_angle: float = math.radians(45)
    phase3_rotation_axis: Tuple[float, float, float] = (1, 0, 0)

    # Per-bone collision radii (meters).  When set to None the solver
    # falls back to the global ``bone_radius`` parameter.
    parent_bone_radius: Optional[float] = None
    child_bone_radius: Optional[float] = None
    end_bone_radius: Optional[float] = None


# ---------------------------------------------------------------------------
# Bone name alternatives
# ---------------------------------------------------------------------------
# Maps each canonical joint name to all known alternative spellings found in
# SMPL / SMPL-X / SMPL-H / BodyModel / Mixamo rigs.  The collision solver and
# SMPLController resolve actual bone names via this table.

_BONE_NAME_ALTERNATIVES: Dict[str, List[str]] = {
    # --- Spine --------------------------------------------------------------
    "pelvis": ["Pelvis", "hips", "Hips", "root", "Root"],
    "spine1": ["Spine1", "spine", "Spine", "spine_01", "vertebra1"],
    "spine2": ["Spine2", "spine_02", "vertebra2"],
    "spine3": ["Spine3", "spine_03", "vertebra3"],
    # --- Head / neck --------------------------------------------------------
    "neck": ["Neck", "neck_01"],
    "head": ["Head", "neck2", "Neck2"],
    "jaw": ["Jaw", "mandible"],
    # --- Left arm -----------------------------------------------------------
    "left_collar": ["L_Collar", "leftShoulder", "LeftShoulder", "clavicle.L"],
    "left_shoulder": ["L_Shoulder", "leftArm", "LeftArm", "upper_arm.L"],
    "left_elbow": ["L_Elbow", "leftForeArm", "LeftForeArm", "forearm.L"],
    "left_wrist": ["L_Wrist", "leftHand", "LeftHand", "hand.L"],
    # --- Right arm ----------------------------------------------------------
    "right_collar": ["R_Collar", "rightShoulder", "RightShoulder", "clavicle.R"],
    "right_shoulder": ["R_Shoulder", "rightArm", "RightArm", "upper_arm.R"],
    "right_elbow": ["R_Elbow", "rightForeArm", "RightForeArm", "forearm.R"],
    "right_wrist": ["R_Wrist", "rightHand", "RightHand", "hand.R"],
    # --- Left leg -----------------------------------------------------------
    "left_hip": ["L_Hip", "leftUpLeg", "LeftUpLeg", "thigh.L"],
    "left_knee": ["L_Knee", "leftLeg", "LeftLeg", "shin.L"],
    "left_ankle": ["L_Ankle", "leftFoot", "LeftFoot", "foot.L"],
    # --- Right leg ----------------------------------------------------------
    "right_hip": ["R_Hip", "rightUpLeg", "RightUpLeg", "thigh.R"],
    "right_knee": ["R_Knee", "rightLeg", "RightLeg", "shin.R"],
    "right_ankle": ["R_Ankle", "rightFoot", "RightFoot", "foot.R"],
}


# ---------------------------------------------------------------------------
# Anatomical joint limits
# ---------------------------------------------------------------------------


@dataclass
class AnatomicalJointLimit:
    """
    Per-axis Euler XYZ rotation bounds for one joint (values in radians).

    The axes follow the SMPL local bone frame convention:
      - X  flex / extension  (sagittal plane)
      - Y  lateral bend      (frontal plane)
      - Z  axial twist       (transverse plane)

    All six fields are required; use ``math.radians()`` when constructing
    from degree values.
    """

    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float


# Heuristic anatomical limits for major SMPL joints.
# Angles are defined in degrees for readability and converted at module load.
# Joints are grouped from proximal to distal; left/right are mirrored unless
# the skeleton convention places one side's Y/Z axes inverted (hips, wrists).
_ANATOMICAL_CONSTRAINTS: Dict[str, "AnatomicalJointLimit"] = {
    # --- Spine chain --------------------------------------------------------
    # Lumbar (spine1): most mobile — largest flex/extension range.
    "spine1": AnatomicalJointLimit(
        x_min=math.radians(-40),
        x_max=math.radians(40),
        y_min=math.radians(-20),
        y_max=math.radians(20),
        z_min=math.radians(-30),
        z_max=math.radians(30),
    ),
    # Thoracic (spine2): stiffer due to rib attachment.
    "spine2": AnatomicalJointLimit(
        x_min=math.radians(-30),
        x_max=math.radians(30),
        y_min=math.radians(-20),
        y_max=math.radians(20),
        z_min=math.radians(-30),
        z_max=math.radians(30),
    ),
    # Upper thoracic (spine3): least mobile spine segment.
    "spine3": AnatomicalJointLimit(
        x_min=math.radians(-25),
        x_max=math.radians(25),
        y_min=math.radians(-15),
        y_max=math.radians(15),
        z_min=math.radians(-25),
        z_max=math.radians(25),
    ),
    # --- Head / neck --------------------------------------------------------
    # Cervical spine: nod, lateral tilt, and twist.
    "neck": AnatomicalJointLimit(
        x_min=math.radians(-45),
        x_max=math.radians(45),
        y_min=math.radians(-30),
        y_max=math.radians(30),
        z_min=math.radians(-45),
        z_max=math.radians(45),
    ),
    # Head bone (atlanto-axial + atlanto-occipital): wider horizontal turn.
    "head": AnatomicalJointLimit(
        x_min=math.radians(-45),
        x_max=math.radians(45),
        y_min=math.radians(-30),
        y_max=math.radians(30),
        z_min=math.radians(-60),
        z_max=math.radians(60),
    ),
    # --- Left arm -----------------------------------------------------------
    # SMPL-X starts in a T-pose. Lowering the arms to the sides needs a
    # quarter turn around local Z, negative on the left and positive on the right.
    "left_shoulder": AnatomicalJointLimit(
        x_min=math.radians(-45),
        x_max=math.radians(135),
        y_min=math.radians(-90),
        y_max=math.radians(90),
        z_min=math.radians(-90),
        z_max=math.radians(45),
    ),
    # Elbow: hinge — flex/extension only; minimal valgus/varus.
    "left_elbow": AnatomicalJointLimit(
        x_min=math.radians(0),
        x_max=math.radians(150),
        y_min=math.radians(-15),
        y_max=math.radians(15),
        z_min=math.radians(-15),
        z_max=math.radians(15),
    ),
    # Wrist: flex/extension + radial/ulnar deviation + limited pronation.
    "left_wrist": AnatomicalJointLimit(
        x_min=math.radians(-70),
        x_max=math.radians(70),
        y_min=math.radians(-45),
        y_max=math.radians(45),
        z_min=math.radians(-90),
        z_max=math.radians(90),
    ),
    # --- Right arm ----------------------------------------------------------
    "right_shoulder": AnatomicalJointLimit(
        x_min=math.radians(-45),
        x_max=math.radians(135),
        y_min=math.radians(-90),
        y_max=math.radians(90),
        z_min=math.radians(-45),
        z_max=math.radians(90),
    ),
    "right_elbow": AnatomicalJointLimit(
        x_min=math.radians(0),
        x_max=math.radians(150),
        y_min=math.radians(-15),
        y_max=math.radians(15),
        z_min=math.radians(-15),
        z_max=math.radians(15),
    ),
    "right_wrist": AnatomicalJointLimit(
        x_min=math.radians(-70),
        x_max=math.radians(70),
        y_min=math.radians(-45),
        y_max=math.radians(45),
        z_min=math.radians(-90),
        z_max=math.radians(90),
    ),
    # --- Left leg -----------------------------------------------------------
    # Hip: ball-and-socket — asymmetric: more extension than flexion.
    "left_hip": AnatomicalJointLimit(
        x_min=math.radians(-120),
        x_max=math.radians(45),
        y_min=math.radians(-45),
        y_max=math.radians(60),
        z_min=math.radians(-45),
        z_max=math.radians(90),
    ),
    # Knee: hinge — extension stops at 0° (hyper-extension excluded).
    "left_knee": AnatomicalJointLimit(
        x_min=math.radians(0),
        x_max=math.radians(150),
        y_min=math.radians(-10),
        y_max=math.radians(10),
        z_min=math.radians(-10),
        z_max=math.radians(10),
    ),
    # Ankle: dorsi/plantar flexion + inversion/eversion.
    "left_ankle": AnatomicalJointLimit(
        x_min=math.radians(-45),
        x_max=math.radians(45),
        y_min=math.radians(-30),
        y_max=math.radians(30),
        z_min=math.radians(-30),
        z_max=math.radians(30),
    ),
    # --- Right leg ----------------------------------------------------------
    # Hip Y/Z axes are mirrored w.r.t. left in many SMPL implementations.
    "right_hip": AnatomicalJointLimit(
        x_min=math.radians(-120),
        x_max=math.radians(45),
        y_min=math.radians(-60),
        y_max=math.radians(45),
        z_min=math.radians(-90),
        z_max=math.radians(45),
    ),
    "right_knee": AnatomicalJointLimit(
        x_min=math.radians(0),
        x_max=math.radians(150),
        y_min=math.radians(-10),
        y_max=math.radians(10),
        z_min=math.radians(-10),
        z_max=math.radians(10),
    ),
    "right_ankle": AnatomicalJointLimit(
        x_min=math.radians(-45),
        x_max=math.radians(45),
        y_min=math.radians(-30),
        y_max=math.radians(30),
        z_min=math.radians(-30),
        z_max=math.radians(30),
    ),
}


# ---------------------------------------------------------------------------
# Render presets
# ---------------------------------------------------------------------------


@dataclass
class RenderPreset:
    """
    Engine + quality settings for a single render pass.

    Only render *quality* knobs are stored here — output settings
    (filepath, resolution, file_format, film_transparent) are handled
    separately by SceneManager.render_image().
    """

    engine: str  # BLENDER_WORKBENCH | BLENDER_EEVEE[_NEXT] | CYCLES

    # --- Workbench ---
    workbench_color_type: str = (
        "OBJECT"  # MATERIAL | OBJECT | VERTEX | TEXTURE | SINGLE
    )
    workbench_light: str = "FLAT"  # FLAT | STUDIO | MATCAP

    # --- EEVEE ---
    eevee_samples: int = 64
    eevee_use_ssr: bool = False  # Screen-Space Reflections
    eevee_use_ssao: bool = False  # Screen-Space Ambient Occlusion

    # --- Cycles ---
    cycles_samples: int = 128
    cycles_device: str = "GPU"
    cycles_use_denoising: bool = True
    cycles_denoiser: str = "OPENIMAGEDENOISE"
    cycles_use_reflective_caustics: bool = True
    cycles_use_refractive_caustics: bool = True
    cycles_use_fast_gi: bool = False
    cycles_max_bounces: int = 20
    cycles_time_limit: float = 0.0
    # None keeps the scene value for custom presets.
    cycles_diffuse_bounces: Optional[int] = None
    cycles_sample_clamp_direct: Optional[float] = None
    cycles_sample_clamp_indirect: Optional[float] = None

    # --- Mesh simplify (all engines) ---
    use_simplify: bool = False
    simplify_subdivision_render: int = 2

    # --- Image render scaling (RGB/image renders only) ---
    image_render_scale: float = 1.0
    image_resample_filter: str = "BILINEAR"


# Blender 4.5 on macOS exposes EEVEE as BLENDER_EEVEE_NEXT.
_EEVEE_ENGINE = "BLENDER_EEVEE_NEXT" if sys.platform == "darwin" else "BLENDER_EEVEE"

# Preset 1a – Lightweight Windows preview preset.
# Use EEVEE so preview / viewfinder renders stay responsive on Windows too.
_RENDER_PRESET_WINDOWS_PREVIEW = RenderPreset(
    engine=_EEVEE_ENGINE,
    eevee_samples=32,
    eevee_use_ssr=False,
    eevee_use_ssao=False,
    use_simplify=True,
    simplify_subdivision_render=1,
)

# Preset 1b — Lightweight macOS preview preset.
# Uses EEVEE for fast auxiliary renders on Apple hardware.
_RENDER_PRESET_MAC_PREVIEW = RenderPreset(
    engine=_EEVEE_ENGINE,
    eevee_samples=32,
    eevee_use_ssr=False,
    eevee_use_ssao=False,
    use_simplify=True,
    simplify_subdivision_render=1,
)

# Preset 2 — EEVEE with Screen-Space Reflections + SSAO.
# Real-time quality with physically plausible screen-space effects.
RENDER_PRESET_EEVEE_SSR = RenderPreset(
    engine=_EEVEE_ENGINE,
    eevee_samples=32,
    eevee_use_ssr=True,
    eevee_use_ssao=True,
)

# Preset 3 — Cycles draft: full GI at reduced resolution and geometry detail.
RENDER_PRESET_CYCLES_DRAFT = RenderPreset(
    engine="CYCLES",
    cycles_samples=64,
    cycles_device="GPU",
    cycles_use_denoising=True,
    cycles_use_reflective_caustics=False,
    cycles_use_refractive_caustics=False,
    cycles_use_fast_gi=False,
    cycles_max_bounces=12,
    cycles_time_limit=30.0,
    cycles_diffuse_bounces=4,
    cycles_sample_clamp_direct=0.0,
    cycles_sample_clamp_indirect=50.0,
    use_simplify=True,
    simplify_subdivision_render=2,
    image_render_scale=0.8,
    image_resample_filter="BILINEAR",
)

# Preset 4 — Cycles high quality: high samples, full geometry detail.
# Production-quality render; use for final output.
RENDER_PRESET_CYCLES_HQ = RenderPreset(
    engine="CYCLES",
    cycles_samples=256,
    cycles_device="GPU",
    cycles_use_denoising=True,
    cycles_denoiser="OPENIMAGEDENOISE",
    cycles_use_fast_gi=False,
    cycles_max_bounces=18,
    cycles_time_limit=60.0,
    cycles_diffuse_bounces=8,
    cycles_sample_clamp_direct=0.0,
    cycles_sample_clamp_indirect=50.0,
    use_simplify=True,
    simplify_subdivision_render=5,
)

# Preset 5 — Real Blender Workbench render using textured object colors.
RENDER_PRESET_WORKBENCH = RenderPreset(
    engine="BLENDER_WORKBENCH",
    workbench_color_type="TEXTURE",
    workbench_light="STUDIO",
)


# ---------------------------------------------------------------------------
# Shared defaults for auxiliary camera view sampling.
AUX_VIEW_LIMB_CYLINDER_SPECS = [
    ("jaw", "neck", 0.10),
    ("neck", "spine3", 0.08),
    ("spine3", "spine1", 0.12),
    ("spine1", "pelvis", 0.10),
    ("left_shoulder", "left_elbow", 0.045),
    ("left_elbow", "left_wrist", 0.035),
    ("right_shoulder", "right_elbow", 0.045),
    ("right_elbow", "right_wrist", 0.035),
    ("left_hip", "left_knee", 0.08),
    ("left_knee", "left_ankle", 0.055),
    ("right_hip", "right_knee", 0.08),
    ("right_knee", "right_ankle", 0.055),
]

AUX_VIEW_VISIBILITY_JOINTS = [
    "chest",
    "left_hand",
    "right_hand",
    "waist",
    "left_knee",
    "right_knee",
    "head",
]

AUX_VIEW_CACHE_TO_LIMB_JOINT = {
    "head": "head",
    "chest": "spine3",
    "waist": "pelvis",
    "left_hand": "left_wrist",
    "right_hand": "right_wrist",
    "left_knee": "left_knee",
    "right_knee": "right_knee",
}


_DEFAULT_LIMB_CONFIGS: Dict[str, LimbConfig] = {
    "left_leg": LimbConfig(
        parent_bone="left_hip",
        parent_joint="pelvis",
        child_bone="left_knee",
        child_joint="left_hip",
        end_bone="left_ankle",
        cleanup_bone="left_ankle",
        parent_min_angle=math.radians(-90),
        parent_max_angle=math.radians(90),
        parent_rotation_axis=(1, 0, 0),
        child_min_angle=math.radians(0),
        child_max_angle=math.radians(150),
        child_rotation_axis=(1, 0, 0),
        phase3_min_angle=math.radians(-30),
        phase3_max_angle=math.radians(30),
        phase3_rotation_axis=(1, 0, 0),
        parent_bone_radius=0.07,
        child_bone_radius=0.055,
        end_bone_radius=0.04,
    ),
    "right_leg": LimbConfig(
        parent_bone="right_hip",
        parent_joint="pelvis",
        child_bone="right_knee",
        child_joint="right_hip",
        end_bone="right_ankle",
        cleanup_bone="right_ankle",
        parent_min_angle=math.radians(-90),
        parent_max_angle=math.radians(90),
        parent_rotation_axis=(1, 0, 0),
        child_min_angle=math.radians(0),
        child_max_angle=math.radians(150),
        child_rotation_axis=(1, 0, 0),
        phase3_min_angle=math.radians(-30),
        phase3_max_angle=math.radians(30),
        phase3_rotation_axis=(1, 0, 0),
        parent_bone_radius=0.07,
        child_bone_radius=0.055,
        end_bone_radius=0.04,
    ),
    "left_arm": LimbConfig(
        parent_bone="left_shoulder",
        parent_joint="left_collar",
        child_bone="left_elbow",
        child_joint="left_shoulder",
        end_bone="left_wrist",
        parent_min_angle=math.radians(-90),
        parent_max_angle=math.radians(90),
        parent_rotation_axis=(1, 0, 0),
        child_min_angle=math.radians(0),
        child_max_angle=math.radians(150),
        child_rotation_axis=(1, 0, 0),
        parent_bone_radius=0.05,
        child_bone_radius=0.035,
        end_bone_radius=0.03,
    ),
    "right_arm": LimbConfig(
        parent_bone="right_shoulder",
        parent_joint="right_collar",
        child_bone="right_elbow",
        child_joint="right_shoulder",
        end_bone="right_wrist",
        parent_min_angle=math.radians(-90),
        parent_max_angle=math.radians(90),
        parent_rotation_axis=(1, 0, 0),
        child_min_angle=math.radians(0),
        child_max_angle=math.radians(150),
        child_rotation_axis=(1, 0, 0),
        parent_bone_radius=0.05,
        child_bone_radius=0.035,
        end_bone_radius=0.03,
    ),
}


# Bone name alternatives for different SMPL implementations
_BONE_NAME_ALTERNATIVES: Dict[str, List[str]] = {
    # Legs
    "left_hip": ["Left_Hip", "L_Hip", "hip.L", "LeftUpLeg", "left_thigh"],
    "right_hip": ["Right_Hip", "R_Hip", "hip.R", "RightUpLeg", "right_thigh"],
    "left_knee": ["Left_Knee", "L_Knee", "knee.L", "LeftLeg", "left_shin"],
    "right_knee": ["Right_Knee", "R_Knee", "knee.R", "RightLeg", "right_shin"],
    "left_ankle": ["Left_Ankle", "L_Ankle", "ankle.L", "LeftFoot", "left_foot_bone"],
    "right_ankle": [
        "Right_Ankle",
        "R_Ankle",
        "ankle.R",
        "RightFoot",
        "right_foot_bone",
    ],
    "left_foot": ["Left_Foot", "L_Foot", "foot.L", "LeftToeBase"],
    "right_foot": ["Right_Foot", "R_Foot", "foot.R", "RightToeBase"],
    "pelvis": ["Pelvis", "Hips", "hip", "Root"],
    # Arms
    "left_collar": ["Left_Collar", "L_Collar", "clavicle.L", "LeftShoulder"],
    "right_collar": ["Right_Collar", "R_Collar", "clavicle.R", "RightShoulder"],
    "left_shoulder": ["Left_Shoulder", "L_Shoulder", "shoulder.L", "LeftArm"],
    "right_shoulder": ["Right_Shoulder", "R_Shoulder", "shoulder.R", "RightArm"],
    "left_elbow": ["Left_Elbow", "L_Elbow", "elbow.L", "LeftForeArm"],
    "right_elbow": ["Right_Elbow", "R_Elbow", "elbow.R", "RightForeArm"],
    "left_wrist": ["Left_Wrist", "L_Wrist", "wrist.L", "LeftHand"],
    "right_wrist": ["Right_Wrist", "R_Wrist", "wrist.R", "RightHand"],
    # Spine
    "spine1": ["Spine1", "Spine", "spine"],
    "spine2": ["Spine2", "chest", "Chest"],
    "spine3": ["Spine3", "upper_chest", "UpperChest"],
    "neck": ["Neck", "neck"],
    "head": ["Head", "head"],
}
