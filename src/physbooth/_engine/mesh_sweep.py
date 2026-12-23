"""World-space triangle queries shared by camera and lighting sweeps."""

import numpy as np

_CHUNK = 16384


def _dot(a, b):
    return (a * b).sum(axis=-1)


def _sphere(tri, direction, radius, limit, *, entering_only=False):
    """Intersect a swept sphere with triangle faces, edge cylinders and vertices."""
    best = None

    def consider(t, n, valid):
        nonlocal best
        if entering_only:
            # A camera touching a wall must still be free to leave or skim it.
            # Lighting placement instead treats any initial overlap as a hit.
            valid &= _dot(n, direction) < -1e-9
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


def _world_mesh(mesh, matrix):
    vertices = np.empty((len(mesh.vertices), 3), np.float32)
    mesh.vertices.foreach_get("co", vertices.ravel())
    transform = np.asarray(matrix)
    coords = np.einsum("ij,kj->ik", vertices, transform[:3, :3]) + transform[:3, 3]
    faces = np.empty((len(mesh.loop_triangles), 3), np.int32)
    mesh.loop_triangles.foreach_get("vertices", faces.ravel())
    return coords, faces


def _triangles(mesh, matrix, lo, hi):
    """Discard distant triangles before storing any world geometry."""
    coords, faces = _world_mesh(mesh, matrix)
    for i in range(0, len(faces), _CHUNK):
        tri = _near(coords[faces[i : i + _CHUNK]], lo, hi)
        if len(tri):
            yield tri
