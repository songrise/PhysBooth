"""
Collision Solver Module for SMPL Armatures

Provides collision detection and resolution for SMPL-based armatures
against scene geometry. Resolves penetrations by adjusting joint rotations.

Uses a hierarchical two-phase approach:
- Phase 1: Extract joint from mesh by rotating parent bone
- Phase 2: Extract child bones by rotating around the (now free) joint

Usage:
    solver = CollisionSolver(armature, exclude_mesh=smpl_mesh)
    results = solver.resolve(scene_meshes, limbs=['left_arm', 'right_arm'])
"""

import bpy
import json
import math
import logging
from typing import Optional, Tuple, List, Dict, Set
from mathutils import Vector, Matrix, Quaternion
from mathutils.bvhtree import BVHTree
from dataclasses import dataclass, field
from ..._legacy import read_property
from ..scene_geometry import Placement
from .configs import _DEFAULT_LIMB_CONFIGS, _BONE_NAME_ALTERNATIVES, LimbConfig


logger = logging.getLogger(__name__)

# World metres. Keep the geometric contact tolerance separate from BVH roundoff.
_CONTACT_TOL = 0.001
_POINT_EPS = 1e-5


# ============================================================================
# Data Structures
# ============================================================================


@dataclass
class CollisionInfo:
    """Information about a detected collision."""

    point: Vector  # The collision/surface point
    normal: Vector  # Surface normal (points outward from mesh)
    penetration_depth: float
    bone_name: str
    mesh_object: bpy.types.Object
    is_inside: bool = False  # True if sample point was inside mesh


@dataclass
class CollisionResolutionResult:
    """Result of collision resolution for a single limb."""

    resolved: bool = False
    iterations_used: int = 0
    phase1_rotation_applied: float = 0.0  # Rotation applied to parent bone
    phase2_rotation_applied: float = 0.0  # Rotation applied to child bone
    phase3_rotation_applied: float = 0.0  # Rotation applied to cleanup bone
    total_rotation_applied: float = 0.0
    remaining_penetration: float = 0.0
    collision_points: List[Vector] = field(default_factory=list)
    child_bone_penetration_before: float = 0.0
    child_bone_penetration_after: float = 0.0
    end_bone_penetration_before: float = 0.0
    end_bone_penetration_after: float = 0.0
    parent_fallback_used: bool = False
    phase3_attempted: bool = False
    end_effector_bone_name: str = ""
    success_reason: str = ""
    error_message: Optional[str] = None
    support_preserved: Optional[bool] = None  # None if no initial foot support
    support_rollback: bool = False


@dataclass
class _FootSupport:
    obj: bpy.types.Object
    point: Vector
    normal: Vector
    mesh: bpy.types.Object
    indices: List[int]

    def matches(self, obj, point, normal):
        # A single scene mesh can contain steps, a floor and vertical walls.
        return (
            obj == self.obj
            and normal.z >= 0.7
            and self.normal.dot(normal) >= 0.99
            and abs((point - self.point).dot(self.normal)) <= _CONTACT_TOL
        )

    def gap(self, detector):
        """Signed clearance, zero for contact, None if off the support patch."""
        sole = _lowest_vertex(self.mesh, self.indices, self.normal)
        height = (sole - self.point).dot(self.normal)
        if -_POINT_EPS <= height <= _CONTACT_TOL:
            hit = detector.find_nearest(sole)
            if hit and hit[2] <= _CONTACT_TOL and self.matches(hit[3], hit[0], hit[1]):
                return 0.0
            return None
        return height

    def fit_ankle(self, detector, bone, config, budget):
        """Bounded pitch search. Check the actual mesh again at each candidate."""
        start = bone.rotation_quaternion.copy()
        axis = config.phase3_rotation_axis
        current = _get_bone_angle_around_axis(bone, axis)
        initial = self.gap(detector)
        if initial is None or budget <= 0:
            return None
        for limit in (config.phase3_min_angle, config.phase3_max_angle):
            lo, hi = 0.0, min(budget, max(-budget, limit - current))
            for iteration in range(8):
                angle = hi if iteration == 0 else (lo + hi) / 2
                if not config.phase3_min_angle <= current + angle <= config.phase3_max_angle:
                    break
                bone.rotation_quaternion = start @ Quaternion(axis, angle)
                bpy.context.view_layer.update()
                gap = self.gap(detector)
                if gap == 0.0:
                    return angle
                if gap is None or gap * initial < 0:
                    hi = angle
                elif iteration == 0:
                    break
                else:
                    lo = angle
        return None


def _lowest_vertex(mesh, indices, normal):
    obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    world = obj.matrix_world
    vertices = obj.data.vertices
    return min((world @ vertices[i].co for i in indices), key=normal.dot)


def _foot_vertices(armature, feet):
    """Only SMPL-X feet qualify. Ankle skin weights include the heel."""
    for mesh in armature.children:
        if mesh.type != "MESH":
            continue
        obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        groups = {}
        for foot in feet:
            for name in (foot, foot.replace("_foot", "_ankle")):
                group = obj.vertex_groups.get(name)
                if group is not None:
                    groups[group.index] = foot
        if not groups:
            continue
        indices = {foot: [] for foot in feet}
        for vertex in obj.data.vertices:
            weights = {}
            for g in vertex.groups:
                foot = groups.get(g.group)
                if foot:
                    weights[foot] = weights.get(foot, 0.0) + g.weight
            for foot, weight in weights.items():
                if weight >= 0.5:
                    indices[foot].append(vertex.index)
        for foot, ids in indices.items():
            if ids:
                yield foot, mesh, ids


# ============================================================================
# Collision Detector
# ============================================================================


@dataclass
class _RoomBoundary:
    """Authored world-space box. Its six overlapping exterior slabs form a union."""

    obj: bpy.types.Object
    lower: Vector
    upper: Vector
    outer_lower: Vector
    outer_upper: Vector

    @classmethod
    def read(cls, obj):
        data = json.loads(read_property(obj, "pb_room_boundary_v1"))
        keys = ("outer_lower", "room_lower", "room_upper", "outer_upper")
        bounds = [Vector(data[k]) for k in keys]
        if any(len(v) != 3 or not all(map(math.isfinite, v)) for v in bounds) or any(
            not a < b < c < d for a, b, c, d in zip(*bounds)
        ):
            raise ValueError("Invalid room boundary bounds")
        return cls(obj, bounds[1], bounds[2], bounds[0], bounds[3])

    def exit_hit(self, origin, direction, distance, radius=0.0):
        """First exit from the interior, even when the proxy is hidden from rays."""
        if any(p < lo or p > hi for p, lo, hi in zip(origin, self.lower, self.upper)):
            return None
        hit = None
        for axis, d in enumerate(direction):
            if abs(d) < 1e-8:
                continue
            wall = self.upper[axis] - radius if d > 0 else self.lower[axis] + radius
            # Already inside the margin: allow escape, block further approach.
            travel = max(0.0, (wall - origin[axis]) / d)
            if travel <= distance:
                distance = travel
                normal = Vector((0, 0, 0))
                normal[axis] = -1 if d > 0 else 1
                hit = origin + direction * travel, normal
        return hit

    def penetration(self, point):
        if any(not a < p < b for a, p, b in zip(self.outer_lower, point, self.outer_upper)):
            return None
        target = Vector(
            tuple(max(a, min(p, b)) for a, p, b in zip(self.lower, point, self.upper))
        )
        escape = target - point
        if escape.length <= _POINT_EPS:
            return None
        return target, escape.normalized(), escape.length, self.obj


