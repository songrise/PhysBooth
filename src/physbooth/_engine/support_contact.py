"""Local visual contact fitting for canonical SMPL-X poses (metres, Z up).

No balance objective or adjustment of the scene.
"""

from dataclasses import dataclass
from math import degrees, radians, sin, sqrt

import bpy
from mathutils import Vector

from ..profiling import span
from .actor import _allowed
from .utils.collision_solver import _foot_vertices, _lowest_vertex

UP = Vector((0, 0, 1))
SIDES = ("left", "right")
LEG = ("hip", "knee", "ankle")
LIMITS = (5, 10, 12)
SEAT_TRAVEL = 0.15
FOOT_TRAVEL = 0.05
CONTACT = 0.002


def _update():
    bpy.context.view_layer.update()


def _head(rig, name):
    return rig.matrix_world @ rig.pose.bones[name].head


@dataclass
class Surface:
    obj: object
    point: Vector
    normal: Vector

    def gap(self, point):
        return (point - self.point).dot(self.normal) / self.normal.z

    def matches(self, other):
        return (
            other is not None
            and self.obj == other.obj
            and self.normal.dot(other.normal) > 0.98
            and abs(self.gap(other.point)) < CONTACT
        )


def _below(actor, point, above, depth):
    origin = point + above * UP
    graph = bpy.context.evaluated_depsgraph_get()
    for _ in range(64):
        hit, p, n, _, obj, _ = actor.scene.ray_cast(graph, origin, -UP)
        if not hit or point.z - p.z > depth:
            return None
        if obj.name not in actor.owner.objects and _allowed(obj, actor.rules):
            return Surface(obj, p, n) if n.z >= 0.7 else None
        # Do not skip a floor immediately behind a nearly planted sole.
        origin = p - 0.00001 * UP
    return None


def _leg(rig, side):
    return [rig.pose.bones[side + "_" + name] for name in LEG]


def _points(rig, bones):
    return [rig.matrix_world @ bone.head for bone in bones]


@span("actor.support_inference")
def _seated(rig):
    for side in SIDES:
        hip, knee, ankle = _points(rig, _leg(rig, side))
        thigh = knee - hip
        if abs(thigh.normalized().z) <= sin(radians(35)) and thigh.angle(
            ankle - knee, 0
        ) > radians(45):
            return True
    return False


def _underside(rig, mesh):
    """Low, separated skin samples on each side. Exclude nearby hands/clothes."""
    pelvis = _head(rig, "pelvis")
    lateral = (_head(rig, "left_hip") - _head(rig, "right_hip")).normalized()
    obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    groups = {
        obj.vertex_groups[name].index for name in ("pelvis", "left_hip", "right_hip")
    }
    world = obj.matrix_world
    halves = ([], [])
    for v in obj.data.vertices:
        p = world @ v.co
        d = p - pelvis
        if -0.25 < d.z < 0 and d.xy.length_squared <= 0.14**2:
            if sum(g.weight for g in v.groups if g.group in groups) >= 0.5:
                halves[int(d.dot(lateral) < 0)].append((v.index, p))
    for half in halves:
        selected = []
        for index, p in sorted(half, key=lambda pair: pair[1].z):
            if all((p.xy - q.xy).length >= 0.025 for q in selected):
                selected.append(p)
                yield index, p
                if len(selected) == 12:
                    break


@dataclass
class Seat:
    mesh: object
    samples: list

    def gap(self):
        obj = self.mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return min(
            s.gap(obj.matrix_world @ obj.data.vertices[i].co) for i, s in self.samples
        )


