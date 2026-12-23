"""Runs in a fresh Blender process. Never saves the opened file."""

import json
import math
import re
import os
import sys
from collections import Counter
from pathlib import Path

import bpy
from mathutils import Vector

# ruff: noqa: E402
sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root))
sdk_root = Path(os.environ["PHYSBOOTH_QA_SDK"])
sys.path.append(str(sdk_root))
import physbooth

if Path(physbooth.__file__).resolve().parent != sdk_root / "physbooth":
    raise RuntimeError("Blender loaded a different SDK from the QA host")
print("QA_SDK", physbooth.__file__, flush=True)
from physbooth import SceneCatalog, SceneError
from physbooth._legacy import read_property
from physbooth.catalog import _check_scene_identity
from physbooth._engine.environment_lighting import bind_lighting
from physbooth._engine.manager import usable_camera
from physbooth._engine.scene_geometry import SceneGeometry, _Visibility, role
from physbooth._engine.utils.collision_solver import _RoomBoundary
from scripts.release_qa.scene_audit.checks import (
    ROOTS,
    check_object,
    rule_inventory,
    status,
)


def dependencies(assets, add):
    files = []
    packed = 0
    for kind in (
        "images",
        "libraries",
        "fonts",
        "volumes",
        "movieclips",
        "sounds",
        "cache_files",
    ):
        for item in getattr(bpy.data, kind):
            if kind == "images" and item.source in ("GENERATED", "VIEWER"):
                continue
            if item.filepath == "<builtin>":
                continue
            if getattr(item, "packed_file", None) or getattr(
                item, "packed_files", None
            ):
                packed += 1
                continue
            if not item.filepath:
                if item.users:
                    add("dependency.empty", item.name)
                continue
            path = Path(bpy.path.abspath(item.filepath, library=item.library)).resolve()
            if kind == "images" and item.source == "TILED" and "<UDIM>" in str(path):
                paths = [
                    Path(str(path).replace("<UDIM>", str(tile.number)))
                    for tile in item.tiles
                ]
            else:
                paths = [path]
            for p in paths:
                present = p.is_file()
                files.append(
                    dict(kind=kind, name=item.name, path=str(p), present=present)
                )
                if not present:
                    active = item.users > int(item.use_fake_user)
                    add("dependency.missing", str(p), "error" if active else "review")
                elif not p.is_relative_to(assets):
                    add("dependency.external", str(p))
                elif Path(item.filepath).is_absolute():
                    add("dependency.absolute", str(p))
    return dict(packed=packed, files=files)


def animated(obj):
    ad = obj.animation_data
    return bool(ad and (ad.action or ad.drivers or ad.nla_tracks))


def cameras(scene, choices, geometry, add):
    rows = []
    cameras = scene.collection.children.get("Cameras")
    available = set(cameras.all_objects) if cameras else set()
    for view, selection in choices.items():
        name = selection.camera
        cam = scene.objects.get(name)
        row = dict(view=view, camera=name)
        rows.append(row)
        if not cam or not usable_camera(cam):
            add("camera.unusable", name, "error")
            continue
        if cam not in available:
            add("camera.collection", name)
        if animated(cam) or animated(cam.data):
            add("camera.animated", name)
        if cam.data.dof.focus_object:
            add("camera.focus_object", name, "info")
        mat = cam.matrix_world
        if (
            not math.isfinite(mat.determinant())
            or mat.determinant() == 0
            or cam.data.clip_end <= cam.data.clip_start
        ):
            add("camera.invalid_projection", name, "error")
            continue
        if any(abs(s - 1) > 1e-4 for s in mat.to_scale()):
            add("camera.scale", name)
        row["focal_mm"] = cam.data.lens
        mark = selection.support_xyz or cam.get("pb_default_support_xyz")
        if mark is not None:
            point = Vector(mark)
            hit = geometry.support_hit(
                point + Vector((0, 0, 1.9)), Vector((0, 0, -1)), epsilon=0.001
            )
            if not hit or abs(hit[1].z - point.z) > 0.05:
                add(
                    "support.invalid_mark",
                    name + " -> " + (hit[0].name if hit else "miss"),
                    "error",
                )
            row["support"] = hit[0].name if hit else None
            row["mark"] = list(point)
        else:
            # Sample the same six rays as standing initialization, using authored optics.
            _, br, bl, tl = cam.data.view_frame(scene=scene)
            hits = []
            for u, v in [
                (0.5, 0.06),
                (0.4, 0.07),
                (0.6, 0.07),
                (0.3, 0.04),
                (0.7, 0.04),
                (0.5, 0.2),
            ]:
                direction = mat.to_quaternion() @ (bl + (br - bl) * u + (tl - bl) * v)
                direction.normalize()
                hit = geometry.support_hit(mat.translation, direction, epsilon=0.001)
                if hit:
                    hits.append(hit[0].name)
                elif direction.z < 0:
                    raw = scene.ray_cast(
                        bpy.context.evaluated_depsgraph_get(),
                        mat.translation,
                        direction,
                    )
                    if (
                        raw[0]
                        and raw[2].z < -0.7
                        and role(raw[4], geometry.rules) == "solid"
                    ):
                        add("geometry.downward_hit", f"{name}: {raw[4].name}")
            row["hits"] = hits
            if not hits:
                add("support.no_ray", name)
    return rows