class _CollisionDetector:
    """Internal class for BVH-based collision detection."""

    def __init__(
        self,
        scene_meshes: List[bpy.types.Object],
        exclude_meshes: Optional[Set[bpy.types.Object]] = None,
    ):
        self.scene_meshes = scene_meshes
        self.exclude_meshes = exclude_meshes or set()
        self.supports: Dict[str, _FootSupport] = {}
        self.bvh_trees: Dict[str, Tuple] = {}
        self._build_bvh_trees()

    def _build_bvh_trees(self):
        depsgraph = bpy.context.evaluated_depsgraph_get()

        self.bvh_trees.clear()
        self.rooms: Dict[str, _RoomBoundary] = {}
        # Evaluated local geometry is shared, placement and parity keys are not.
        # Only managed placements can share immutable local trees across solves.
        local_trees = {}
        for mesh_obj in self.scene_meshes:
            source = mesh_obj.source if isinstance(mesh_obj, Placement) else mesh_obj
            if source in self.exclude_meshes or source.type != "MESH":
                continue
            if read_property(source, "pb_room_boundary_v1") is not None:
                self.rooms[mesh_obj.name] = _RoomBoundary.read(source)
                continue
            mesh = source.evaluated_get(depsgraph).data
            key = mesh.as_pointer()
            if key not in local_trees:
                try:
                    cache = mesh_obj.cache if isinstance(mesh_obj, Placement) else None
                    if cache is None:
                        local_trees[key] = BVHTree.FromObject(source, depsgraph)
                    else:
                        local_trees[key] = cache.trees.get(
                            key, max(1, len(mesh.loop_triangles)),
                            lambda: BVHTree.FromObject(source, depsgraph),
                        )
                except Exception as exc:
                    logger.warning("Cannot build collision BVH for %r: %s", source.name, exc)
                    local_trees[key] = None
            bvh = local_trees[key]
            if bvh is None:
                continue
            matrix_world = mesh_obj.matrix_world.copy()
            matrix_world_inv = matrix_world.inverted()
            # Use inverse-transpose for correct normal transformation
            # under non-uniform scale.
            normal_matrix = matrix_world_inv.to_3x3().transposed()
            self.bvh_trees[mesh_obj.name] = (
                bvh,
                mesh_obj,
                matrix_world,
                matrix_world_inv,
                normal_matrix,
            )

    def rebuild(self):
        """Rebuild BVH trees from current mesh state.

        Call this between resolution iterations when scene geometry may
        have changed (e.g. deforming meshes driven by the armature).
        """
        # Only the rig moves during a solve. SDK scene placements are a frozen
        # snapshot. Raw Blender inputs still support externally driven geometry.
        if not any(isinstance(obj, Placement) for obj in self.scene_meshes):
            self._build_bvh_trees()

    def bind_supports(self, armature, feet, vertices=None):
        if not feet:
            return
        if vertices is None:
            vertices = _foot_vertices(armature, feet)
        for foot, mesh, indices in vertices:
            sole = _lowest_vertex(mesh, indices, Vector((0, 0, 1)))
            hit = self.find_nearest(sole)
            if hit is None:
                continue
            point, normal, distance, obj = hit
            if isinstance(obj, Placement) and obj.collision_only:
                continue
            if normal.z >= 0.7 and distance <= _CONTACT_TOL:
                support = _FootSupport(obj, point, normal, mesh, indices)
                if support.gap(self) == 0.0:
                    self.supports[foot] = support

    def find_nearest(
        self, point: Vector, support: Optional[_FootSupport] = None
    ) -> Optional[Tuple[Vector, Vector, float, bpy.types.Object]]:
        # An exterior point must return to the room even when furniture or
        # window glass is closer than the permitted interior.
        for room in self.rooms.values():
            violation = room.penetration(point)
            if violation is not None:
                return violation
        closest_result = None
        closest_distance = float("inf")

        for mesh_name, (
            bvh,
            mesh_obj,
            matrix_world,
            matrix_world_inv,
            normal_matrix,
        ) in self.bvh_trees.items():
            local_point = matrix_world_inv @ point

            nearest_loc, nearest_norm, _, _ = bvh.find_nearest(local_point)

            if nearest_loc is not None:
                world_nearest = matrix_world @ nearest_loc
                # Use world-space distance for cross-mesh comparison so
                # non-uniform scale doesn't skew the closest-mesh selection.
                world_dist = (world_nearest - point).length

                if world_dist < closest_distance:
                    world_normal = (normal_matrix @ nearest_norm).normalized()
                    # Ignore only the exterior of this foot's support. Keep
                    # searching so it cannot mask a second, nearby obstacle.
                    if (
                        support is not None
                        and support.matches(mesh_obj, world_nearest, world_normal)
                        and (point - world_nearest).dot(world_normal) >= 0
                    ):
                        continue
                    closest_result = (
                        world_nearest,
                        world_normal,
                        world_dist,
                        mesh_obj,
                    )
                    closest_distance = world_dist

        return closest_result

    def ray_cast_inside(
        self,
        point: Vector,
        mesh_obj_name: str,
        num_rays: int = 3,
    ) -> bool:
        """Test if *point* is inside the named mesh using ray-cast parity.

        For each of *num_rays* directions a ray is cast both **forward**
        and **backward**.  A direction only votes "inside" when *both*
        half-rays record an odd number of surface crossings.  This rejects
        open / single-face meshes where one half-ray sees a crossing but
        the opposite does not.

        Multiple directions with a majority vote further reduce false
        positives from edge/vertex hits.
        """
        if mesh_obj_name in self.rooms:
            return self.rooms[mesh_obj_name].penetration(point) is not None
        if mesh_obj_name not in self.bvh_trees:
            return False

        bvh, mesh_obj, matrix_world, matrix_world_inv, _ = self.bvh_trees[
            mesh_obj_name
        ]
        local_point = matrix_world_inv @ point

        # Directions chosen to be non-axis-aligned to minimise edge hits.
        ray_directions = [
            Vector((0.5773, 0.5773, 0.5773)),   # (1,1,1) normalised
            Vector((-0.7071, 0.7071, 0.0)),      # (-1,1,0) normalised
            Vector((0.0, -0.4472, 0.8944)),      # (0,-1,2) normalised
        ]

        def _count_crossings(origin: Vector, direction: Vector) -> int:
            crossings = 0
            pos = origin.copy()
            for _ in range(64):  # safety cap
                hit_loc, _, _, _ = bvh.ray_cast(pos, direction)
                if hit_loc is None:
                    break
                crossings += 1
                pos = hit_loc + direction * 1e-5
            return crossings

        inside_votes = 0
        for direction in ray_directions[:num_rays]:
            fwd = _count_crossings(local_point, direction)
            bwd = _count_crossings(local_point, -direction)
            # Both half-rays must see odd crossings (truly enclosed).
            if fwd % 2 == 1 and bwd % 2 == 1:
                inside_votes += 1

        return inside_votes > num_rays // 2


