"""Default placement contract. Run with Blender --factory-startup."""

import os
import json
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager
from physbooth._engine.actor import _allowed
from physbooth._engine.utils.collision_solver import _CollisionDetector, _is_point_inside_mesh


class DefaultSupportTests(unittest.TestCase):
    def test_hidden_room_and_water(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        manager = Manager(dict(
            camera_name="MainCamera", equipment={"settings": {}}, seed=0,
            width=160, device="cpu", actor="mannequin", correction={},
            collision_rules=[{"exclude_pattern": "Water", "blocks_support": True}],
        ), fresh=True)
        actor = manager.actor
        bpy.ops.mesh.primitive_cube_add()
        room = bpy.context.object
        room.hide_render = True
        room["a3pose_collision_only"] = True
        room["a3pose_room_boundary_v1"] = json.dumps(dict(
            room_lower=[-2, -2, 0], room_upper=[2, 2, 3],
            outer_lower=[-20] * 3, outer_upper=[20] * 3,
        ))
        self.assertFalse(_allowed(room, actor.rules))
        self.assertIn(room, actor.collision_meshes())
        detector = _CollisionDetector([room])
        for location in ((0, 0, 1), (2, 0, 1), (0, 0, 0), (21, 0, 1)):
            self.assertFalse(_is_point_inside_mesh(Vector(location), detector)[0])
        for location in ((2.1, 0, 1), (-3, -3, 1), (0, 0, -0.1), (0, 0, 4)):
            self.assertTrue(_is_point_inside_mesh(Vector(location), detector)[0])
        bpy.ops.mesh.primitive_plane_add(size=1, location=(1.6, 0, .1))
        bpy.context.object.name = "Water"
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(ValueError, "upward support"):
            actor._upward_hit(Vector((1.6, 0, 1.9)), Vector((0, 0, -1)))

    def test_camera_mark_and_explicit_placement(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        manager = Manager(dict(
            camera_name="MainCamera", equipment={"settings": {}}, seed=0,
            width=160, device="cpu", actor="mannequin", correction={},
        ), fresh=True)
        scene = bpy.context.scene
        del scene["pb_studio"]
        actor = manager.actor
        scene.camera["pb_default_support_xyz"] = [0.7, 0.0, 0.02]
        actor.place_default()
        self.assertAlmostEqual(actor.mount.location.x, 0.7)
        self.assertAlmostEqual(actor.mount["support_z"], 0.0, places=5)
        actor.set_pose({"target_uv": [0.5, 0.06]})
        self.assertAlmostEqual(actor.mount.location.x, 0, places=5)

        # New furniture must not silently become the floor.
        bpy.ops.mesh.primitive_cube_add(location=(0.7, 0.0, 0.4), scale=(0.3, 0.3, 0.4))
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(ValueError, "Default support"):
            actor.place_default()
        self.assertAlmostEqual(actor.mount.location.x, 0, places=5)
        del scene.camera["pb_default_support_xyz"]
        actor.place_default()
        self.assertAlmostEqual(actor.mount["support_z"], 0, places=5)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DefaultSupportTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Default support checks failed")
