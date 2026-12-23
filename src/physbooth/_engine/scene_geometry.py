"""Physical scene roles and evaluated placements for a single Blender session."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from weakref import WeakSet

import bpy
from mathutils import Vector

from .._legacy import read_property
from .collision_index import CollisionIndex, MeshCache
from .mesh_sweep import _triangles
from .scene_visibility import camera_surface_kind


def _excluded(obj, rules):
    return any(
        r.get("enabled", True) and r.get("exclude_pattern")
        and fnmatchcase(obj.name, r["exclude_pattern"])
        for r in rules
    )


def role(obj, rules):
    """Resolve a source role before testing its particular collection path."""
    if obj.type != "MESH" or _excluded(obj, rules):
        return "nonphysical"
    value = read_property(obj, "pb_physical_role", "solid")
    if read_property(obj, "pb_collision_only"):
        value = "collision_only"
    includes = []
    for rule in rules:
        if not rule.get("enabled", True):
            continue
        if "role" in rule:
            if fnmatchcase(obj.name, rule["pattern"]):
                value = rule["role"]
        elif rule.get("pattern"):
            includes.append(rule["pattern"])
    if includes and not any(fnmatchcase(obj.name, pattern) for pattern in includes):
        return "nonphysical"
    if value == "collision_only":
        return value
    if value == "nonphysical" or obj.hide_render or camera_surface_kind(obj) == "ignored":
        return "nonphysical"
    return "solid"


def _collections(root):
    """Follow every renderable path, including objects linked more than once."""
    visited = set()
    todo = [root]
    while todo:
        collection = todo.pop()
        if collection.hide_render or collection in visited:
            continue
        visited.add(collection)
        yield collection
        todo.extend(collection.children)


def _members(root):
    return {obj for collection in _collections(root) for obj in collection.objects}


@dataclass(eq=False)
class Placement:
    """Persistent source and copied transform, never an iterator-owned Blender ID."""

    source: object
    matrix_world: object
    name: str
    corners: tuple
    collision_only: bool
    cache: MeshCache | None = None
    generator: object = None

    def triangles(self, graph, lo, hi):
        mesh = self.source.evaluated_get(graph).data
        if self.cache is not None:
            return self.cache.triangles(self, mesh, lo, hi)
        return _triangles(mesh, self.matrix_world, lo, hi)


class _Visibility:
    def __init__(self, scene, rules):
        self.direct = _members(scene.collection)
        self.groups = {}
        self.rules = rules
        self.generators = {}

    def allows(self, instance):
        source = instance.object.original
        if not instance.is_instance:
            return source in self.direct
        parent = instance.parent
        if not parent:
            return False
        generator = parent.original
        if generator not in self.generators:
            # An explicit exclusion can target a whole particle/geometry system.
            # A helper without a surface can still generate solid instances.
            self.generators[generator] = (
                generator in self.direct and not parent.hide_render
                and not _excluded(generator, self.rules)
            )
        if not self.generators[generator]:
            return False
        # A collection can be hidden at its storage location and instanced
        # from a visible location. Follow the instancer's own collection path.
        root = parent.instance_collection
        if root is None:
            return True
        root = root.original
        if root not in self.groups:
            self.groups[root] = _members(root)
        return source in self.groups[root]


_sessions = WeakSet()


def _invalidate(scene, graph):
    # Only private, SDK-managed scenes opt in. Blender removes this handler on
    # file load. Rebinding after a file rollback creates a fresh SceneGeometry.
    for geo in tuple(_sessions):
        if geo.index is None or geo.scene != scene:
            continue
        try:
            dirty = geo._dirty(graph)
        except (ReferenceError, RuntimeError):
            # An ID may have been removed during a dependency graph rebuild.
            dirty = True
        if dirty:
            geo.index = None


class SceneGeometry:
    """Filter scene geometry independently of the selected actor and camera."""

    def __init__(self, scene, owner, rules, *, cache=False):
        self.scene = scene
        self.owner = owner
        self.rules = rules
        self.cache = cache and owner is not None
        self.index = None
        if self.cache:
            _sessions.add(self)
            handlers = bpy.app.handlers.depsgraph_update_post
            if _invalidate not in handlers:
                handlers.append(_invalidate)

    def _dirty(self, graph):
        # Linking a portable light tags every collection and thousands of
        # objects for shading. Check that the authored layout is unchanged
        # before ignoring that fan-out. Moved or deformed obstacles still win.
        light = graph.id_type_updated("LIGHT") and any(
            isinstance(c.id, bpy.types.Object) and c.id.type == "LIGHT"
            and self._owned(c.id.original) for c in graph.updates
        )
        for change in graph.updates:
            obj = change.id.original
            if isinstance(obj, bpy.types.Object):
                if obj.type in {"CAMERA", "LIGHT"} or self._owned(obj):
                    continue
                if not light or change.is_updated_transform:
                    return True
                if change.is_updated_geometry and obj in self._physical:
                    return True
            elif isinstance(obj, bpy.types.Collection):
                if obj != self.owner and not light:
                    return True
            elif isinstance(obj, (bpy.types.Mesh, bpy.types.Material, bpy.types.ShaderNodeTree)):
                return True
        return light and self._layout != self._layout_key()

    def _layout_key(self):
        # Include collection paths: linking the same source under a visible
        # parent can change its role without changing the scene object count.
        return tuple(
            (c.as_pointer(), c.hide_viewport, tuple(
                (o.as_pointer(), o.name, o.hide_render, o.hide_viewport, o.visible_camera)
                for o in c.objects
            ))
            for c in _collections(self.scene.collection) if c != self.owner
        )

    def _owned(self, obj):
        return self.owner is not None and self.owner.objects.get(obj.name) == obj

    def _visible_hit(self, obj, matrix, graph):
        # Blender's scene ray gives the original object and the hit transform,
        # but no instancer. Resolve ambiguous copies against the evaluated graph.
        if matrix == obj.matrix_world and self.scene.objects.get(obj.name) == obj:
            return any(
                collection.objects.get(obj.name) == obj
                for collection in _collections(self.scene.collection)
            )
        visibility = _Visibility(self.scene, self.rules)
        return any(
            item.show_self and item.object.original == obj
            and item.matrix_world == matrix and visibility.allows(item)
            for item in graph.object_instances
        )

    def _blocks_support(self, obj):
        return any(
            r.get("blocks_support") and r.get("enabled", True)
            and fnmatchcase(obj.name, r["exclude_pattern"]) for r in self.rules
        )

    def _support_without_actor(self, graph, origin, ray, max_distance):
        # A sole and its floor can coincide exactly. Advancing the ray past
        # the sole would also skip the floor. Recast against evaluated scene
        # meshes without touching object visibility or the dependency graph.
        direction = ray.normalized()
        bounds = None
        if max_distance is not None:
            end = origin + direction * max_distance
            bounds = [(min(a, b), max(a, b)) for a, b in zip(origin, end)]
        nearest = None
        distance = max_distance if max_distance is not None else float("inf")
        for item in self._placements(graph, bounds, support=True, blockers=True):
            world = item.matrix_world
            inverse = world.inverted()
            local_ray = inverse.to_3x3() @ direction
            hit, point, normal, _ = item.source.ray_cast(
                inverse @ origin, local_ray, depsgraph=graph
            )
            if not hit:
                continue
            point = world @ point
            depth = (point - origin).dot(direction)
            if depth < 0 or depth > distance:
                continue
            distance = depth
            normal = (inverse.to_3x3().transposed() @ normal).normalized()
            # A closer wall or water surface must still mask deeper floors.
            nearest = None if self._blocks_support(item.source) or normal.z < 0.7 else (
                item.source, point, normal, world
            )
        return nearest

    def support_hit(self, origin, ray, *, max_distance=None, epsilon=1e-5):
        graph = bpy.context.evaluated_depsgraph_get()
        start = origin
        for _ in range(64):
            hit, point, normal, _, obj, matrix = self.scene.ray_cast(graph, origin, ray)
            if not hit or (max_distance is not None and (point - start).length > max_distance):
                return None
            if self._owned(obj):
                return self._support_without_actor(graph, start, ray, max_distance)
            blocks = self._blocks_support(obj)
            if (blocks or role(obj, self.rules) == "solid") and self._visible_hit(obj, matrix, graph):
                if blocks or normal.z < 0.7:
                    return None
                return obj, point, normal, matrix
            origin = point + ray * epsilon
        return None

    def room_proxies(self):
        return (
            obj for obj in self.scene.objects
            if read_property(obj, "pb_room_boundary_v1") is not None and role(obj, self.rules) == "collision_only"
        )

    def _placements(self, graph, bounds, *, support, blockers=False, camera=False):
        # Keep support rays live, including explicitly excluded support blockers.
        if not self.cache or support or any(obj.is_instancer for obj in self.owner.objects):
            yield from self._scan(graph, bounds, support, blockers, camera)
            return
        stamp = (graph.as_pointer(), self.scene.frame_current_final, repr(self.rules))
        if self.index is None or self._stamp != stamp:
            self.index = None
            index = CollisionIndex(self._scan(graph, None, support=False))
            self._physical = {p.source for p in index.items}
            self._physical.update(p.generator for p in index.items if p.generator)
            self._layout = self._layout_key()
            self._stamp = stamp
            self.index = index
        yield from self.index.query(bounds)
        if camera and not self.owner.hide_render:
            # Session-owned subjects, attached props and reflectors may move
            # between every query. Never keep their geometry in the static table.
            for obj in self.owner.objects:
                kind = role(obj, ())
                if kind == "nonphysical":
                    continue
                ev = graph.objects.get(obj.name)
                if ev is not None and not ev.hide_viewport and not obj.hide_get():
                    yield from self._place(
                        ev, ev.matrix_world.copy(), obj.name_full, bounds, kind == "collision_only"
                    )

    def _scan(self, graph, bounds, support, blockers=False, camera=False):
        visibility = _Visibility(self.scene, self.rules)
        kinds = {}
        for index, item in enumerate(graph.object_instances):
            obj = item.object
            if not item.show_self or obj.type != "MESH":
                continue
            source = obj.original
            if source not in kinds:
                if self._owned(source):
                    # Scene name exclusions must never hide the session actor
                    # from the camera. Other queries handle the actor separately.
                    kinds[source] = role(source, ()) if camera else "nonphysical"
                elif blockers and self._blocks_support(source):
                    kinds[source] = "blocker"
                else:
                    kinds[source] = role(source, self.rules)
            kind = kinds[source]
            if kind == "nonphysical" or read_property(source, "pb_room_boundary_v1") is not None:
                continue
            if kind == "collision_only":
                if support:
                    continue
            elif not visibility.allows(item):
                continue
            name = source.name_full
            if item.is_instance:
                name = f"{name}#{index}"
            generator = item.parent.original if item.is_instance and item.parent else None
            yield from self._place(
                obj, item.matrix_world.copy(), name, bounds, kind == "collision_only", generator
            )

    @staticmethod
    def _place(obj, world, name, bounds, collision_only, generator=None):
        if world.to_3x3().determinant() == 0:
            return
        corners = tuple(world @ Vector(c) for c in obj.bound_box)
        if bounds and any(
            max(values) < lo or min(values) > hi
            for values, (lo, hi) in zip(zip(*corners), bounds)
        ):
            return
        yield Placement(obj.original, world, name, corners, collision_only, generator=generator)

    def support_surfaces(self, graph, bounds):
        return self._placements(graph, bounds, support=True)

    def camera_obstacles(self, graph, bounds):
        return self._placements(graph, bounds, support=False, camera=True)

    def lighting_obstacles(self, graph, bounds):
        return self._placements(graph, bounds, support=False)

    def obstacles(self, rig):
        graph = bpy.context.evaluated_depsgraph_get()
        # The solver only rotates limbs. Include their full reach around each
        # joint, culling distant scenery before allocating inverses and BVHs.
        bounds = None
        if rig and rig.type == "ARMATURE":
            points = [rig.matrix_world @ p for b in rig.pose.bones for p in (b.head, b.tail)]
            if points:
                bounds = [(min(axis) - 1.25, max(axis) + 1.25) for axis in zip(*points)]
        return [*self.room_proxies(), *self._placements(graph, bounds, support=False)]