@span("actor.seat_fit")
def _fit_seat(actor, rig, anchor, info):
    if actor.support_version >= 3:
        from .seat_search import fit

        return fit(actor, rig, anchor, info)

    # v0.2.3 replay uses the original vertical-only fit.
    mesh = next(o for o in rig.children if o.type == "MESH")
    pelvis = _head(rig, "pelvis")
    hits = []
    for index, p in _underside(rig, mesh):
        surface = _below(actor, p, SEAT_TRAVEL + 0.01, SEAT_TRAVEL + 0.01)
        if not surface or abs(pelvis.z - surface.point.z) >= 0.35:
            continue
        if anchor is not None and abs(surface.point.z - anchor.z) > 0.04:
            continue
        hits.append((index, surface, surface.gap(p)))
    # Group coherent patches, so a lone edge or point cannot act as a chair.
    for _, ref, _ in sorted(hits, key=lambda item: item[2]):
        patch = [
            (i, s, g)
            for i, s, g in hits
            if s.obj == ref.obj
            and s.normal.dot(ref.normal) > 0.94
            and abs(ref.gap(s.point)) <= 0.015
        ]
        if len(patch) < 3:
            continue
        gaps = sorted(g for _, _, g in patch)
        # Low quantile with a firm cap on residual penetration.
        # Leave sub-millimetre clearance for skin deformation when lowering
        # the knees. Never offset the root after fitting the feet.
        dz = 0.001 - min(gaps[len(gaps) // 10], gaps[0] + 0.0002)
        if abs(dz) > SEAT_TRAVEL:
            continue
        actor.mount.location.z += dz
        actor.mount["support_z"] = ref.point.z
        _update()
        return Seat(mesh, [(i, s) for i, s, _ in patch])
    return None


def _snapshot(bones):
    return [b.rotation_quaternion.copy() for b in bones]


def _restore(bones, saved):
    for bone, q in zip(bones, saved):
        bone.rotation_quaternion = q
    _update()


def _angles(bones, saved):
    return [
        degrees(q.rotation_difference(b.rotation_quaternion).angle)
        for b, q in zip(bones, saved)
    ]


def _swing(rig, bone, rotation):
    # Convert the desired world rotation to a local increment in the posed basis.
    world = (rig.matrix_world @ bone.matrix).to_quaternion()
    bone.rotation_quaternion = (
        bone.rotation_quaternion @ world.inverted() @ rotation @ world
    )


def _solve(rig, bones, dz):
    hip, knee, ankle = _points(rig, bones)
    target = ankle + dz * UP
    axis = target - hip
    d = axis.length
    a, b = (knee - hip).length, (ankle - knee).length
    if not abs(a - b) < d < a + b:
        return False
    axis.normalize()
    # Keep the knee on its original side of the chain, even in oblique poses.
    bend = knee - hip
    bend -= axis * bend.dot(axis)
    if bend.length < 1e-5:
        return False
    x = (d * d + a * a - b * b) / (2 * d)
    new_knee = hip + x * axis + sqrt(max(0, a * a - x * x)) * bend.normalized()
    # Compute all increments in the original bases. Evaluate the skin once.
    thigh = (knee - hip).rotation_difference(new_knee - hip)
    shin = (ankle - knee).rotation_difference(target - new_knee)
    # Cancel the parent swing at each child to preserve the world ankle pose.
    _swing(rig, bones[0], thigh)
    _swing(rig, bones[1], thigh.inverted() @ shin)
    _swing(rig, bones[2], shin.inverted())
    _update()
    return True


def _within_reach(gap):
    return abs(gap) <= FOOT_TRAVEL + 1e-7


def _crossed(rig):
    axis = _head(rig, "left_hip") - _head(rig, "right_hip")
    return any(
        (_head(rig, "left_" + name) - _head(rig, "right_" + name)).dot(axis) <= 0
        for name in ("knee", "ankle")
    )


@dataclass
class Foot:
    mesh: object
    indices: list
    surface: Surface

    def gap(self, actor):
        p = _lowest_vertex(self.mesh, self.indices, self.surface.normal)
        hit = _below(actor, p, 0.06, 1.6)
        return hit.gap(p) if self.surface.matches(hit) else None


def _mm(gap):
    return None if gap is None else round(gap * 1000, 3)


def _try_fit(actor, rig, side, foot, seat, info, hard_hits):
    bones = _leg(rig, side)
    saved = _snapshot(bones)
    gap = foot.gap(actor)
    info.update(ik_applied=False, gap_before_mm=_mm(gap))
    if gap is None:
        return "patch_changed"
    if -1e-5 <= gap <= 0.001:
        return "in_contact"
    if not _within_reach(gap):
        return "outside_5cm"
    if _crossed(rig):
        return "crossed"
    if _head(rig, side + "_ankle").z >= _head(rig, side + "_knee").z:
        return "raised"
    before = hard_hits(side)
    if not _solve(rig, bones, 0.0003 - gap):
        return "unreachable"
    angles = _angles(bones, saved)
    final = foot.gap(actor)
    if any(a > limit for a, limit in zip(angles, LIMITS)):
        reason = "angle_limit"
    elif final is None or abs(final) > CONTACT or abs(final) >= abs(gap):
        reason = "foot_gap"
    elif abs(seat.gap()) > CONTACT:
        reason = "seat_gap"
    elif _worse(hard_hits(side), before):
        reason = "obstacle"
    else:
        info.update(ik_applied=True, delta_deg=dict(zip(LEG, angles)))
        return "fitted"
    _restore(bones, saved)
    return reason


def _worse(after, before):
    return any(depth > before.get(key, 0) + 1e-5 for key, depth in after.items())


class SeatedContact:
    """Keep the seat fixed and validate each leg independently after collision edits."""

    def __init__(self, actor, rig, seat, info):
        self.actor, self.rig, self.seat, self.info = actor, rig, seat, info
        self.feet = {}
        self.vertices = []
        self.saved = {}
        self.info["feet"] = {}

    @span("actor.leg_ik")
    def fit(self, hard_hits):
        # The canonical topology and weights are fixed across shape keys and
        # poses. Actor instances are rebound on checkpoint restore.
        if self.actor.foot_vertices is None:
            self.actor.foot_vertices = list(
                _foot_vertices(self.rig, [s + "_foot" for s in SIDES])
            )
        self.vertices = self.actor.foot_vertices
        for name, mesh, ids in self.vertices:
            side = name.split("_")[0]
            detail = self.info["feet"][side] = {}
            p = _lowest_vertex(mesh, ids, UP)
            hit = _below(self.actor, p, 0.06, 1.6)
            if hit is None:
                detail.update(reason="no_surface", ik_applied=False, gap_before_mm=None)
            else:
                foot = self.feet[side] = Foot(mesh, ids, hit)
                detail["reason"] = _try_fit(
                    self.actor, self.rig, side, foot, self.seat, detail, hard_hits
                )
            self.saved[side] = _snapshot(_leg(self.rig, side))

    @span("actor.contact_verify")
    def verify(self, results):
        for side, saved in self.saved.items():
            bones = _leg(self.rig, side)
            result = results.get(side + "_leg")
            detail = self.info["feet"][side]
            foot = self.feet.get(side)
            gap = foot.gap(self.actor) if foot else None
            if result:
                planted = detail["reason"] in ("in_contact", "fitted")
                lost_foot = planted and (gap is None or abs(gap) > CONTACT)
                if (abs(self.seat.gap()) > CONTACT or lost_foot) and any(
                    _angles(bones, saved)
                ):
                    _restore(bones, saved)
                    detail["collision_rollback"] = (
                        "foot_gap" if lost_foot else "seat_gap"
                    )
                    gap = foot.gap(self.actor) if foot else None
                detail["collision_conflict"] = bool(
                    not result.resolved
                    or result.support_rollback
                    or detail.get("collision_rollback")
                )
            detail["gap_after_mm"] = _mm(gap)
        self.info["seat_gap_mm"] = _mm(self.seat.gap())


@span("actor.support_contact")
def place(actor, rig, target, anchor, requested):
    info = dict(requested=requested, mode="none", status="disabled", pelvis_offset_mm=0)
    if anchor is not None:
        actor.mount.location.x += anchor.x - target.x
        actor.mount.location.y += anchor.y - target.y
        actor.mount["support_z"] = anchor.z
        _update()
    if not actor.correction["contact"] or requested == "none":
        return info, None
    start = actor.mount.location.z
    seated = requested == "seated" or (requested == "auto" and _seated(rig))
    info["reason"] = (
        "explicit"
        if requested != "auto"
        else ("bent_leg" if seated else "foot_default")
    )
    if seated:
        seat = _fit_seat(actor, rig, anchor, info)
        if seat:
            info.update(
                mode="seated",
                status="fitted",
                pelvis_offset_mm=_mm(actor.mount.location.z - start),
                samples=len(seat.samples),
            )
            return info, SeatedContact(actor, rig, seat, info)
        if requested == "seated":
            info.update(
                mode="seated",
                status="support_not_found",
                reason="no_seat_patch",
                pelvis_offset_mm=0,
            )
            return info, None
        info["reason"] = "no_seat_patch"
    if anchor is None:
        hit = _below(actor, target, 0.18, 1.6)
        anchor = hit.point if hit else None
    if seated and actor.support_version >= 3:
        # Only fall back to grounding a crouch if the same floor extends to
        # the feet. Otherwise this would plant the feet on the rejected chair.
        from .seat_search import Z_LIMIT

        def floor_at_ankle(side):
            p = _head(rig, side + "_ankle")
            p.z = anchor.z
            surface = _below(actor, p, 0.06, 0.06)
            return surface is not None and abs(surface.point.z - anchor.z) <= 0.04

        if (
            anchor is None
            or not all(floor_at_ankle(side) for side in SIDES)
            or not actor._ground(anchor.z, rig=rig, max_shift=Z_LIMIT)
        ):
            info.update(mode="seated", status="support_not_found")
            return info, None
    elif anchor is not None:
        actor._ground(anchor.z, rig=rig)
    info.update(
        mode="standing",
        status="fitted" if anchor is not None else "support_not_found",
        pelvis_offset_mm=_mm(actor.mount.location.z - start),
    )
    return info, None
