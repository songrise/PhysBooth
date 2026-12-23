"""Read evaluated geometry after each actual capture, outside the planner protocol."""

import json
import os
import sys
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
from physbooth import worker
from physbooth._engine import camera_exposure, camera_flash
from physbooth._engine.lighting_devices import DEVICE_ID
from physbooth._engine.camera_controls import AUTO_FOCUS_KEY


def matrix(value):
    return [list(row) for row in value]


def snapshot(session):
    scene = bpy.context.scene
    graph = bpy.context.evaluated_depsgraph_get()
    cam = scene.camera.evaluated_get(graph)
    data = cam.data
    manager = session.manager
    actor = manager.actor
    rig = actor.rig.evaluated_get(graph)
    bones = rig.pose.bones
    head = rig.matrix_world @ bones[actor.joints["head"].name].head
    head.z += 0.095  # SDK's head focus target
    lights = {}
    for obj in scene.objects:
        if DEVICE_ID not in obj:
            continue
        lamp = obj.evaluated_get(graph)
        key = lamp[DEVICE_ID]
        if key in lights:
            raise RuntimeError("Duplicate light ID")
        lights[key] = dict(
            type=lamp.data.type.lower(),
            enabled=not lamp.hide_render,
            energy=lamp.data.energy,
            size=lamp.data.size,
            transform=matrix(lamp.matrix_world),
            color=list(lamp.data.color),
        )
    ae = camera_exposure.read_state(scene)
    flash = camera_flash.read_state(scene)
    return dict(
        ids={
            k: len(getattr(bpy.data, k))
            for k in (
                "objects",
                "lights",
                "meshes",
                "images",
                "materials",
                "cameras",
                "actions",
            )
        },
        device=scene.cycles.device,
        camera=matrix(cam.matrix_world),
        focal_length_mm=data.lens,
        focus_distance=data.dof.focus_distance,
        focus_override=data.dof.focus_object is not None,
        focus_mode="AF-C" if data.get(AUTO_FOCUS_KEY, True) else "MF",
        dof=data.dof.use_dof,
        f_stop=data.dof.aperture_fstop,
        iso=ae["iso"],
        camera_mode=ae["mode"],
        shutter_seconds=ae["shutter_seconds"],
        flash={k: flash[k] for k in ("enabled", "sync", "ttl_enabled")},
        wrapper=matrix(manager.camera_wrapper._get_matrix_from_state()),
        actor=matrix(actor.mount.evaluated_get(graph).matrix_world),
        joints={
            key: matrix(bones[joint.name].matrix_basis)
            for key, joint in actor.joints.items()
        },
        head=list(head),
        cached_head=list(manager.anchors["head"]["position"]),
        lights=lights,
    )


capture = worker.Session.capture


def observed(self, final=False):
    result = capture(self, final)
    with (Path.cwd().parent / "blender.jsonl").open("a") as stream:
        print(json.dumps(snapshot(self), allow_nan=False), file=stream)
    return result


if __name__ == "__main__":
    worker.Session.capture = observed
    worker.main()