# ============================================================================
# Utility Functions
# ============================================================================


def _resolve_bone_name(armature: bpy.types.Object, generic_name: str) -> Optional[str]:
    """Resolve generic bone name to actual bone name in armature."""
    if generic_name in armature.pose.bones:
        return generic_name

    alternatives = _BONE_NAME_ALTERNATIVES.get(generic_name, [])
    for alt_name in alternatives:
        if alt_name in armature.pose.bones:
            return alt_name

    generic_lower = generic_name.lower().replace("_", "")
    for bone in armature.pose.bones:
        if bone.name.lower().replace("_", "") == generic_lower:
            return bone.name
        if generic_lower in bone.name.lower().replace("_", ""):
            return bone.name

    return None


def _get_bone_world_transform(
    armature: bpy.types.Object, bone_name: str
) -> Tuple[Vector, Vector, Matrix]:
    """Get bone head, tail, and matrix in world space."""
    pose_bone = armature.pose.bones[bone_name]
    head_world = armature.matrix_world @ pose_bone.head
    tail_world = armature.matrix_world @ pose_bone.tail
    bone_matrix_world = armature.matrix_world @ pose_bone.matrix
    return head_world, tail_world, bone_matrix_world


def _generate_sample_points(
    armature: bpy.types.Object,
    bone_name: str,
    num_length_samples: int,
    num_radial_samples: int,
    bone_radius: float,
) -> List[Vector]:
    """Generate sample points along and around a bone."""
    head_world, tail_world, _ = _get_bone_world_transform(armature, bone_name)

    bone_vector = tail_world - head_world
    bone_direction = bone_vector.normalized()

    if abs(bone_direction.z) < 0.9:
        perp1 = bone_direction.cross(Vector((0, 0, 1))).normalized()
    else:
        perp1 = bone_direction.cross(Vector((1, 0, 0))).normalized()
    perp2 = bone_direction.cross(perp1).normalized()

    sample_points = []

    for i in range(num_length_samples):
        t = (i + 0.5) / num_length_samples
        center_point = head_world + bone_vector * t
        sample_points.append(center_point.copy())

        for j in range(num_radial_samples):
            angle = (2 * math.pi * j) / num_radial_samples
            offset = (perp1 * math.cos(angle) + perp2 * math.sin(angle)) * bone_radius
            sample_points.append(center_point + offset)

    return sample_points


def _is_point_inside_mesh(
    point: Vector, detector: _CollisionDetector, support: Optional[_FootSupport] = None
) -> Tuple[
    bool,
    Optional[Vector],
    Optional[Vector],
    Optional[float],
    Optional[bpy.types.Object],
]:
    """
    Check if a point is inside any mesh.

    Uses a two-stage test:
      1. Fast normal-dot heuristic (surface normal vs point-to-surface vector).
      2. Ray-cast parity validation — confirms the heuristic result by
         counting surface intersections.  This handles open / non-manifold
         meshes that confuse the normal-dot test.

    Returns:
        (is_inside, nearest_surface_point, surface_normal, distance, mesh_object)
        surface_normal always points OUTWARD from the mesh.
    """
    nearest = detector.find_nearest(point, support)

    if nearest is None:
        return (False, None, None, None, None)

    nearest_point, nearest_normal, distance, mesh_obj = nearest

    # Vector from nearest surface point to our sample point
    to_point = point - nearest_point

    if to_point.length < 0.0001:
        # Point is exactly on surface
        return (False, nearest_point, nearest_normal, distance, mesh_obj)

    to_point_normalized = to_point.normalized()

    # --- Stage 1: normal-dot heuristic (fast) ---
    # If normal points AWAY from our point, heuristic says we're INSIDE.
    heuristic_inside = nearest_normal.dot(to_point_normalized) < 0

    # --- Stage 2: ray-cast parity (robust) ---
    # Only pay the cost of ray casting when the heuristic says "inside".
    if heuristic_inside:
        is_inside = detector.ray_cast_inside(point, mesh_obj.name)
    else:
        is_inside = False

    return (is_inside, nearest_point, nearest_normal, distance, mesh_obj)


def _filter_nearby_collisions(
    collisions: List[CollisionInfo], min_distance: float
) -> List[CollisionInfo]:
    """Filter nearby collisions, keeping deepest penetrations."""
    if not collisions:
        return []

    sorted_collisions = sorted(
        collisions,
        key=lambda c: (c.is_inside, round(c.penetration_depth / _POINT_EPS)),
        reverse=True,
    )
    filtered = []

    for collision in sorted_collisions:
        too_close = any(
            (collision.point - kept.point).length < min_distance - _POINT_EPS
            for kept in filtered
        )
        if not too_close:
            filtered.append(collision)

    return filtered


def _max_penetration(collisions: List[CollisionInfo], *, hard_only: bool = False) -> float:
    """Return the maximum penetration depth from a collision list."""
    if hard_only:
        collisions = [collision for collision in collisions if collision.is_inside]
    if not collisions:
        return 0.0
    return max(float(collision.penetration_depth) for collision in collisions)


def _partition_collisions_by_hardness(
    collisions: List[CollisionInfo],
) -> Tuple[List[CollisionInfo], List[CollisionInfo]]:
    """Split collisions into hard penetrations and margin-only contacts."""
    hard = [collision for collision in collisions if collision.is_inside]
    margin = [collision for collision in collisions if not collision.is_inside]
    return hard, margin


def _detect_bone_collisions(
    armature: bpy.types.Object,
    bone_name: str,
    detector: _CollisionDetector,
    num_length_samples: int,
    num_radial_samples: int,
    bone_radius: float,
    collision_margin: float,
) -> List[CollisionInfo]:
    """
    Detect collisions for a specific bone using find_nearest.

    This method reliably detects both surface collisions and deep penetrations.
    """
    collisions = []
    detection_radius = bone_radius + collision_margin

    sample_points = _generate_sample_points(
        armature, bone_name, num_length_samples, num_radial_samples, bone_radius
    )

    for point in sample_points:
        is_inside, nearest_point, nearest_normal, distance, mesh_obj = (
            _is_point_inside_mesh(point, detector, detector.supports.get(bone_name))
        )

        if nearest_point is None:
            continue

        if is_inside:
            # Point is INSIDE mesh - this is a penetration
            # Penetration depth = distance to surface + bone radius
            penetration_depth = distance + bone_radius
            collisions.append(
                CollisionInfo(
                    point=nearest_point,
                    normal=nearest_normal,  # Points outward - direction to escape
                    penetration_depth=penetration_depth,
                    bone_name=bone_name,
                    mesh_object=mesh_obj,
                    is_inside=True,
                )
            )
        elif distance < detection_radius:
            # Point is outside but close to surface - surface collision
            penetration_depth = detection_radius - distance
            collisions.append(
                CollisionInfo(
                    point=nearest_point,
                    normal=nearest_normal,
                    penetration_depth=penetration_depth,
                    bone_name=bone_name,
                    mesh_object=mesh_obj,
                    is_inside=False,
                )
            )

    return _filter_nearby_collisions(collisions, bone_radius)


