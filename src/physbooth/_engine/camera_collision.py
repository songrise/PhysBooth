"""Continuous contact for a 10 cm camera sphere, in world metres."""

import math

from mathutils import Matrix, Vector
import numpy as np

from .mesh_sweep import _near, _sphere, _triangles
from .scene_geometry import SceneGeometry
from .utils.blender_context import get_depsgraph, get_scene

_RADIUS = 0.1
_EPS = 1e-6
_MAX_ARC_STEP = math.radians(5)


class _Sweep:
    """Collect nearby evaluated triangles once for a straight segment or arc."""

    def __init__(self, camera, points, margin, extra_filter=None):
        self.rooms = camera.room_boundaries
        self.chunks = []
        graph = get_depsgraph()
        geometry = camera.collision_geometry or SceneGeometry(get_scene(), None, ())
        path = np.asarray(points, dtype=float)
        lo, hi = path.min(0) - margin, path.max(0) + margin
        starts, ends = path[:-1], path[1:]
        lower = np.minimum(starts, ends) - margin
        upper = np.maximum(starts, ends) + margin
        for item in geometry.camera_obstacles(graph, tuple(zip(lo, hi))):
            if extra_filter and not extra_filter(item.source):
                continue
            # Avoid loading large meshes inside the circle but far from its arc.
            box = np.asarray(item.corners)
            if not ((upper >= box.min(0)) & (lower <= box.max(0))).all(1).any():
                continue
            mesh = item.source.evaluated_get(graph).data
            self.chunks.extend(_triangles(mesh, item.matrix_world, lo, hi))

    def first(self, start, end, radius):
        """First entering hit, as distance along the chord and world normal."""
        origin = np.asarray(start, dtype=float)
        velocity = np.asarray(end, dtype=float) - origin
        limit = float(np.linalg.norm(velocity))
        if limit < _EPS:
            return None
        velocity /= limit
        direction = Vector(velocity)
        hit = None
        for room in self.rooms:
            boundary = room.exit_hit(start, direction, limit, radius)
            if boundary is not None:
                point, normal = boundary
                limit = (point - start).length
                hit = limit, normal
        lo = np.minimum(origin, end) - radius
        hi = np.maximum(origin, end) + radius
        for triangles in self.chunks:
            tri = _near(triangles, lo, hi)
            if not len(tri):
                continue
            result = _sphere(tri - origin, velocity, radius, limit, entering_only=True)
            if result is not None:
                limit, normal = result
                hit = limit, Vector(normal).normalized()
                if limit == 0:
                    break
        return hit


def move_with_collision(camera, start, target):
    """Sweep to first contact and redirect the remaining motion along the surface."""
    current = start.copy()
    remaining = target - start
    for _ in range(4):
        if remaining.length < _EPS:
            break
        end = current + remaining
        sweep = _Sweep(camera, (current, end), _RADIUS + _EPS)
        hit = sweep.first(current, end, _RADIUS)
        if hit is None:
            return end
        distance, normal = hit
        direction = remaining.normalized()
        current += direction * max(0.0, distance - _EPS)
        remaining = end - current
        remaining -= normal * remaining.dot(normal)
    return current


def orbit_angle(camera, pivot, axis, angle, extra_filter=None):
    """Return the signed angle reached without leaving the requested circle.

    Inflate each chord by its sagitta to cover the curved path, then subdivide
    only potential contacts. The final pivot rotation uses the achieved angle.
    """
    arm = camera.location - pivot
    radius = arm.cross(axis).length
    if radius < _EPS or angle == 0:
        return angle
    # A static scene repeats after one turn, even for a multi-turn command.
    turn = math.copysign(min(abs(angle), math.tau), angle)
    count = math.ceil(abs(turn) / _MAX_ARC_STEP)
    step = turn / count

    def at(a):
        return pivot + Matrix.Rotation(a, 4, axis) @ arm

    def sagitta(a):
        return 2 * radius * math.sin(a / 4) ** 2

    points = [camera.location] + [at(i * step) for i in range(1, count + 1)]
    sweep = _Sweep(camera, points, _RADIUS + sagitta(step) + _EPS, extra_filter)

    def blocked(a, b, start, end):
        pad = sagitta(b - a)
        hit = sweep.first(start, end, _RADIUS + pad)
        if hit is None:
            return None
        if pad > _EPS:
            mid = (a + b) / 2
            point = at(mid)
            first = blocked(a, mid, start, point)
            return first if first is not None else blocked(mid, b, point, end)
        fraction = max(0.0, hit[0] - _EPS) / (end - start).length
        return a + (b - a) * fraction

    for i, (start, end) in enumerate(zip(points, points[1:])):
        stop = blocked(i * step, (i + 1) * step, start, end)
        if stop is not None:
            return stop
    return angle
