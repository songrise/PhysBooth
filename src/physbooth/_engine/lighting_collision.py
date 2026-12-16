"""Continuous, fixed-orientation sweeps for portable photographic equipment.

All distances are in world metres. The SDK uses a private scene and evaluates
only obstacles near the requested rays, once per action (including a preset).
"""

from dataclasses import dataclass

import bpy
from mathutils import Vector
import numpy as np

CLEARANCE = 0.03
_EPS = 1e-7
_CHUNK = 16384


@dataclass
class Hit:
    distance: float
    normal: Vector
    name: str


def _dot(a, b):
    return (a * b).sum(axis=-1)


def _box(tri, direction, half, limit):
    """First contact by intersecting time intervals on all 13 SAT axes.

    Coordinates are in the box frame with its starting center at the origin.
    This also catches thin plates and obstacles entirely between corner rays.
    """
    edges = np.roll(tri, -1, axis=1) - tri
    enter = np.full(len(tri), -np.inf)
    leave = np.full(len(tri), limit, dtype=float)
    normal = np.zeros_like(tri[:, 0])

    def test(axis):
        speed = _dot(axis, direction)
        reach = _dot(np.abs(axis), half)
        p = _dot(tri, axis[:, None])
        low, high = p.min(1) - reach, p.max(1) + reach
        parallel = np.abs(speed) < 1e-12
        leave[parallel & ((low > 0) | (high < 0))] = -np.inf
        speed = np.where(parallel, 1, speed)
        a, b = low / speed, high / speed
        near = np.minimum(a, b)
        replace = ~parallel & (near > enter)
        enter[replace] = near[replace]
        normal[replace] = axis[replace] * -np.sign(speed[replace, None])
        np.minimum(leave, np.maximum(a, b), out=leave, where=~parallel)

    test(np.cross(edges[:, 0], edges[:, 1]))
    for axis in np.eye(3):
        test(np.broadcast_to(axis, normal.shape))
        for edge in edges.transpose(1, 0, 2):
            test(np.cross(edge, axis))
    times = np.where(leave >= np.maximum(0.0, enter), np.maximum(0.0, enter), np.inf)
    i = times.argmin()
    if times[i] <= limit:
        return float(times[i]), normal[i]


def _sphere(tri, direction, radius, limit):
    """Intersect a swept sphere with triangle faces, edge cylinders and vertices."""
    best = None

    def consider(t, n, valid):
        nonlocal best
        times = np.where(valid & (t >= 0) & (t <= limit), t, np.inf)
        i = times.argmin()
        if times[i] <= limit and (best is None or times[i] < best[0]):
            best = float(times[i]), n[i]

    edges = np.roll(tri, -1, axis=1) - tri
    normal = np.cross(edges[:, 0], edges[:, 1])
    length = np.linalg.norm(normal, axis=1)
    normal /= np.maximum(length, 1e-15)[:, None]
    offset = _dot(normal, tri[:, 0])
    speed = _dot(normal, direction)
    approach = speed * np.sign(offset)
    t = np.maximum(0.0, np.abs(offset) - radius) / np.maximum(approach, 1e-15)
    inside = _dot(np.cross(edges, t[:, None, None] * direction - tri), normal[:, None])
    consider(
        t,
        -normal * np.sign(offset[:, None]),
        (length > 1e-15)
        & ((approach > 0) | (np.abs(offset) <= radius))
        & (inside >= -1e-12).all(1),
    )

    # Closest point on an infinite line, or on its first vertex. Each vertex
    # occurs once. Restrict cylinder hits to the actual finite edge.
    for point, edge in zip(tri.transpose(1, 0, 2), edges.transpose(1, 0, 2)):
        squared = np.maximum(_dot(edge, edge), 1e-20)
        for vertex in (True, False):
            u = 0 if vertex else -_dot(point, edge) / squared
            v = 0 if vertex else _dot(direction, edge) / squared
            delta = -point if vertex else -point - u[:, None] * edge
            velocity = direction if vertex else direction - v[:, None] * edge
            a = _dot(velocity, velocity)
            b = _dot(delta, velocity)
            c = _dot(delta, delta) - radius**2
            disc = b * b - a * c
            t = np.where(c <= 0, 0.0, (-b - np.sqrt(np.maximum(disc, 0))) / np.maximum(a, 1e-20))
            valid = (c <= 0) | ((disc >= 0) & (a > 1e-20))
            if not vertex:
                valid &= (u + t * v >= 0) & (u + t * v <= 1)
            consider(t, delta + t[:, None] * velocity, valid)
    return best