def _calculate_escape_rotation(
    collisions: List[CollisionInfo],
    joint_position: Vector,
    point_to_move: Vector,
    max_angle: float,
) -> Tuple[Vector, float]:
    """
    Calculate rotation axis and SIGNED angle to move point out of collision.

    The rotation direction is deterministic based on geometry.

    Args:
        collisions: List of collision info with surface normals
        joint_position: Position of the joint to rotate around
        point_to_move: The point we want to move out of collision
        max_angle: Maximum rotation angle allowed

    Returns:
        (rotation_axis, signed_rotation_angle)
    """
    if not collisions:
        return Vector((1, 0, 0)), 0.0

    # Calculate weighted average escape direction from collision normals
    escape_direction = Vector((0, 0, 0))
    total_weight = 0.0
    max_penetration = 0.0

    for collision in collisions:
        weight = collision.penetration_depth
        # Normal points outward from mesh = escape direction
        escape_direction += collision.normal * weight
        total_weight += weight
        max_penetration = max(max_penetration, collision.penetration_depth)

    if total_weight < 0.0001:
        return Vector((1, 0, 0)), 0.0

    escape_direction /= total_weight

    if escape_direction.length < 0.0001:
        return Vector((1, 0, 0)), 0.0

    escape_direction.normalize()

    # Lever arm from joint to the point we want to move
    lever_arm = point_to_move - joint_position

    if lever_arm.length < 0.0001:
        return Vector((1, 0, 0)), 0.0

    # Rotation axis is perpendicular to both lever arm and escape direction
    rotation_axis = lever_arm.cross(escape_direction)

    if rotation_axis.length < 0.001:
        # Lever arm is parallel to escape direction
        # Pick an arbitrary perpendicular axis
        if abs(lever_arm.z) < 0.9:
            rotation_axis = lever_arm.cross(Vector((0, 0, 1)))
        else:
            rotation_axis = lever_arm.cross(Vector((1, 0, 0)))

    rotation_axis.normalize()

    # Determine rotation sign:
    # Positive rotation around axis moves point in direction: axis × lever_arm
    movement_direction = rotation_axis.cross(lever_arm).normalized()

    # If movement_direction aligns with escape_direction, use positive rotation
    # Otherwise, flip axis to make positive rotation correct
    if movement_direction.dot(escape_direction) < 0:
        rotation_axis = -rotation_axis

    # Calculate rotation magnitude based on penetration
    avg_penetration = total_weight / len(collisions)
    penetration_factor = max(max_penetration, avg_penetration * 1.5)

    # Scale factor: converts penetration distance to rotation angle
    rotation_angle = min(penetration_factor * 15, max_angle)

    # Ensure minimum meaningful rotation
    min_rotation = max_angle * 0.15
    rotation_angle = max(rotation_angle, min_rotation)

    return rotation_axis, rotation_angle


def _apply_bone_rotation(
    armature: bpy.types.Object,
    bone_name: str,
    rotation_axis_world: Vector,
    rotation_angle: float,
) -> bool:
    """Apply rotation to a pose bone."""
    if bone_name not in armature.pose.bones:
        return False

    pose_bone = armature.pose.bones[bone_name]
    bone_matrix_world = armature.matrix_world @ pose_bone.matrix
    bone_matrix_inv = bone_matrix_world.inverted()

    local_axis = (bone_matrix_inv.to_3x3() @ rotation_axis_world).normalized()
    rotation_quat = Quaternion(local_axis, rotation_angle)

    if pose_bone.rotation_mode == "QUATERNION":
        pose_bone.rotation_quaternion = rotation_quat @ pose_bone.rotation_quaternion
    else:
        current_euler = pose_bone.rotation_euler.copy()
        current_quat = current_euler.to_quaternion()
        new_quat = rotation_quat @ current_quat
        pose_bone.rotation_euler = new_quat.to_euler(pose_bone.rotation_mode)

    return True


def _get_bone_angle_around_axis(
    pose_bone: bpy.types.PoseBone,
    axis: Tuple[float, float, float],
) -> float:
    """
    Get current rotation angle around specified local axis.

    Args:
        pose_bone: PoseBone to query
        axis: Local axis as (x, y, z) tuple

    Returns:
        Signed angle in radians
    """
    quat = pose_bone.rotation_quaternion

    # Identity or near-identity quaternion
    if abs(quat.angle) < 1e-6:
        return 0.0

    axis_vec = Vector(axis).normalized()
    rot_axis = quat.axis.normalized()

    # Project rotation onto desired axis
    alignment = rot_axis.dot(axis_vec)

    return quat.angle * alignment


def _rotate_bone_local(
    pose_bone: bpy.types.PoseBone,
    axis: Tuple[float, float, float],
    angle: float,
):
    """
    Rotate bone around a local axis by given angle.

    Args:
        pose_bone: PoseBone to rotate
        axis: Local axis as (x, y, z) tuple
        angle: Rotation angle in radians
    """
    rot_quat = Quaternion(Vector(axis).normalized(), angle)
    pose_bone.rotation_quaternion = rot_quat @ pose_bone.rotation_quaternion


def _clamp_bone_rotation(
    armature: bpy.types.Object,
    bone_name: str,
    min_angle: float,
    max_angle: float,
    rotation_axis: Tuple[float, float, float],
) -> float:
    """
    Clamp bone rotation around local axis to specified limits.

    Args:
        armature: Armature object
        bone_name: Name of bone to clamp
        min_angle: Minimum allowed angle in radians
        max_angle: Maximum allowed angle in radians
        rotation_axis: Local axis as (x, y, z) tuple

    Returns:
        Amount of clamping applied in radians
    """
    if bone_name not in armature.pose.bones:
        return 0.0

    pose_bone = armature.pose.bones[bone_name]

    current_angle = _get_bone_angle_around_axis(pose_bone, rotation_axis)
    clamped_angle = max(min_angle, min(max_angle, current_angle))
    clamp_amount = abs(clamped_angle - current_angle)

    if clamp_amount > 0.001:
        delta = clamped_angle - current_angle
        _rotate_bone_local(pose_bone, rotation_axis, delta)

    return clamp_amount


# ============================================================================
# Main Collision Solver Class
# ============================================================================


