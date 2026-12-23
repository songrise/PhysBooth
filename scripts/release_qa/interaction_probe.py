"""Private, read-only checks of the Blender state accompanying each SDK capture."""

import json
import os
import sys
import traceback
from pathlib import Path

# ruff: noqa: E402
sys.dont_write_bytecode = True
sdk_root = Path(os.environ["PHYSBOOTH_QA_SDK"])
sys.path.append(str(sdk_root))
import physbooth

if Path(physbooth.__file__).resolve().parent != sdk_root / "physbooth":
    raise RuntimeError("Blender loaded a different SDK from the QA host")
print("QA_SDK", physbooth.__file__, flush=True)
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from physbooth import worker
from physbooth._engine.camera_meter_target import _ray
from physbooth._engine.lighting_devices import DEVICE_ID, ENABLED
from physbooth._engine.scene_geometry import role


folder = Path.cwd().parent
down = Vector((0, 0, -1))


def points(objs, graph):
    for obj in objs:
        mesh = obj.evaluated_get(graph)
        p = np.empty((len(mesh.data.vertices), 3), np.float32)
        mesh.data.vertices.foreach_get("co", p.ravel())
        t = np.array(mesh.matrix_world)
        yield p @ t[:3, :3].T + t[:3, 3]


def soles(vertices, anchors, geo):
    """Three spaced samples on each visible shoe. Do not use the hidden driver mesh."""
    feet = [np.array(anchors[k + "_foot"]["position"]) for k in ("left", "right")]
    near = vertices[vertices[:, 2] < max(p[2] for p in feet) + 0.1]
    d = np.stack([np.linalg.norm(near - p, axis=1) for p in feet])
    results = []
    for i in range(2):
        part = near[(d.argmin(axis=0) == i) & (d[i] < 0.36)]
        samples = []
        for _ in range(3):
            if not len(part):
                break
            p = part[part[:, 2].argmin()]
            hit = geo.support_hit(Vector(p) - 0.18 * down, down, max_distance=1.6)
            row = dict(xyz=p.tolist())
            if hit:
                row.update(
                    gap_mm=round(float(p[2] - hit[1].z) * 1000, 2),
                    surface=hit[0].name,
                    normal=hit[2].z,
                )
            samples.append(row)
            part = part[np.linalg.norm(part[:, :2] - p[:2], axis=1) > 0.055]
        results.append(samples)
    return results


def crossing(scene, graph, geo, p, q):
    """Find a surface crossing along a segment. Open surfaces require review."""
    delta = q - p
    if delta.length < 1e-4:
        return None
    ray = delta.normalized()
    for _ in range(20):
        length = (q - p).dot(ray)
        if length < 1e-4:
            return None
        ok, point, _, _, obj, matrix = scene.ray_cast(graph, p, ray, distance=length)
        if not ok:
            return None
        if not geo._owned(obj):
            kind = role(obj, geo.rules)
            if kind == "collision_only" or (
                kind == "solid" and geo._visible_hit(obj, matrix, graph)
            ):
                return obj.name
        p = point + ray * 0.0005
    return "inconclusive"


