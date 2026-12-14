"""Default placement contract. Run with Blender --factory-startup."""

import os
from pathlib import Path
import sys
import unittest

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager


class DefaultSupportTests(unittest.TestCase):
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