class CollisionSolver:
    """
    Collision detection and resolution for SMPL armatures.

    Uses a hierarchical approach:
    - Phase 1: Extract joint from mesh by rotating parent bone
    - Phase 2: Extract child bones by rotating around the (now free) joint

    Attributes:
        armature: The Blender armature object.
        exclude_mesh: Optional mesh to exclude from collision checks.

    Example:
        solver = CollisionSolver(armature, exclude_mesh=smpl_mesh)
        results = solver.resolve(scene_meshes, limbs=['left_arm'])
    """

    def __init__(
        self,
        armature: bpy.types.Object,
        exclude_mesh: Optional[bpy.types.Object] = None,
    ):
        if armature.type != "ARMATURE":
            raise ValueError(f"Expected armature, got {armature.type}")

        self.armature = armature
        self.exclude_mesh = exclude_mesh
        self._limb_configs: Dict[str, LimbConfig] = {}

        self._ensure_quaternion_mode()  # ADD THIS LINE
        self._initialize_limb_configs()

    def _ensure_quaternion_mode(self):
        """Set all pose bones to quaternion rotation mode."""
        for bone in self.armature.pose.bones:
            bone.rotation_mode = "QUATERNION"

    def _initialize_limb_configs(self):
        """Initialize limb configurations with resolved bone names."""
        for limb_name, config in _DEFAULT_LIMB_CONFIGS.items():
            # Resolve all bone names
            resolved_parent = _resolve_bone_name(self.armature, config.parent_bone)
            resolved_parent_joint = _resolve_bone_name(
                self.armature, config.parent_joint
            )
            resolved_child = _resolve_bone_name(self.armature, config.child_bone)
            resolved_child_joint = _resolve_bone_name(self.armature, config.child_joint)
            resolved_end = (
                _resolve_bone_name(self.armature, config.end_bone)
                if config.end_bone
                else None
            )
            resolved_cleanup = (
                _resolve_bone_name(self.armature, config.cleanup_bone)
                if getattr(config, "cleanup_bone", None)
                else None
            )

            if limb_name == "left_leg":
                resolved_foot = _resolve_bone_name(self.armature, "left_foot")
                resolved_ankle = _resolve_bone_name(self.armature, "left_ankle")
                if resolved_foot:
                    resolved_end = resolved_foot
                if resolved_ankle:
                    resolved_cleanup = resolved_ankle
            elif limb_name == "right_leg":
                resolved_foot = _resolve_bone_name(self.armature, "right_foot")
                resolved_ankle = _resolve_bone_name(self.armature, "right_ankle")
                if resolved_foot:
                    resolved_end = resolved_foot
                if resolved_ankle:
                    resolved_cleanup = resolved_ankle

            # Need at minimum: parent_bone and child_bone
            if resolved_parent and resolved_child:
                self._limb_configs[limb_name] = LimbConfig(
                    parent_bone=resolved_parent,
                    parent_joint=resolved_parent_joint or config.parent_joint,
                    child_bone=resolved_child,
                    child_joint=resolved_child_joint or config.child_joint,
                    end_bone=resolved_end,
                    cleanup_bone=resolved_cleanup or resolved_end,
                    parent_min_angle=config.parent_min_angle,
                    parent_max_angle=config.parent_max_angle,
                    parent_rotation_axis=config.parent_rotation_axis,
                    child_min_angle=config.child_min_angle,
                    child_max_angle=config.child_max_angle,
                    child_rotation_axis=config.child_rotation_axis,
                    phase3_min_angle=getattr(config, "phase3_min_angle", config.child_min_angle),
                    phase3_max_angle=getattr(config, "phase3_max_angle", config.child_max_angle),
                    phase3_rotation_axis=getattr(config, "phase3_rotation_axis", config.child_rotation_axis),
                    parent_bone_radius=config.parent_bone_radius,
                    child_bone_radius=config.child_bone_radius,
                    end_bone_radius=config.end_bone_radius,
                )

    def get_available_limbs(self) -> List[str]:
        """
        Get limb names that have valid bone mappings.

        Returns:
            List of limb names available for collision resolution.
        """
        return list(self._limb_configs.keys())

    def get_armature_bones(self) -> List[str]:
        """
        Get all bone names in the armature.

        Returns:
            List of bone names.
        """
        return [bone.name for bone in self.armature.pose.bones]

    def set_limb_config(
        self,
        limb_name: str,
        parent_bone: str,
        parent_joint: str,
        child_bone: str,
        child_joint: str,
        end_bone: Optional[str] = None,
        parent_min_angle: float = -45.0,
        parent_max_angle: float = 45.0,
        parent_rotation_axis: Tuple[float, float, float] = (1, 0, 0),
        child_min_angle: float = 0.0,
        child_max_angle: float = 150.0,
        child_rotation_axis: Tuple[float, float, float] = (1, 0, 0),
        cleanup_bone: Optional[str] = None,
        phase3_min_angle: float = -45.0,
        phase3_max_angle: float = 45.0,
        phase3_rotation_axis: Tuple[float, float, float] = (1, 0, 0),
        parent_bone_radius: Optional[float] = None,
        child_bone_radius: Optional[float] = None,
        end_bone_radius: Optional[float] = None,
    ):
        """
        Manually configure a limb for collision resolution.

        Args:
            limb_name: Identifier for this limb.
            parent_bone: Upper bone of the limb.
            parent_joint: Bone above the parent (rotation pivot for phase 1).
            child_bone: Lower bone of the limb.
            child_joint: Joint connecting parent and child.
            end_bone: Optional end effector bone.
            parent_min_angle: Minimum parent rotation (degrees).
            parent_max_angle: Maximum parent rotation (degrees).
            parent_rotation_axis: Local rotation axis as (x, y, z) tuple.
            child_min_angle: Minimum child rotation (degrees).
            child_max_angle: Maximum child rotation (degrees).
            child_rotation_axis: Local rotation axis as (x, y, z) tuple.
            cleanup_bone: Bone rotated during end-effector cleanup.
            phase3_min_angle: Minimum cleanup-bone rotation (degrees).
            phase3_max_angle: Maximum cleanup-bone rotation (degrees).
            phase3_rotation_axis: Local cleanup rotation axis as (x, y, z) tuple.
            parent_bone_radius: Collision radius for parent bone (meters).
                Falls back to the global bone_radius when None.
            child_bone_radius: Collision radius for child bone (meters).
            end_bone_radius: Collision radius for end bone (meters).
        """
        self._limb_configs[limb_name] = LimbConfig(
            parent_bone=parent_bone,
            parent_joint=parent_joint,
            child_bone=child_bone,
            child_joint=child_joint,
            end_bone=end_bone,
            cleanup_bone=cleanup_bone,
            parent_min_angle=math.radians(parent_min_angle),
            parent_max_angle=math.radians(parent_max_angle),
            parent_rotation_axis=parent_rotation_axis,
            child_min_angle=math.radians(child_min_angle),
            child_max_angle=math.radians(child_max_angle),
            child_rotation_axis=child_rotation_axis,
            phase3_min_angle=math.radians(phase3_min_angle),
            phase3_max_angle=math.radians(phase3_max_angle),
            phase3_rotation_axis=phase3_rotation_axis,
            parent_bone_radius=parent_bone_radius,
            child_bone_radius=child_bone_radius,
            end_bone_radius=end_bone_radius,
        )

    def _detector(self, scene_meshes, limbs, seated=None):
        excluded = {self.exclude_mesh} if self.exclude_mesh else set()
        detector = _CollisionDetector(scene_meshes, excluded)
        feet = []
        for side in ("left", "right"):
            limb = side + "_leg"
            cfg = self._limb_configs.get(limb)
            if (
                limb in limbs and cfg and cfg.end_bone == side + "_foot"
                and cfg.cleanup_bone == side + "_ankle"
            ):
                feet.append(cfg.end_bone)
        if seated is not None:
            # Test proposed foot fits against the same scene BVHs before binding
            # the resulting contacts. Avoid building a second set of trees.
            def hard_hits(side):
                cfg = self._limb_configs[side + "_leg"]
                depths = {}
                for bone, radius in (
                    (cfg.child_bone, cfg.child_bone_radius),
                    (cfg.end_bone, cfg.end_bone_radius),
                ):
                    for c in _detect_bone_collisions(
                        self.armature, bone, detector, 5, 8, radius or 0.05, 0.0
                    ):
                        if c.is_inside:
                            key = (bone, c.mesh_object.name)
                            depths[key] = max(depths.get(key, 0), c.penetration_depth)
                return depths

            seated.fit(hard_hits)
        detector.bind_supports(self.armature, feet, seated.vertices if seated else None)
        return detector

    def detect(
        self,
        scene_meshes: List[bpy.types.Object],
        limbs: Optional[List[str]] = None,
        collision_margin: float = 0.01,
        bone_radius: float = 0.05,
        num_length_samples: int = 5,
        num_radial_samples: int = 8,
    ) -> Dict[str, List[CollisionInfo]]:
        """
        Detect collisions without resolving them.

        Args:
            scene_meshes: Mesh objects to check collisions against.
            limbs: Limb names to check. If None, checks all available.
            collision_margin: Additional collision margin (meters).
            bone_radius: Default bone radius (meters).  Overridden by
                per-bone radii in LimbConfig when available.
            num_length_samples: Sample points along bone length.
            num_radial_samples: Sample points around bone circumference.

        Returns:
            Dict mapping limb names to lists of CollisionInfo objects.
        """
        if limbs is None:
            limbs = self.get_available_limbs()
        detector = self._detector(scene_meshes, limbs)
        results: Dict[str, List[CollisionInfo]] = {}

        for limb_name in limbs:
            if limb_name not in self._limb_configs:
                continue

            config = self._limb_configs[limb_name]
            collisions = []

            # Use per-bone radius from config, falling back to global default
            child_radius = config.child_bone_radius or bone_radius
            end_radius = config.end_bone_radius or bone_radius

            # Check child bone (e.g., shin/forearm)
            if config.child_bone in self.armature.pose.bones:
                collisions.extend(
                    _detect_bone_collisions(
                        self.armature,
                        config.child_bone,
                        detector,
                        num_length_samples,
                        num_radial_samples,
                        child_radius,
                        collision_margin,
                    )
                )

            # Check end bone (e.g., foot/hand)
            if config.end_bone and config.end_bone in self.armature.pose.bones:
                collisions.extend(
                    _detect_bone_collisions(
                        self.armature,
                        config.end_bone,
                        detector,
                        num_length_samples,
                        num_radial_samples,
                        end_radius,
                        collision_margin,
                    )
                )

            results[limb_name] = collisions

        return results

    def resolve(
        self,
        scene_meshes: List[bpy.types.Object],
        limbs: Optional[List[str]] = None,
        max_iterations: int = 10,
        max_angle_per_step: float = 5.0,
        max_total_angle: float = 45.0,
        collision_margin: float = 0.01,
        bone_radius: float = 0.05,
        num_length_samples: int = 5,
        num_radial_samples: int = 8,
        *,
        seated=None,
    ) -> Dict[str, CollisionResolutionResult]:
        """
        Resolve collisions by adjusting joint rotations hierarchically.

        Phase 1: If the child joint is inside mesh, rotate parent bone to extract it.
        Phase 2: Rotate child bone to extract child bone and end bone from mesh.

        Args:
            scene_meshes: Mesh objects to check collisions against.
            limbs: Limb names to process. If None, processes all available.
            max_iterations: Maximum iterations per phase.
            max_angle_per_step: Maximum rotation per iteration (degrees).
            max_total_angle: Maximum total rotation allowed per phase (degrees).
            collision_margin: Additional collision margin (meters).
            bone_radius: Default bone radius (meters).  Overridden by
                per-bone radii in LimbConfig when available.
            num_length_samples: Sample points along bone length.
            num_radial_samples: Sample points around bone circumference.

        Returns:
            Dict mapping limb names to CollisionResolutionResult objects.
        """
        max_step_rad = math.radians(max_angle_per_step)
        max_total_rad = math.radians(max_total_angle)

        if limbs is None:
            limbs = self.get_available_limbs()
        detector = self._detector(scene_meshes, limbs, seated)
        results: Dict[str, CollisionResolutionResult] = {}

        for idx, limb_name in enumerate(limbs):
            # Rebuild BVH trees between limbs so that geometry changes
            # caused by resolving the previous limb are visible.
            if idx > 0:
                detector.rebuild()

            results[limb_name] = self._resolve_limb_hierarchical(
                limb_name,
                detector,
                max_iterations,
                max_step_rad,
                max_total_rad,
                collision_margin,
                bone_radius,
                num_length_samples,
                num_radial_samples,
            )

        bpy.context.view_layer.update()
        return results

    def _resolve_limb_hierarchical(
        self,
        limb_name: str,
        detector: _CollisionDetector,
        max_iterations: int,
        max_step_rad: float,
        max_total_rad: float,
        collision_margin: float,
        bone_radius: float,
        num_length_samples: int,
        num_radial_samples: int,
    ) -> CollisionResolutionResult:
        """
        Resolve collisions for a limb using hierarchical two-phase approach.

        Phase 1: Extract child joint from mesh (rotate parent bone)
        Phase 2: Extract child/end bones from mesh (rotate child bone)
        """
        result = CollisionResolutionResult()
        fallback_parent_budget_rad = min(math.radians(10.0), max_total_rad * 0.25)
        phase3_budget_rad = min(math.radians(12.0), max_total_rad * 0.3)

        if limb_name not in self._limb_configs:
            result.error_message = f"Unknown limb: {limb_name}"
            return result

        config = self._limb_configs[limb_name]
        cleanup_bone_name = config.cleanup_bone or config.end_bone or ""
        result.end_effector_bone_name = str(config.end_bone or cleanup_bone_name or "")

        # Validate required bones exist
        if config.parent_bone not in self.armature.pose.bones:
            result.error_message = f"Parent bone '{config.parent_bone}' not found"
            return result

        if config.child_bone not in self.armature.pose.bones:
            result.error_message = f"Child bone '{config.child_bone}' not found"
            return result

        support = detector.supports.get(config.end_bone)
        if support:
            joints = self.armature.pose.bones
            original = {
                name: joints[name].rotation_quaternion.copy()
                for name in (config.parent_bone, config.child_bone, cleanup_bone_name)
                if name in joints
            }

        # Snapshot initial child/end-bone collisions so we can log whether
        # the conservative solver actually improved the trapped end effector.
        initial_child_radius = config.child_bone_radius or bone_radius
        initial_child_collisions = _detect_bone_collisions(
            self.armature,
            config.child_bone,
            detector,
            num_length_samples,
            num_radial_samples,
            initial_child_radius,
            collision_margin,
        )
        result.child_bone_penetration_before = _max_penetration(
            initial_child_collisions,
            hard_only=True,
        )
        if config.end_bone and config.end_bone in self.armature.pose.bones:
            initial_end_radius = config.end_bone_radius or bone_radius
            initial_end_collisions = _detect_bone_collisions(
                self.armature,
                config.end_bone,
                detector,
                num_length_samples,
                num_radial_samples,
                initial_end_radius,
                collision_margin,
            )
        else:
            initial_end_collisions = []
        result.end_bone_penetration_before = _max_penetration(
            initial_end_collisions,
            hard_only=True,
        )

        # ========================================
        # PHASE 1: Extract child joint from mesh
        # ========================================

        phase1_rotation = 0.0
        phase1_iterations = 0
        bpy.context.view_layer.update()

        for iteration in range(max_iterations):
            phase1_iterations = iteration + 1

            # Get child joint position (head of child bone)
            child_joint_pos, _, _ = _get_bone_world_transform(
                self.armature, config.child_bone
            )

            # Check if child joint is inside mesh
            is_inside, nearest_point, surface_normal, distance, mesh_obj = (
                _is_point_inside_mesh(child_joint_pos, detector)
            )

            if not is_inside:
                # Joint is free, move to Phase 2
                break

            # Check rotation limit
            if abs(phase1_rotation) >= max_total_rad:
                break

            # Get parent bone head position for rotation pivot
            parent_head_pos, _, _ = _get_bone_world_transform(
                self.armature, config.parent_bone
            )

            # Create a "virtual collision" for the joint point
            joint_collision = CollisionInfo(
                point=nearest_point,
                normal=surface_normal,
                penetration_depth=distance,
                bone_name=config.child_bone,
                mesh_object=mesh_obj,
                is_inside=True,
            )

            # Calculate rotation to extract joint
            rotation_axis, rotation_angle = _calculate_escape_rotation(
                [joint_collision],
                parent_head_pos,  # Rotate around parent bone head
                child_joint_pos,  # Move the child joint
                max_step_rad,
            )

            # Check total rotation limit
            if abs(phase1_rotation + rotation_angle) > max_total_rad:
                remaining = max_total_rad - abs(phase1_rotation)
                if remaining > 0.001:
                    rotation_angle = math.copysign(remaining, rotation_angle)
                else:
                    break

            # Apply rotation to parent bone
            if not _apply_bone_rotation(
                self.armature, config.parent_bone, rotation_axis, rotation_angle
            ):
                result.error_message = f"Failed to rotate {config.parent_bone}"
                return result

            phase1_rotation += rotation_angle

            # Clamp rotation
            _clamp_bone_rotation(
                self.armature,
                config.parent_bone,
                config.parent_min_angle,
                config.parent_max_angle,
                config.parent_rotation_axis,
            )
            bpy.context.view_layer.update()

        result.phase1_rotation_applied = math.degrees(phase1_rotation)

        # ========================================
        # PHASE 2: Extract child bone and end bone
        # ========================================

        phase2_rotation = 0.0

        for iteration in range(max_iterations):
            result.iterations_used = phase1_iterations + iteration + 1

            # Collect bones to check
            bones_to_check = [config.child_bone]
            if config.end_bone and config.end_bone in self.armature.pose.bones:
                bones_to_check.append(config.end_bone)

            # Detect collisions on child bones (per-bone radius)
            child_radius = config.child_bone_radius or bone_radius
            end_radius = config.end_bone_radius or bone_radius
            all_collisions = []
            for bone_name in bones_to_check:
                r = child_radius if bone_name == config.child_bone else end_radius
                all_collisions.extend(
                    _detect_bone_collisions(
                        self.armature,
                        bone_name,
                        detector,
                        num_length_samples,
                        num_radial_samples,
                        r,
                        collision_margin,
                    )
                )

            if not all_collisions:
                result.resolved = True
                break

            # Check rotation limit
            if abs(phase2_rotation) >= max_total_rad:
                result.remaining_penetration = max(
                    c.penetration_depth for c in all_collisions
                )
                result.collision_points = [c.point for c in all_collisions]
                break

            # Get child joint position (pivot point for Phase 2)
            child_joint_pos, _, _ = _get_bone_world_transform(
                self.armature, config.child_bone
            )

            # Calculate centroid of collision points as the "point to move"
            collision_centroid = Vector((0, 0, 0))
            for c in all_collisions:
                collision_centroid += c.point
            collision_centroid /= len(all_collisions)

            # Calculate rotation
            rotation_axis, rotation_angle = _calculate_escape_rotation(
                all_collisions,
                child_joint_pos,  # Rotate around child joint (knee/elbow)
                collision_centroid,  # Move the collision area
                max_step_rad,
            )

            # Check total rotation limit
            if abs(phase2_rotation + rotation_angle) > max_total_rad:
                remaining = max_total_rad - abs(phase2_rotation)
                if remaining > 0.001:
                    rotation_angle = math.copysign(remaining, rotation_angle)
                else:
                    result.remaining_penetration = max(
                        c.penetration_depth for c in all_collisions
                    )
                    result.collision_points = [c.point for c in all_collisions]
                    break

            # Apply rotation to child bone
            if not _apply_bone_rotation(
                self.armature, config.child_bone, rotation_axis, rotation_angle
            ):
                result.error_message = f"Failed to rotate {config.child_bone}"
                return result

            phase2_rotation += rotation_angle

            # Clamp rotation
            _clamp_bone_rotation(
                self.armature,
                config.child_bone,
                config.child_min_angle,
                config.child_max_angle,
                config.child_rotation_axis,
            )
            bpy.context.view_layer.update()

        # Final conservative verification:
        # child and end bone must both be free of hard penetration.
        bpy.context.view_layer.update()
        detector.rebuild()
        child_radius = config.child_bone_radius or bone_radius
        final_child_collisions = _detect_bone_collisions(
            self.armature,
            config.child_bone,
            detector,
            num_length_samples,
            num_radial_samples,
            child_radius,
            collision_margin,
        )
        if config.end_bone and config.end_bone in self.armature.pose.bones:
            end_radius = config.end_bone_radius or bone_radius
            final_end_collisions = _detect_bone_collisions(
                self.armature,
                config.end_bone,
                detector,
                num_length_samples,
                num_radial_samples,
                end_radius,
                collision_margin,
            )
        else:
            final_end_collisions = []

        final_child_hard, final_child_margin = _partition_collisions_by_hardness(
            final_child_collisions
        )
        final_end_hard, final_end_margin = _partition_collisions_by_hardness(
            final_end_collisions
        )

        phase3_rotation = 0.0
        if (
            limb_name in {"left_leg", "right_leg"}
            and final_end_hard
            and cleanup_bone_name
            and cleanup_bone_name in self.armature.pose.bones
            and phase3_budget_rad > 0.001
        ):
            result.phase3_attempted = True
            cleanup_head_pos, cleanup_tail_pos, _ = _get_bone_world_transform(
                self.armature,
                cleanup_bone_name,
            )
            if config.end_bone and config.end_bone in self.armature.pose.bones:
                end_head_pos, end_tail_pos, _ = _get_bone_world_transform(
                    self.armature,
                    config.end_bone,
                )
                end_reference_point = (end_head_pos + end_tail_pos) * 0.5
            else:
                end_reference_point = (cleanup_head_pos + cleanup_tail_pos) * 0.5

            rotation_axis, rotation_angle = _calculate_escape_rotation(
                final_end_hard,
                cleanup_head_pos,
                end_reference_point,
                phase3_budget_rad,
            )
            if abs(rotation_angle) > 0.001 and _apply_bone_rotation(
                self.armature,
                cleanup_bone_name,
                rotation_axis,
                rotation_angle,
            ):
                phase3_rotation += rotation_angle
                _clamp_bone_rotation(
                    self.armature,
                    cleanup_bone_name,
                    getattr(config, "phase3_min_angle", config.child_min_angle),
                    getattr(config, "phase3_max_angle", config.child_max_angle),
                    getattr(config, "phase3_rotation_axis", config.child_rotation_axis),
                )
                bpy.context.view_layer.update()
                detector.rebuild()
                final_child_collisions = _detect_bone_collisions(
                    self.armature,
                    config.child_bone,
                    detector,
                    num_length_samples,
                    num_radial_samples,
                    child_radius,
                    collision_margin,
                )
                final_end_collisions = _detect_bone_collisions(
                    self.armature,
                    config.end_bone,
                    detector,
                    num_length_samples,
                    num_radial_samples,
                    end_radius,
                    collision_margin,
                )
                final_child_hard, final_child_margin = _partition_collisions_by_hardness(
                    final_child_collisions
                )
                final_end_hard, final_end_margin = _partition_collisions_by_hardness(
                    final_end_collisions
                )

        # One small extra parent-bone assist remains available as a secondary
        # fallback after the dedicated end-effector cleanup stage.
        if final_end_hard and fallback_parent_budget_rad > 0.001:
            result.parent_fallback_used = True
            parent_head_pos, _, _ = _get_bone_world_transform(
                self.armature, config.parent_bone
            )
            end_head_pos, end_tail_pos, _ = _get_bone_world_transform(
                self.armature,
                config.end_bone,
            )
            end_reference_point = (end_head_pos + end_tail_pos) * 0.5
            rotation_axis, rotation_angle = _calculate_escape_rotation(
                final_end_hard,
                parent_head_pos,
                end_reference_point,
                fallback_parent_budget_rad,
            )
            if abs(rotation_angle) > 0.001 and _apply_bone_rotation(
                self.armature,
                config.parent_bone,
                rotation_axis,
                rotation_angle,
            ):
                phase1_rotation += rotation_angle
                _clamp_bone_rotation(
                    self.armature,
                    config.parent_bone,
                    config.parent_min_angle,
                    config.parent_max_angle,
                    config.parent_rotation_axis,
                )
                bpy.context.view_layer.update()
                detector.rebuild()
                final_child_collisions = _detect_bone_collisions(
                    self.armature,
                    config.child_bone,
                    detector,
                    num_length_samples,
                    num_radial_samples,
                    child_radius,
                    collision_margin,
                )
                final_end_collisions = _detect_bone_collisions(
                    self.armature,
                    config.end_bone,
                    detector,
                    num_length_samples,
                    num_radial_samples,
                    end_radius,
                    collision_margin,
                )
                final_child_hard, final_child_margin = _partition_collisions_by_hardness(
                    final_child_collisions
                )
                final_end_hard, final_end_margin = _partition_collisions_by_hardness(
                    final_end_collisions
                )

        if support and support.gap(detector) != 0.0:
            # Only the ankle can move here. Never shift the entire actor or
            # accept a correction that sinks a previously planted foot.
            angle = support.fit_ankle(
                detector, joints[cleanup_bone_name], config,
                max(0.0, phase3_budget_rad - abs(phase3_rotation)),
            )
            if angle is not None:
                candidate = _detect_bone_collisions(
                    self.armature, config.end_bone, detector, num_length_samples,
                    num_radial_samples, end_radius, collision_margin,
                )
                if any(c.is_inside for c in candidate):
                    angle = None
            if angle is None:
                for name, rotation in original.items():
                    joints[name].rotation_quaternion = rotation
                bpy.context.view_layer.update()
                result.support_rollback = True
                phase1_rotation = phase2_rotation = phase3_rotation = 0.0
                final_child_collisions = initial_child_collisions
                final_end_collisions = initial_end_collisions
                logger.warning(
                    "Restored %s for foot contact. Residual hard collision: %s",
                    limb_name, any(c.is_inside for c in initial_child_collisions + initial_end_collisions),
                )
            else:
                phase3_rotation += angle
                result.phase3_attempted = True
                final_end_collisions = candidate
            final_child_hard, final_child_margin = _partition_collisions_by_hardness(
                final_child_collisions
            )
            final_end_hard, final_end_margin = _partition_collisions_by_hardness(
                final_end_collisions
            )
        if support:
            result.support_preserved = support.gap(detector) == 0.0
        result.phase1_rotation_applied = math.degrees(phase1_rotation)
        result.phase2_rotation_applied = math.degrees(phase2_rotation)
        result.phase3_rotation_applied = math.degrees(phase3_rotation)
        result.total_rotation_applied = (
            abs(result.phase1_rotation_applied)
            + abs(result.phase2_rotation_applied)
            + abs(result.phase3_rotation_applied)
        )
        result.child_bone_penetration_after = _max_penetration(
            final_child_collisions,
            hard_only=True,
        )
        result.end_bone_penetration_after = _max_penetration(
            final_end_collisions,
            hard_only=True,
        )
        residual_collisions = final_child_collisions + final_end_collisions
        result.remaining_penetration = _max_penetration(residual_collisions, hard_only=False)
        result.collision_points = [c.point for c in residual_collisions]

        if final_child_hard or final_end_hard:
            blocked = []
            if final_child_hard:
                blocked.append("child_bone")
            if final_end_hard:
                blocked.append("end_bone")
            result.resolved = False
            result.success_reason = (
                "hard_penetration_remains_on_" + "_and_".join(blocked)
            )
        elif final_child_margin or final_end_margin:
            result.resolved = True
            result.success_reason = "only_margin_contacts_remain"
        else:
            result.resolved = True
            result.success_reason = "child_and_end_bones_clear"

        return result

    def reset_limb_rotations(self, limbs: Optional[List[str]] = None):
        """
        Reset limb joint rotations to rest pose.

        Args:
            limbs: Limb names to reset. If None, resets all.
        """
        if limbs is None:
            limbs = list(self._limb_configs.keys())

        for limb_name in limbs:
            if limb_name not in self._limb_configs:
                continue

            config = self._limb_configs[limb_name]

            # Reset parent bone
            if config.parent_bone in self.armature.pose.bones:
                pose_bone = self.armature.pose.bones[config.parent_bone]
                pose_bone.rotation_quaternion = Quaternion()  # Identity

            # Reset child bone
            if config.child_bone in self.armature.pose.bones:
                pose_bone = self.armature.pose.bones[config.child_bone]
                pose_bone.rotation_quaternion = Quaternion()  # Identity

        bpy.context.view_layer.update()


# ============================================================================
# Convenience Function
# ============================================================================


def resolve_collisions(
    armature_name: str,
    scene_mesh_names: List[str],
    exclude_mesh_name: Optional[str] = None,
    **kwargs,
) -> Dict[str, CollisionResolutionResult]:
    """
    Convenience function to resolve SMPL collisions by object names.

    Args:
        armature_name: Name of the SMPL armature.
        scene_mesh_names: Names of scene meshes to check against.
        exclude_mesh_name: Name of mesh to exclude (e.g., SMPL body).
        **kwargs: Additional arguments passed to CollisionSolver.resolve().

    Returns:
        Dict of collision resolution results.
    """
    armature = bpy.data.objects.get(armature_name)
    if not armature:
        raise ValueError(f"Armature '{armature_name}' not found")

    scene_meshes = [
        bpy.data.objects[name] for name in scene_mesh_names if name in bpy.data.objects
    ]

    exclude_mesh = (
        bpy.data.objects.get(exclude_mesh_name) if exclude_mesh_name else None
    )

    solver = CollisionSolver(armature, exclude_mesh)
    return solver.resolve(scene_meshes, **kwargs)