def geometry_inventory(scene, geometry, add):
    graph = bpy.context.evaluated_depsgraph_get()
    visibility = _Visibility(scene, geometry.rules)
    sources = set(scene.objects)
    kinds = {}
    counts = Counter()
    evaluated = set()
    for item in graph.object_instances:
        if not item.show_self or item.object.type != "MESH":
            continue
        obj = item.object.original
        sources.add(obj)
        evaluated.add(obj)
        if obj not in kinds:
            kinds[obj] = role(obj, geometry.rules)
        instance = item.is_instance
        if instance:
            counts["instances"] += 1
        if kinds[obj] == "nonphysical":
            continue
        if kinds[obj] == "solid" and not visibility.allows(item):
            counts["hidden_filtered"] += 1
            continue
        if (
            not math.isfinite(item.matrix_world.determinant())
            or item.matrix_world.determinant() == 0
        ):
            add("geometry.singular", obj.name)
            continue
        counts["physical_instances" if instance else "physical_meshes"] += 1
    collision = scene.collection.children.get("Collision")
    proxies = set(collision.all_objects) if collision else set()
    for obj in sorted(sources, key=lambda o: o.name):
        if obj.type != "MESH":
            continue
        kind = role(obj, geometry.rules)
        counts[kind] += 1
        check_object(obj.name, kind, geometry._blocks_support(obj), add)
        declared = read_property(obj, "pb_physical_role")
        if declared not in (None, "solid", "nonphysical", "collision_only"):
            add(
                "collision.invalid_role",
                f"{obj.name}: {declared!r} resolves to {kind}",
                "error",
            )
        boundary = read_property(obj, "pb_room_boundary_v1") is not None
        if boundary:
            try:
                _RoomBoundary.read(obj)
            except (KeyError, ValueError, TypeError):
                add("collision.room_bounds", obj.name, "error")
        if kind == "collision_only":
            if obj not in proxies:
                add("collision.collection", obj.name)
            if not obj.hide_render and obj in visibility.direct:
                add("collision.visible_proxy", obj.name)
            if not boundary and obj not in evaluated:
                add("collision.inactive_proxy", obj.name, "error")
        elif (
            boundary or declared == "collision_only" or read_property(obj, "pb_collision_only")
        ):
            add("collision.disabled_proxy", obj.name)
        if obj.hide_render or obj not in visibility.direct:
            continue
        empty = {
            i for i, slot in enumerate(obj.material_slots) if slot.material is None
        }
        if empty:
            used = sum(f.material_index in empty for f in obj.data.polygons)
            if used:
                add("material.empty_slot", f"{obj.name}: {used} faces")
            else:
                add("material.unused_slot", obj.name, "info")
        if not obj.material_slots:
            counts["no_material"] += 1
        if re.search(
            r"(?:^|[ _.-])(paving|floor|pavement|stone[ _-]?slab|ground)(?:[ _.-]|$)",
            obj.name,
            re.I,
        ):
            # A one-sided walking surface can look fine while rejecting standing rays.
            faces = obj.data.polygons
            if 0 < len(faces) <= 32:
                normal_matrix = obj.matrix_world.to_3x3().inverted_safe().transposed()
                if all((normal_matrix @ f.normal).normalized().z < -0.7 for f in faces):
                    add("geometry.downward_floor", obj.name)
        if animated(obj):
            counts["animated_meshes"] += 1
    return dict(
        counts=counts,
        rules=rule_inventory(geometry.rules, [s.name for s in sources], add),
    )


