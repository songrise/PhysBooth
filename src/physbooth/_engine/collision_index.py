"""Session-local broad phase. Exact sweep and contact tests stay in the callers."""

from collections import OrderedDict

import numpy as np

from .mesh_sweep import _CHUNK, _near, _triangles, _world_mesh


class _Budget:
    """Evict least recently used entries, including when moving to another room."""

    def __init__(self, limit):
        self.limit = limit
        self.used = 0
        self.entries = OrderedDict()

    def get(self, key, cost, build):
        if key in self.entries:
            self.entries.move_to_end(key)
            return self.entries[key][1]
        if cost > self.limit:
            return build()
        while self.used + cost > self.limit:
            _, (size, _) = self.entries.popitem(last=False)
            self.used -= size
        value = build()
        self.entries[key] = cost, value
        self.used += cost
        return value


class _Blocks:
    """World-space blocks per placement. Keep face order for equal-time hits."""

    def __init__(self, mesh, matrix):
        self.vertices, self.faces = _world_mesh(mesh, matrix)
        # Sort face centres into a coarse grid. The grid only determines grouping.
        # Each block's bounds include every vertex, even on very long triangles.
        origin = self.vertices.min(axis=0)
        scale = 63 / np.maximum(self.vertices.max(axis=0) - origin, 1e-12)
        cells = np.empty(len(self.faces), dtype=np.int32)
        for i in range(0, len(cells), _CHUNK):
            mid = self.vertices[self.faces[i:i + _CHUNK]].mean(axis=1)
            xyz = ((mid - origin) * scale).astype(np.int32)
            cells[i:i + len(mid)] = xyz[:, 0] + 64 * xyz[:, 1] + 4096 * xyz[:, 2]
        self.order = np.argsort(cells, kind="stable").astype(np.int32)
        self.size = 128
        n = (len(cells) + self.size - 1) // self.size
        self.lower = np.empty((n, 3))
        self.upper = np.empty_like(self.lower)
        for i in range(0, len(cells), _CHUNK):
            points = self.vertices[self.faces[self.order[i:i + _CHUNK]]].reshape(-1, 3)
            starts = np.arange(0, len(points), 3 * self.size)
            target = slice(i // self.size, i // self.size + len(starts))
            self.lower[target] = np.minimum.reduceat(points, starts)
            self.upper[target] = np.maximum.reduceat(points, starts)

    def query(self, lo, hi):
        hits = np.flatnonzero(((self.upper >= lo) & (self.lower <= hi)).all(axis=1))
        if not hits.size:
            return
        offsets = (hits[:, None] * self.size + np.arange(self.size)).ravel()
        ids = np.sort(self.order[offsets[offsets < len(self.order)]])
        # Match the original chunk boundaries as well as the original winding.
        chunk = ids // _CHUNK
        for subset in np.split(ids, np.flatnonzero(np.diff(chunk)) + 1):
            tri = _near(self.vertices[self.faces[subset]], lo, hi)
            if len(tri):
                yield tri


class CollisionIndex:
    """One evaluated scene snapshot. No evaluated Blender references survive."""

    def __init__(self, placements):
        self.items = list(placements)
        corners = np.asarray([p.corners for p in self.items], dtype=float).reshape(-1, 8, 3)
        self.lower = corners.min(axis=1)
        self.upper = corners.max(axis=1)
        cache = MeshCache()
        for p in self.items:
            p.cache = cache

    def query(self, bounds):
        if not bounds:
            return iter(self.items)
        lo, hi = np.asarray(bounds).T
        ids = np.flatnonzero(((self.upper >= lo) & (self.lower <= hi)).all(axis=1))
        return (self.items[i] for i in ids)


class MeshCache:
    def __init__(self):
        # Budget native trees by triangles. NumPy blocks use 24 bytes/vertex,
        # 16 bytes/triangle plus 48 bytes per 128 triangles.
        self.trees = _Budget(9_000_000)
        self.blocks = _Budget(320 * 1024**2)

    def triangles(self, item, mesh, lo, hi):
        cost = 24 * len(mesh.vertices) + 17 * len(mesh.loop_triangles)
        if len(mesh.loop_triangles) < _CHUNK or cost > self.blocks.limit:
            return _triangles(mesh, item.matrix_world, lo, hi)
        blocks = self.blocks.get(id(item), cost, lambda: _Blocks(mesh, item.matrix_world))
        return blocks.query(lo, hi)