def inspect(session, final):
    manager = session.manager
    actor = manager.actor
    geo = manager.geometry
    scene = bpy.context.scene
    cam = scene.camera
    graph = bpy.context.evaluated_depsgraph_get()
    world = cam.matrix_world
    meshes = [
        o
        for o in actor.owner.objects
        if o.type == "MESH" and not o.hide_render and DEVICE_ID not in o
    ]
    devices = {}
    for o in actor.owner.objects:
        if DEVICE_ID in o and o.get(ENABLED, True):
            devices[o[DEVICE_ID]] = dict(
                position=list(o.matrix_world.translation),
                energy=getattr(o.data, "energy", None),
                axis=list(-o.matrix_world.col[2].xyz.normalized()),
            )
    data = dict(
        placed=actor.placed,
        visible=len(meshes),
        final=final,
        devices=devices,
        camera=cam.name,
        device=scene.cycles.device,
        matrix=[list(r) for r in world],
        wrapper=[list(r) for r in manager.camera_wrapper._get_matrix_from_state()],
        lens=cam.data.lens,
        focus=cam.data.dof.focus_distance,
        override=bool(cam.data.dof.focus_object),
        frame=scene.frame_current,
        depth=scene.render.image_settings.color_depth,
        mount=list(actor.mount.matrix_world.translation),
        yaw=actor.mount.rotation_euler.z,
        proxy=[
            o.name for o in actor.owner.objects if o.get("pb_proxy") and o.hide_render
        ],
        authored_lights=sorted(
            (o.name, o.data.energy, o.hide_render)
            for o in scene.objects
            if o.type == "LIGHT" and not geo._owned(o)
        ),
    )
    if not actor.placed:
        if folder.name.endswith("moroccan_riad"):
            data["poolside"] = list(actor._support((0.4, 0.1)))
        return data
    anchors = actor.anchors()
    bones = actor.rig.evaluated_get(graph).pose.bones
    data["pose"] = {
        k: list(bones[o.name].rotation_quaternion)
        for k, o in actor.joints.items()
        if k in ("head", "left_elbow", "right_elbow", "left_shoulder", "right_shoulder")
    }
    data["projections"] = {}
    for key in (
        "head",
        "chest",
        "waist",
        "left_shoulder",
        "right_shoulder",
        "left_foot",
        "right_foot",
    ):
        p = anchors[key]["position"]
        uv = world_to_camera_view(scene, cam, p)
        surface = None
        if 0 <= uv.x <= 1 and 0 <= uv.y <= 1 and uv.z > 0:
            hit, reason = _ray(scene, uv=uv)
            surface = (
                ("actor" if geo._owned(hit[0]) else hit[0].name) if hit else reason
            )
        data["projections"][key] = dict(uv=list(uv), surface=surface, xyz=list(p))
    data["focus_depth"] = (anchors["head"]["position"] - world.translation).dot(
        -world.col[2].xyz.normalized()
    )
    data["crossings"] = {}
    for key, device in devices.items():
        center = Vector(device["position"])
        direction = anchors["head"]["position"] - center
        device["head_cosine"] = direction.normalized().dot(Vector(device["axis"]))
        device["obstruction"] = crossing(
            scene, graph, geo, center, anchors["head"]["position"]
        )
    proxy = next((o for o in actor.owner.objects if o.get("pb_proxy")), None)
    if proxy:
        data["driver_pelvis"] = list(
            proxy.matrix_world @ proxy.pose.bones["pelvis"].head
        )
        data["contact"] = getattr(session, "contacts", [])
    for key in (
        "left_hip",
        "right_hip",
        "left_knee",
        "right_knee",
        "right_shoulder",
        "left_shoulder",
        "left_elbow",
        "right_elbow",
        "spine2",
        "neck",
    ):
        if key not in actor.joints:
            continue
        b = bones[actor.joints[key].name]
        mat = actor.rig.matrix_world
        obj = crossing(scene, graph, geo, mat @ b.head, mat @ b.tail)
        if obj:
            data["crossings"][key] = obj
    if meshes and (not (folder / "feet.json").exists() or final):
        verts = np.concatenate(list(points(meshes, graph)))
        data["feet"] = soles(verts, anchors, geo)
        if not final:
            (folder / "feet.json").write_text(json.dumps(data["feet"]))
    return data


original = worker.Session.capture
previous = None


def capture(self, final=False):
    global previous
    result = original(self, final)
    try:
        row = inspect(self, final)
        pos = bpy.context.scene.camera.matrix_world.translation.copy()
        if previous is not None:
            row["path_crossing"] = crossing(
                bpy.context.scene,
                bpy.context.evaluated_depsgraph_get(),
                self.manager.geometry,
                previous,
                pos,
            )
        previous = pos
    except Exception:
        row = dict(error=traceback.format_exc())
    with (folder / "actual.jsonl").open("a") as f:
        print(json.dumps(row, allow_nan=False), file=f)
    return result


if __name__ == "__main__":
    worker.Session.capture = capture
    worker.main()
