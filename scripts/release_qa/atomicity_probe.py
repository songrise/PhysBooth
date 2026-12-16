"""QA worker only. Inspect the transaction boundary before another capture runs."""

import json
from pathlib import Path
import sys
import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_probe import render_snapshot  # noqa: E402
from consistency_probe import snapshot, worker  # noqa: E402
from physbooth._engine import camera_exposure, camera_exposure_motion, camera_flash  # noqa: E402
from physbooth._engine.camera_meter_target import TARGET_ID  # noqa: E402

original = worker.Session.transaction
execute = worker.Session.action
capture = worker.Session.capture
load = worker.Session.load


def state(session):
    sc = session.runtime.scene
    data = sc.camera.data
    observed = snapshot(session)
    # A file rollback can discard private scratch images. Track these separately.
    observed["ids"].pop("images")
    observed["ids"]["actions"] = sum(x.users > 0 for x in bpy.data.actions)
    observed.update(
        render_settings=render_snapshot(sc),
        camera_lock=data.get(camera_exposure.LOCK_KEY),
        seed=sc.cycles.seed,
        runtime=session.runtime.state(),
        targets={o.name: o[TARGET_ID] for o in sc.objects if TARGET_ID in o},
        exposure=sc.view_settings.exposure,
        properties={
            k: data.get(k)
            for k in (
                camera_exposure.STATE_KEY,
                camera_exposure_motion.STATE_KEY,
                camera_flash.STATE_KEY,
            )
        },
        scene_ae=sc.get(camera_exposure.STATE_KEY),
        lock=sc.get(camera_exposure.LOCK_KEY),
        timeline=[sc.frame_current, sc.frame_subframe],
        render=[
            sc.render.use_compositing,
            sc.render.use_motion_blur,
            sc.render.use_sequencer,
        ],
        checkpoints=sorted(session.snapshots),
    )
    return observed


def action(self, name, args, before, index):
    result = execute(self, name, args, before, index)
    if getattr(self, "audit", None) is not None:
        self.audit["executed"].append(name)
        current = self.runtime.state()
        self.audit["changed"].extend(
            k for k, v in current.items() if before.get(k) != v
        )
    return result


def fail_capture(self, final=False):
    result = capture(self, final)
    if getattr(self, "inject", False):
        self.audit["injected"] = True
        raise RuntimeError("Release QA injected after capture")
    return result


def reload_file(self, *args, **kwargs):
    result = load(self, *args, **kwargs)
    if getattr(self, "audit", None) is not None:
        self.audit["reopened"] = True
    return result


def transaction(self, request):
    if request["op"] not in ("apply", "step") or not self.snapshots:
        return original(self, request)
    self.audit = dict(
        animation_users={x.name: x.users for x in bpy.data.actions},
        before=state(self),
        executed=[],
        changed=[],
        injected=False,
        reopened=False,
    )
    # Only this dedicated QA worker recognizes the end marker for a late failure.
    self.inject = request["op"] == "step" and request["actions"][-1] == dict(
        action="set_iso", params=dict(iso=800)
    )
    try:
        return original(self, request)
    finally:
        self.inject = False
        self.audit["after"] = state(self)
        with (Path.cwd().parent / "transactions.jsonl").open("a") as stream:
            print(json.dumps(self.audit, allow_nan=False), file=stream)
        self.audit = None


if __name__ == "__main__":
    worker.Session.action = action
    worker.Session.load = reload_file
    worker.Session.capture = fail_capture
    worker.Session.transaction = transaction
    worker.main()
