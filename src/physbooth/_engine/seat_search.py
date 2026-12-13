"""Bounded, pose-preserving seat placement for the SMPL-X source.

Score translations against the evaluated scene without moving the actor between
trials. Only the chosen translation is applied to the mount.
"""

from math import hypot

import bpy
import numpy as np
from mathutils import Vector

from .actor import _allowed
from .support_contact import Seat, Surface, UP, _head, _mm, _underside, _update

XY_LIMIT = 0.20
Z_LIMIT = 0.30
STEP = 0.025
_RADIUS = round(XY_LIMIT / STEP)
OFFSETS = sorted(
    [
        (hypot(x, y) * STEP, Vector((x * STEP, y * STEP, 0)))
        for x in range(-_RADIUS, _RADIUS + 1)
        for y in range(-_RADIUS, _RADIUS + 1)
        if hypot(x, y) * STEP <= XY_LIMIT
    ],
    key=lambda item: item[0],
)


class _Mesh:
    """Use Blender's evaluated object ray cache, including instance transforms."""

    def __init__(self, obj, world, corners, graph):
        self.bounds = [(min(axis), max(axis)) for axis in zip(*corners)]
        # Instance iterator objects are transient. Keep only the persistent
        # source ID and the copied instance transform outside the iterator.
        self.obj = obj.original
        self.graph = graph
        self.world = world
        self.inverse = world.inverted()
        self.normal = self.inverse.to_3x3().transposed()

    def can_support(self, center, bottom, reach=0):
        # At least some of the 14 cm hip footprint must be over this mesh.
        return (
            self.bounds[2][0] <= bottom + Z_LIMIT + 0.01
            and self.bounds[2][1] >= bottom - Z_LIMIT - 0.01
            and all(
                lo - 0.14 - reach <= center[i] <= hi + 0.14 + reach
                for i, (lo, hi) in enumerate(self.bounds[:2])
            )
        )

    def hit(self, start, end):
        local = self.inverse @ start
        ray = self.inverse @ end - local
        hit, p, n, _ = self.obj.ray_cast(
            local, ray, distance=ray.length, depsgraph=self.graph
        )
        if hit:
            return Surface(self.obj, self.world @ p, (self.normal @ n).normalized())
        return None


def _nearby(actor, pelvis, bottom):
    graph = bpy.context.evaluated_depsgraph_get()
    for instance in graph.object_instances:
        obj = instance.object
        if (
            obj.type != "MESH"
            or obj.name in actor.owner.objects
            or not instance.show_self
        ):
            continue
        world = instance.matrix_world.copy()
        if world.to_3x3().determinant() == 0:
            continue
        corners = [world @ Vector(v) for v in obj.bound_box]
        # Include room for a translated shin and torso clearance tests.
        if any(
            min(p[i] for p in corners) > pelvis[i] + 1.1
            or max(p[i] for p in corners) < pelvis[i] - 1.1
            for i in (0, 1)
        ):
            continue
        if (
            max(p.z for p in corners) < bottom - Z_LIMIT - 0.01
            or min(p.z for p in corners) > pelvis.z + Z_LIMIT + 0.6
        ):
            continue
        if _allowed(obj, actor.rules):
            yield _Mesh(obj, world, corners, graph)


def _clearance(rig, mesh):
    # A broad floor or tabletop under both shins cannot be the seat of
    # a chair pose. Probe along the posed tibias, including their thickness.
    for side in ("left", "right"):
        knee = _head(rig, side + "_knee")
        ankle = _head(rig, side + "_ankle")
        for x, y in ((0, 0), (0.045, 0), (-0.045, 0), (0, 0.045), (0, -0.045)):
            offset = Vector((x, y, 0))
            yield knee + offset, ankle + offset
        # Guard against fitting through a cushion to a hidden base below it.
        hip = _head(rig, side + "_hip")
        yield hip + 0.10 * UP, hip - 0.055 * UP
    root = _head(rig, "pelvis")
    # Probe the actual rear silhouette. A fixed torso radius can leave a
    # shaped pelvis several centimetres inside a narrow chair back.
    obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    coords = np.empty((len(obj.data.vertices), 3), dtype=np.float32)
    obj.data.vertices.foreach_get("co", coords.ravel())
    world = np.asarray(obj.matrix_world)
    points = coords @ world[:3, :3].T + world[:3, 3] - np.asarray(root)
    lateral = (_head(rig, "left_hip") - _head(rig, "right_hip")).normalized()
    rear = UP.cross(lateral).normalized()
    x = points @ np.asarray(lateral)
    depth = points @ np.asarray(rear)
    for center in (-0.08, 0, 0.08):
        rear_skin = (
            (abs(x - center) < 0.04)
            & (points[:, 2] > -0.13)
            & (points[:, 2] < 0.06)
            & (depth < 0.23)
        )
        if rear_skin.any():
            q = Vector(points[np.argmax(np.where(rear_skin, depth, -np.inf))])
            if q.dot(rear) > 0.01:
                yield root + q - q.dot(rear) * rear, root + q - 0.004 * rear
    shoulder = _head(rig, "spine3")
    for h in (0.05, 0.5, 1.0):
        mid = root.lerp(shoulder, h)
        for axis in (Vector((0.105, 0, 0)), Vector((0, 0.105, 0))):
            yield mid + axis, mid - axis