def lighting(scene, info, add):
    root = scene.collection.children.get("PB_Lighting")
    if len(info.lighting_conditions) != 2:
        if root and root.get("pb_binding"):
            add("lighting.undeclared_binding", root.name)
        return []
    if not root:
        add("lighting.missing", "PB_Lighting", "error")
        return []
    default = info.default_lighting
    shader = root.get("pb_shader")
    factor = (
        shader.nodes.get("PB_DayFactor")
        if isinstance(shader, bpy.types.ShaderNodeTree)
        else None
    )
    if (
        factor
        and factor.type == "VALUE"
        and factor.outputs[0].default_value != float(default == "day")
    ):
        add("lighting.saved_factor", default)
    variants = {}
    for condition in info.lighting_conditions:
        group = root.children.get("PB_" + condition.title())
        if group:
            if group.hide_render != (condition != default) or group.hide_viewport != (
                condition != default
            ):
                add("lighting.saved_visibility", group.name)
            variants[condition] = set(group.all_objects)
            for obj in variants[condition]:
                if (
                    obj.type == "CAMERA"
                    or read_property(obj, "pb_physical_role") == "collision_only"
                    or read_property(obj, "pb_collision_only")
                ):
                    add("lighting.variant_geometry", obj.name)
    if len(variants) == 2:
        for obj in variants["day"] & variants["night"]:
            add("lighting.shared_variant", obj.name)
    rows = []
    # bind_lighting requires the original saved World. Restore before each trial.
    original = scene.world
    for condition in (default, "night" if default == "day" else "day"):
        scene.world = original
        try:
            bind_lighting(scene, condition, default)
        except ValueError as exc:
            add("lighting.binding", f"{condition}: {exc}", "error")
            continue
        visible = _Visibility(scene, ()).direct
        other = "night" if condition == "day" else "day"
        group = root.children["PB_" + condition.title()]
        if scene.world != group["pb_world"] or factor.outputs[0].default_value != float(
            condition == "day"
        ):
            add("lighting.switch", condition, "error")
        for obj in variants[other] & visible:
            if not obj.hide_render and obj.type == "LIGHT":
                add("lighting.emitter_leak", f"{condition}: {obj.name}", "error")
        rows.append(
            dict(
                condition=condition,
                world=scene.world.name,
                lights=sum(o.type == "LIGHT" and not o.hide_render for o in visible),
            )
        )
    return rows


def inspect(assets, name):
    catalog = SceneCatalog(assets)
    info = catalog.get(name)
    choices = {
        v: catalog._resolve(name, None, None, initial_viewport=v)
        for v in info.initial_viewports
    }
    selection = choices["default"]
    bpy.ops.wm.open_mainfile(
        filepath=str(selection.path), use_scripts=False, load_ui=False
    )
    scene = bpy.context.scene
    issues = {}

    def add(code, detail, severity="review"):
        item = issues.setdefault(code, dict(severity=severity, count=0, examples=[]))
        if severity == "error":
            item["severity"] = severity
        item["count"] += 1
        if len(item["examples"]) < 6:
            item["examples"].append(detail)

    try:
        _check_scene_identity(scene, name, info.version)
    except SceneError as exc:
        add("scene.identity", str(exc), "error")
    names = set(scene.collection.children.keys())
    for missing in sorted(ROOTS - names):
        add("structure.missing", missing)
    for extra in sorted(names - ROOTS):
        add("structure.extra", extra)
    if len(bpy.data.scenes) > 1:
        add("structure.extra_scene", list(bpy.data.scenes.keys()))
    if scene.collection.objects:
        add("structure.loose", len(scene.collection.objects))
    if not info.cameras_indexed:
        add("camera.implicit", "No explicit viewport map")
    for cam in scene.objects:
        if cam.type == "LIGHT" and (
            not math.isfinite(cam.data.energy) or cam.data.energy < 0
        ):
            add("lighting.invalid_energy", cam.name)
        if cam.type == "CAMERA" and cam.name not in info.cameras:
            add("camera.unlisted", cam.name, "info")
    if scene.camera is None or scene.camera.name != selection.camera:
        add(
            "camera.saved_default",
            scene.camera.name if scene.camera else "none",
            "info",
        )
    if abs(scene.unit_settings.scale_length - 1) > 1e-6:
        add("geometry.units", scene.unit_settings.scale_length)
    owner = bpy.data.collections.new("QA empty owner")
    geom = SceneGeometry(scene, owner, selection.rules or [])
    for obj in geom.room_proxies():
        if obj.hide_render:
            obj.hide_viewport = True
    bpy.context.view_layer.update()
    data = dict(
        scene=name,
        scene_version=info.version,
        blender=bpy.app.version_string,
        active=scene.name,
        collections=sorted(names),
        dependencies=dependencies(assets, add),
        geometry=geometry_inventory(scene, geom, add),
        cameras=cameras(scene, choices, geom, add),
        lighting=lighting(scene, info, add),
        issues=issues,
    )
    data["status"] = status(issues)
    return data


if __name__ == "__main__":
    assets, scene_id, output = sys.argv[sys.argv.index("--") + 1 :]
    data = inspect(Path(assets), scene_id)
    Path(output).write_text(json.dumps(data, allow_nan=False, indent=2))
