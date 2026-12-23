"""Read-only observations in the QA subprocess, never sent over the planner socket."""

import json
import os
import sys
import traceback
from pathlib import Path

# ruff: noqa: E402  -- the Blender interpreter needs our local SDK before imports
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
from physbooth._engine.lighting_devices import DEVICE_ID
from physbooth._engine.camera_meter_target import _ray

dest = Path.cwd().parent


def dump(name, info):
    with (dest / name).open("a") as f:
        print(json.dumps(info, default=str), file=f, flush=True)


def check(session):
    m = session.manager
    a = m.actor
    sc = bpy.context.scene
    cam = sc.camera
    anc = a.anchors()
    g = bpy.context.evaluated_depsgraph_get()
    world = cam.matrix_world
    ret = {
        "device": sc.cycles.device,
        "camera": cam.name,
        "pos": list(world.translation),
        "axis": list(-world.col[2].xyz.normalized()),
        "actor": list(a.mount.matrix_world.translation),
        "rot": list(a.mount.rotation_euler),
        "actual_focus": cam.data.dof.focus_distance,
        "mark": list(cam.get("pb_default_support_xyz", [])),
    }
    for key in ("head", "chest", "waist", "left_foot", "right_foot"):
        p = anc[key]["position"]
        uv = world_to_camera_view(sc, cam, p)
        info = {"uv": list(uv), "xyz": list(p)}
        if 0 <= uv.x <= 1 and 0 <= uv.y <= 1 and uv.z > 0:
            hit, reason = _ray(sc, uv=uv)
            info["surface"] = (
                ("actor" if m.geometry._owned(hit[0]) else hit[0].name)
                if hit
                else reason
            )
        ret[key] = info
    if not (dest / "support.json").exists():
        pts = []
        for obj in a.owner.objects:
            if (
                obj.type != "MESH"
                or obj.hide_render
                or obj.get(DEVICE_ID)
            ):
                continue
            v = obj.evaluated_get(g)
            p = np.empty((len(v.data.vertices), 3), np.float32)
            if not len(p):
                continue
            v.data.vertices.foreach_get("co", p.ravel())
            t = np.array(v.matrix_world)
            pts.append(p @ t[:3, :3].T + t[:3, 3])
        pts = np.vstack(pts)
        lo = pts[:, 2].min()
        feet = pts[pts[:, 2] < lo + 0.23]
        left, right = [
            np.array(anc[k]["position"][:2]) for k in ("left_foot", "right_foot")
        ]
        mask = np.linalg.norm(feet[:, :2] - left, axis=1) < np.linalg.norm(
            feet[:, :2] - right, axis=1
        )
        sup = {"lowest": lo, "top": pts[:, 2].max(), "verts": len(pts), "feet": []}
        for side in [mask, ~mask]:
            xyz = feet[side]
            if not len(xyz):
                sup["feet"].append({})
                continue
            P = Vector(xyz[xyz[:, 2].argmin()])
            hit = m.geometry.support_hit(
                P + Vector((0, 0, 0.22)), Vector((0, 0, -1)), max_distance=1.7
            )
            d = {"sole": list(P)}
            if hit:
                d.update(
                    surface=hit[0].name, gap_mm=(P.z - hit[1].z) * 1000, normal=hit[2].z
                )
            sup["feet"].append(d)
        dump("support.json", sup)
    if dest.name.startswith("seq_"):
        state = session.runtime.state()
        ret["state"] = {k: v for k, v in state.items() if not k.startswith("actor.")}
    return ret


orig = worker.Session.capture


def capture(self, final=False):
    res = orig(self, final)
    try:
        dump("probes.jsonl", dict(final=final, **check(self)))
    except Exception:
        dump("probe-errors.jsonl", dict(error=traceback.format_exc()))
    return res


if __name__ == "__main__":
    worker.Session.capture = capture
    worker.main()