def _near(tri, lo, hi):
    return tri[((tri.max(1) >= lo) & (tri.min(1) <= hi)).all(1)]


def _triangles(mesh, matrix, lo, hi):
    """Discard distant triangles before storing any world geometry."""
    vertices = np.empty((len(mesh.vertices), 3), np.float32)
    mesh.vertices.foreach_get("co", vertices.ravel())
    transform = np.asarray(matrix)
    coords = np.einsum("ij,kj->ik", vertices, transform[:3, :3]) + transform[:3, 3]
    faces = np.empty((len(mesh.loop_triangles), 3), np.int32)
    mesh.loop_triangles.foreach_get("vertices", faces.ravel())
    for i in range(0, len(faces), _CHUNK):
        tri = _near(coords[faces[i : i + _CHUNK]], lo, hi)
        if len(tri):
            yield tri


def _inside(obj, point):
    """Check for a small device wholly inside a closed body, without touching skin."""
    local = obj.matrix_world.inverted_safe() @ point
    if any(p < min(axis) or p > max(axis) for p, axis in zip(local, zip(*obj.bound_box))):
        return False
    # Both halves of a through-ray must cross an odd number of faces. This
    # rejects isolated sheets (hair cards, clothing) on just one side.
    for ray in (Vector((0.87, 0.41, 0.27)), Vector((-0.87, -0.41, -0.27))):
        origin = local
        for count in range(64):
            hit, pos, _, _ = obj.ray_cast(origin, ray)
            if not hit:
                if count % 2 == 0:
                    return False
                break
            origin = pos + ray * 1e-5
        else:
            return True
    return True


class Obstacles:
    def __init__(self, manager, lo, hi):
        self.scene = []
        self.actor = []
        self.bodies = []
        self.rooms = manager.camera_wrapper.room_boundaries
        graph = bpy.context.evaluated_depsgraph_get()
        for item in manager.geometry.lighting_obstacles(graph, list(zip(lo, hi))):
            mesh = item.source.evaluated_get(graph).data
            for tri in _triangles(mesh, item.matrix_world, lo, hi):
                self.scene.append((item.source.name, tri))
        if manager.actor:
            for obj in manager.actor.mount.children_recursive:
                if obj.type == "MESH" and not obj.hide_render:
                    ev = obj.evaluated_get(graph)
                    self.bodies.append(ev)
                    for tri in _triangles(ev.data, ev.matrix_world, lo, hi):
                        self.actor.append((obj.name, tri))

    def sweep(self, start, direction, distance, rotation, size, *, actor=False):
        # A scalar denotes a sphere. A vector contains local half-extents.
        sphere = isinstance(size, float)
        half = np.asarray(size) + CLEARANCE
        matrix = np.asarray(rotation.to_matrix())
        extent = half if sphere else np.abs(matrix) @ half
        origin, velocity = np.asarray(start), np.asarray(direction)
        end = origin + distance * velocity
        lo, hi = np.minimum(origin, end) - extent, np.maximum(origin, end) + extent
        hit = None
        if not actor:
            for room in self.rooms:
                for i, speed in enumerate(velocity):
                    low = room.lower[i] + (extent if sphere else extent[i])
                    high = room.upper[i] - (extent if sphere else extent[i])
                    if not low <= origin[i] <= high:
                        return Hit(0.0, -direction, room.obj.name)
                    if abs(speed) > _EPS:
                        t = ((high if speed > 0 else low) - origin[i]) / speed
                        if t <= distance:
                            distance = float(t)
                            hit = Hit(
                                distance, Vector(np.eye(3)[i] * -np.sign(speed)), room.obj.name
                            )
        for name, triangles in self.actor if actor else self.scene:
            tri = _near(triangles, lo, hi)
            if not len(tri):
                continue
            if sphere:
                result = _sphere(tri - origin, velocity, half, distance)
            else:
                result = _box((tri - origin) @ matrix, velocity @ matrix, half, distance)
            if result is not None:
                distance, normal = result
                n = Vector(normal if sphere else matrix @ normal)
                hit = Hit(distance, n.normalized() if n.length > _EPS else -direction, name)
                if distance == 0:
                    break
        if actor and not hit:
            for obj in self.bodies:
                if _inside(obj, start):
                    return Hit(0.0, -direction, obj.name)
        return hit