def _patch(mesh, samples, offset, bottom, anchor):
    # Use the same ray origin height on both sides, even for asymmetric poses.
    hits = []
    for i, p, side in samples:
        q = p + offset
        top = Vector((q.x, q.y, bottom + Z_LIMIT + 0.01))
        hit = mesh.hit(top, top - 2 * (Z_LIMIT + 0.01) * UP)
        if hit is None or hit.normal.z < 0.7:
            continue
        if anchor is not None and abs(hit.point.z - anchor.z) > 0.04:
            continue
        hits.append((i, hit, hit.gap(q), side))
    if len(hits) < 16:
        return None
    ref = sorted(hits, key=lambda item: item[1].point.z)[len(hits) // 2][1]
    patch = [
        (i, s, g, side)
        for i, s, g, side in hits
        if s.normal.dot(ref.normal) > 0.94 and abs(ref.gap(s.point)) <= 0.015
    ]
    left = sum(side for _, _, _, side in patch)
    if len(patch) < 16 or min(left, len(patch) - left) < 6:
        return None
    gaps = sorted(g for _, _, g, _ in patch)
    if abs(gaps[0]) > Z_LIMIT + 1e-6:
        return None
    dz = min(Z_LIMIT, 0.001 - min(gaps[len(gaps) // 10], gaps[0] + 0.0002))
    if any(g + dz < -0.01 for _, _, g, _ in hits):
        return None
    return dz, [(i, s) for i, s, _, _ in patch], left


def _covered(support, candidates, samples, delta):
    # Upholstery can be a separate mesh only a few centimetres above the
    # frame. Reject a buried support even when its plane fits more samples.
    for other in candidates:
        if other is support:
            continue
        for _, p, _ in samples:
            q = p + delta
            if (
                other.bounds[2][1] <= q.z + 0.005
                or other.bounds[2][0] > q.z + 0.16
                or not other.bounds[0][0] <= q.x <= other.bounds[0][1]
                or not other.bounds[1][0] <= q.y <= other.bounds[1][1]
            ):
                continue
            if other.hit(q + 0.16 * UP, q + 0.005 * UP):
                return True
    return False


def fit(actor, rig, anchor, info):
    mesh = next(o for o in rig.children if o.type == "MESH")
    pelvis = _head(rig, "pelvis")
    lateral = _head(rig, "left_hip") - _head(rig, "right_hip")
    samples = [(i, p, (p - pelvis).dot(lateral) >= 0) for i, p in _underside(rig, mesh)]
    if len(samples) < 16:
        return None
    bottom = min(p.z for _, p, _ in samples)
    nearby = list(_nearby(actor, pelvis, bottom))
    segments = list(_clearance(rig, mesh))
    best = None
    candidates = [o for o in nearby if o.can_support(pelvis, bottom, XY_LIMIT)]
    if not candidates:
        return None
    for distance, offset in OFFSETS:
        if best and distance >= best[0]:
            break
        center = pelvis + offset
        for obj in candidates:
            if not obj.can_support(center, bottom):
                continue
            candidate = _patch(obj, samples, offset, bottom, anchor)
            if not candidate:
                continue
            dz, patch, left = candidate
            # Prefer the smallest change. Missing coverage on either side
            # costs up to a few extra centimetres of horizontal travel.
            cost = distance + 0.45 * abs(dz) + 0.012 * (len(samples) - len(patch))
            if best and cost >= best[0]:
                continue
            delta = offset + dz * UP
            if _covered(obj, nearby, samples, delta):
                continue
            if any(
                other.hit(a + delta, b + delta) for other in nearby for a, b in segments
            ):
                continue
            best = cost, delta, patch, left
    if not best:
        return None
    _, delta, patch, left = best
    actor.mount.location += delta
    actor.mount["support_z"] = patch[0][1].point.z
    _update()
    info.update(
        seat_translation_mm=[_mm(v) for v in delta],
        coverage=dict(left=left, right=len(patch) - left, total=len(samples)),
    )
    return Seat(mesh, patch)
