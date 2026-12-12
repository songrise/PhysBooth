"""
Anatomical pose plausibility resolution.

Architecture
------------
:class:`AnatomicalResolver` is a two-method abstract interface::

    score(armature, bones) -> float
    apply(armature, bones) -> None

:meth:`AnatomicalResolver.resolve` (concrete, final) composes them into the
(before, after) pair returned to callers.  Subclasses only need to implement
``score`` and ``apply``.

Current implementations
-----------------------
:class:`GeometricElbowResolver`
    Default for SMPL staging. Checks elbow flexion from joint geometry and
    retains the existing Euler limits for other joints.

:class:`HeuristicAnatomicalResolver`
    Per-axis Euler clamping driven by :data:`~utils.configs._ANATOMICAL_CONSTRAINTS`.
    Lightweight, fully Blender-native, zero external dependencies.

Future implementations
----------------------
A VPoser-based resolver would subclass :class:`AnatomicalResolver` and
override both ``score`` and ``apply``:

  * ``score`` — encode the 69-DoF pose vector through VPoser's encoder;
    return the squared L2 norm of the latent code as an anomaly metric, or
    use a likelihood-based score from the prior distribution.
  * ``apply`` — project the pose onto the learned prior by encoding →
    sampling the nearest-probable latent → decoding back to joint rotations,
    then write the decoded rotations onto pose bones.

Usage
-----
::

    from utils.anatomical import HeuristicAnatomicalResolver

    resolver = HeuristicAnatomicalResolver()
    before, after = resolver.resolve(armature)          # all constrained joints
    before, after = resolver.resolve(armature, ["left_knee", "right_knee"])

    # Or via SMPLController (preferred):
    before, after = controller.resolve_anatomical()
    before, after = controller.resolve_anatomical(resolver=MyCustomResolver())
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import List, Optional, Tuple, TYPE_CHECKING

from .configs import _BONE_NAME_ALTERNATIVES, _ANATOMICAL_CONSTRAINTS

# bpy / mathutils are only available inside Blender.  The lazy import keeps
# this module importable in unit-test environments that mock them.
try:
    import bpy
    from mathutils import Euler, Quaternion, Vector
except ImportError:  # pragma: no cover — Blender not present
    bpy = None  # type: ignore[assignment]
    Euler = Quaternion = Vector = None  # type: ignore[assignment,misc]

if TYPE_CHECKING:
    import bpy  # noqa: F811 — type-checker only


# ---------------------------------------------------------------------------
# Low-level bone rotation helpers
# ---------------------------------------------------------------------------


def _resolve_bone_name(
    pose_bones: "bpy.types.ArmatureBones",
    canonical: str,
) -> Optional[str]:
    """
    Return the actual armature bone name that corresponds to *canonical*.

    Resolution order:
    1. Exact match with the canonical name.
    2. Each entry in ``_BONE_NAME_ALTERNATIVES[canonical]``.

    Returns ``None`` when no match is found in *pose_bones*.
    """
    if canonical in pose_bones:
        return canonical
    for alt in _BONE_NAME_ALTERNATIVES.get(canonical, []):
        if alt in pose_bones:
            return alt
    return None


def _read_euler_xyz(
    pose_bone: "bpy.types.PoseBone",
) -> Tuple[float, float, float]:
    """
    Read the current rotation of *pose_bone* as an ``(x, y, z)`` triple
    in radians, regardless of the bone's ``rotation_mode``.

    The result is always interpreted as an intrinsic XYZ Euler sequence so
    that per-axis limits are applied consistently across rotation modes.
    """
    mode = pose_bone.rotation_mode
    if mode == "QUATERNION":
        euler = pose_bone.rotation_quaternion.to_euler("XYZ")
    elif mode == "AXIS_ANGLE":
        aa = pose_bone.rotation_axis_angle  # (angle, x, y, z)
        q = Quaternion(Vector((aa[1], aa[2], aa[3])), aa[0])
        euler = q.to_euler("XYZ")
    else:
        # Euler mode — normalise to XYZ to keep axis semantics consistent.
        euler = pose_bone.rotation_euler.to_matrix().to_euler("XYZ")
    return float(euler.x), float(euler.y), float(euler.z)


def _write_euler_xyz(
    pose_bone: "bpy.types.PoseBone",
    x: float,
    y: float,
    z: float,
) -> None:
    """
    Write an XYZ Euler rotation back to *pose_bone*, preserving the bone's
    original ``rotation_mode`` so that existing drivers/constraints are
    unchanged.
    """
    euler = Euler((x, y, z), "XYZ")
    mode = pose_bone.rotation_mode
    if mode == "QUATERNION":
        pose_bone.rotation_quaternion = euler.to_quaternion()
    elif mode == "AXIS_ANGLE":
        q = euler.to_quaternion()
        axis, angle = q.to_axis_angle()  # (Vector, float)
        pose_bone.rotation_axis_angle = (angle, axis.x, axis.y, axis.z)
    else:
        pose_bone.rotation_euler = euler.to_matrix().to_euler(mode)


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------


class AnatomicalResolver(ABC):
    """
    Abstract strategy for anatomical pose plausibility resolution.

    Subclasses must implement :meth:`score` and :meth:`apply`.

    :meth:`resolve` (provided here and *not* abstract) composes them into the
    (before, after) pair used by :class:`SMPLController.resolve_anatomical`.
    Override ``resolve`` only if the subclass requires a non-standard
    before/after measurement protocol (e.g. VPoser latent-space scoring).

    Score semantics
    ~~~~~~~~~~~~~~~
    The score is a **non-negative scalar** where 0 means the pose is fully
    within all anatomical limits.  The exact unit and interpretation are
    implementation-defined:

    * ``HeuristicAnatomicalResolver`` — total excess radians across all
      constrained joints (sum of per-axis clamp violations).
    * Future VPoser resolver — e.g. negative log-likelihood under the learned
      body-pose prior, or L2 norm of the latent code.
    """

    @abstractmethod
    def score(
        self,
        armature: "bpy.types.Object",
        bones: Optional[List[str]] = None,
    ) -> float:
        """
        Compute the implausibility of the current pose.

        Args:
            armature: Blender armature whose pose bones are read.
            bones: Canonical bone names to evaluate.  ``None`` evaluates all
                   joints registered by this resolver.

        Returns:
            Non-negative scalar implausibility score.
        """
        ...

    @abstractmethod
    def apply(
        self,
        armature: "bpy.types.Object",
        bones: Optional[List[str]] = None,
    ) -> None:
        """
        Modify *armature*'s pose bones in-place to improve plausibility.

        Implementations should call ``bpy.context.view_layer.update()``
        (guarded by try/except) after writing rotations.

        Args:
            armature: Blender armature to correct.
            bones: Canonical bone names to process.  ``None`` processes all
                   joints registered by this resolver.
        """
        ...

    def resolve(
        self,
        armature: "bpy.types.Object",
        bones: Optional[List[str]] = None,
    ) -> Tuple[float, float]:
        """
        Score the pose, apply corrections, score again, return (before, after).

        This concrete implementation can be used as-is by any subclass that
        satisfies :meth:`score` and :meth:`apply`.

        Args:
            armature: Blender armature to correct.
            bones: Canonical bone names to process and evaluate.  ``None``
                   processes all joints registered by this resolver.

        Returns:
            ``(before_score, after_score)`` — implausibility scores before and
            after applying corrections, in the units defined by :meth:`score`.
        """
        before = self.score(armature, bones)
        self.apply(armature, bones)
        after = self.score(armature, bones)
        return before, after


# ---------------------------------------------------------------------------
# Heuristic implementation
# ---------------------------------------------------------------------------


class HeuristicAnatomicalResolver(AnatomicalResolver):
    """
    Per-axis Euler-clamping resolver driven by :data:`_ANATOMICAL_CONSTRAINTS`.

    For each constrained joint the current rotation is decoded into an
    intrinsic XYZ Euler triple; each component is clamped to the configured
    ``[min, max]`` bound; the result is written back in the bone's original
    rotation mode.

    Score definition
    ----------------
    The implausibility score is the **sum of per-axis excess angles** (rad)
    across all evaluated joints::

        score = Σ_{joint} Σ_{x,y,z}  max(0, val − max_limit)
                                     + max(0, min_limit − val)

    A score of 0.0 guarantees the pose lies within every configured limit.
    After :meth:`apply` the score should always be 0.0 for the processed
    set of bones.

    Extending limits
    ----------------
    Pass a custom ``constraints`` dict to override or extend the defaults::

        from .configs import _ANATOMICAL_CONSTRAINTS, AnatomicalJointLimit
        import math

        custom = dict(_ANATOMICAL_CONSTRAINTS)
        custom["left_elbow"] = AnatomicalJointLimit(
            x_min=math.radians(-10), x_max=math.radians(160),
            y_min=math.radians(-15), y_max=math.radians(15),
            z_min=math.radians(-15), z_max=math.radians(15),
        )
        resolver = HeuristicAnatomicalResolver(constraints=custom)
    """

    def __init__(
        self,
        constraints: Optional[dict] = None,
    ) -> None:
        """
        Args:
            constraints: Mapping of canonical bone name →
                :class:`~utils.configs.AnatomicalJointLimit`.  When ``None``
                the global :data:`~utils.configs._ANATOMICAL_CONSTRAINTS`
                table is used unchanged.
        """
        self._constraints = (
            constraints if constraints is not None else _ANATOMICAL_CONSTRAINTS
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _candidate_bones(self, bones: Optional[List[str]]) -> List[str]:
        """Return the list of canonical bone names to operate on."""
        return bones if bones is not None else list(self._constraints.keys())

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def score(
        self,
        armature: "bpy.types.Object",
        bones: Optional[List[str]] = None,
    ) -> float:
        """
        Sum of per-axis excess radians beyond each joint's anatomical bounds.

        Bones not present in *armature* are silently skipped.
        """
        pose_bones = armature.pose.bones
        total = 0.0

        for canonical in self._candidate_bones(bones):
            limit = self._constraints.get(canonical)
            if limit is None:
                continue
            actual = _resolve_bone_name(pose_bones, canonical)
            if actual is None:
                continue

            x, y, z = _read_euler_xyz(pose_bones[actual])
            total += max(0.0, x - limit.x_max) + max(0.0, limit.x_min - x)
            total += max(0.0, y - limit.y_max) + max(0.0, limit.y_min - y)
            total += max(0.0, z - limit.z_max) + max(0.0, limit.z_min - z)

        return total

    def apply(
        self,
        armature: "bpy.types.Object",
        bones: Optional[List[str]] = None,
    ) -> None:
        """
        Clamp each constrained joint to its anatomical limits in-place.

        Each component of the XYZ Euler rotation is independently clamped to
        ``[min_limit, max_limit]``.  The correction is minimal — joints
        already within limits are untouched.
        """
        pose_bones = armature.pose.bones

        for canonical in self._candidate_bones(bones):
            limit = self._constraints.get(canonical)
            if limit is None:
                continue
            actual = _resolve_bone_name(pose_bones, canonical)
            if actual is None:
                continue

            pb = pose_bones[actual]
            x, y, z = _read_euler_xyz(pb)

            cx = max(limit.x_min, min(limit.x_max, x))
            cy = max(limit.y_min, min(limit.y_max, y))
            cz = max(limit.z_min, min(limit.z_max, z))

            _write_euler_xyz(pb, cx, cy, cz)

        try:
            bpy.context.view_layer.update()
        except (AttributeError, RuntimeError):
            pass


class GeometricElbowResolver(HeuristicAnatomicalResolver):
    """Limit clear elbow overflexion while preserving the recovered bend plane."""

    method = "geometric_elbow_v1"
    _chains = {
        "left_elbow": ("left_shoulder", "left_elbow", "left_wrist"),
        "right_elbow": ("right_shoulder", "right_elbow", "right_wrist"),
    }
    _tolerance = math.radians(2.0)
    _angle_epsilon = 1e-6

    def _joint_sets(self, bones):
        selected = self._candidate_bones(bones)
        return (
            [name for name in selected if name not in self._chains],
            [name for name in self._chains if name in selected and name in self._constraints],
        )

    @staticmethod
    def _geometry(armature, chain):
        pose_bones = armature.pose.bones
        names = [_resolve_bone_name(pose_bones, name) for name in chain]
        if any(name is None for name in names):
            return None
        shoulder, elbow, wrist = (pose_bones[name] for name in names)
        if elbow.parent != shoulder or wrist.parent != elbow:
            return None

        # Pose-bone heads are in armature space. Use the actual SMPL-X
        # joints, since the Blender bone tails need not follow the limbs.
        upper = elbow.head - shoulder.head
        lower = wrist.head - elbow.head
        if not all(math.isfinite(v.length) and v.length > 1e-6 for v in (upper, lower)):
            return None
        upper.normalize()
        lower.normalize()
        normal = upper.cross(lower)
        flexion = math.atan2(normal.length, upper.dot(lower))
        return elbow, upper, lower, normal, flexion

    def _excess(self, flexion, limit):
        if flexion <= limit + self._tolerance + self._angle_epsilon:
            return 0.0
        return flexion - limit

    @staticmethod
    def _rotate_forearm(elbow, lower, target):
        # Rotate the distal direction in armature space, then express that
        # swing in the current bone frame before updating its local pose.
        frame = elbow.matrix.to_quaternion()
        swing = lower.rotation_difference(target)
        local_delta = frame.inverted() @ swing @ frame
        rotation = (elbow.matrix_basis.to_quaternion() @ local_delta).normalized()
        mode = elbow.rotation_mode
        if mode == "QUATERNION":
            elbow.rotation_quaternion = rotation
        elif mode == "AXIS_ANGLE":
            axis, angle = rotation.to_axis_angle()
            elbow.rotation_axis_angle = (angle, *axis)
        else:
            elbow.rotation_euler = rotation.to_euler(mode, elbow.rotation_euler)

    def score(self, armature, bones=None):
        other_joints, elbows = self._joint_sets(bones)
        total = super().score(armature, other_joints)
        for name in elbows:
            geometry = self._geometry(armature, self._chains[name])
            if geometry is not None:
                total += self._excess(geometry[-1], self._constraints[name].x_max)
        return total

    def apply(self, armature, bones=None):
        other_joints, elbows = self._joint_sets(bones)
        super().apply(armature, other_joints)
        for name in elbows:
            chain = self._chains[name]
            geometry = self._geometry(armature, chain)
            if geometry is None:
                continue
            elbow, upper, lower, normal, flexion = geometry
            limit = self._constraints[name].x_max
            if not self._excess(flexion, limit) or normal.length <= 1e-5:
                continue
            tangent = normal.normalized().cross(upper)
            target = math.cos(limit) * upper + math.sin(limit) * tangent
            self._rotate_forearm(elbow, lower, target)
        bpy.context.view_layer.update()
