"""Run inside Blender with the local XBot and gallery. No scene edits or renders."""

from pathlib import Path
import os
import sys

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from physbooth import SceneCatalog
from physbooth._engine.actor import Actor
from physbooth._engine.pose_presets import apply_preset


def counts():
    return tuple(len(group) for group in (bpy.data.objects, bpy.data.meshes, bpy.data.materials))


def transform(actor):
    return next(o for o in actor.owner.objects if o.get("pb_prop")).matrix_world.copy()


def verify():
    catalog = SceneCatalog(os.getenv("PHYSBOOTH_ASSETS", ROOT / "assets-local"))
    owner = bpy.data.collections.new("Session")
    bpy.context.scene.collection.children.link(owner)
    config = dict(actor="XBot", actor_file=str((catalog.assets / "human/XBot.blend").resolve()),
                  correction={}, initial_placement="deferred")
    actor = Actor(owner, config, fresh=True)
    base = counts()
    for scene, name, joint in (
        ("neon_convenience_store", "rain_portrait", "right_wrist"),
        ("dover_white_cliffs", "sea_breeze", "neck"),
        ("chinese_street", "after_school", "spine3"),
        ("attic_art_studio", "color_study", None),
        ("lakeside_cabin", "quiet_cast", None),
        ("victorian_parlor", "next_move", None),
        ("violet_car", "road_trip", None),
        ("school_corridor", "hallway_dribble", None),
        ("subway_platform", "last_train", None),
        ("vintage_natatorium", "pool_break", None),
        ("moroccan_riad", "poolside", None),
    ):
        shot = catalog.shot_presets(scene)[name]
        poses, props = catalog._staging(catalog.get(scene), shot.actor)
        config.update(pose_presets=poses, prop_bindings=props, prop_files={
            k: str(catalog.assets / "props" / f"{k}.json.gz") for k in props
        })
        if not actor.placed:
            apply_preset(actor, config, props=shot.props)
            assert not actor.placed
            assert all(o.hide_render for o in owner.objects if o.get("pb_prop"))
            actor.scene["pb_studio"] = True
            actor.set_pose({"yaw_deg": 20})
            assert actor.placed
            assert all(not o.hide_render for o in owner.objects if o.get("pb_prop"))
            assert (transform(actor).translation - actor.rig.matrix_world @ actor.joints[joint].head).length < 1e-4

        apply_preset(actor, config, shot.initial_pose, [])
        anchor = actor.mount.matrix_world.copy()
        before = {k: b.matrix_basis.copy() for k, b in actor.joints.items()}
        apply_preset(actor, config, props=shot.props)
        original = transform(actor)
        if joint:
            assert (original.translation - actor.rig.matrix_world @ actor.joints[joint].head).length < 1e-4
        assert actor.mount.matrix_world == anchor
        apply_preset(actor, config, props=[])
        assert all(abs(before[k].to_quaternion().dot(b.matrix_basis.to_quaternion())) > 1 - 1e-6
                   for k, b in actor.joints.items())
        assert counts() == base
        apply_preset(actor, config, shot.initial_pose, shot.props)
        actor.set_pose(dict(joints={joint or "left_wrist": [20, 50, -75]}, yaw_deg=40))
        bpy.context.view_layer.update()
        assert (original != transform(actor)) == bool(joint)
        apply_preset(actor, config, shot.initial_pose)
        assert (original.translation - transform(actor).translation).length < 1e-4
        apply_preset(actor, config, props=[])
        assert counts() == base
        print("Verified", scene, flush=True)

    # Cross-scene attachments follow their own bones. The boat stays in world space.
    apply_preset(actor, config, props=["red_scarf", "red_umbrella", "paper_boat"])
    objects = {o["pb_prop"]: o for o in owner.objects if o.get("pb_prop")}
    boat = objects["paper_boat"]
    fixed = boat.matrix_world.copy()
    assert boat.parent is None
    assert objects["red_umbrella"].parent_bone == actor.joints["right_wrist"].name
    assert objects["red_scarf"].parent_bone == actor.joints["neck"].name
    apply_preset(actor, config, shot.initial_pose)
    assert boat.matrix_world == fixed
    apply_preset(actor, config, props=[])
    assert counts() == base
    apply_preset(None, config, props=["paper_boat"], owner=owner)
    assert transform(actor) == fixed
    apply_preset(None, config, props=[], owner=owner)
    assert counts() == base
    # Nonzero per-character offsets operate in bone-local metres.
    scarf = config["prop_bindings"]["red_scarf"]
    scarf.update(offset_m=[0.02, 0, 0], rotation_deg=[0, 0, 90])
    apply_preset(actor, config, props=["red_scarf"])
    neck = actor.rig.matrix_world @ actor.joints["neck"].matrix
    head = Matrix.LocRotScale(neck.translation, neck.to_quaternion(), None)
    relative = head.inverted() @ transform(actor)
    assert abs(relative.translation.x - 0.02) < 1e-5
    assert abs(relative[1][0] - 1.0) < 1e-5
    apply_preset(actor, config, props=[])
    assert counts() == base
    print("Verified cross-scene selection, actor-free anchor and bone offsets", flush=True)


if __name__ == "__main__":
    verify()
