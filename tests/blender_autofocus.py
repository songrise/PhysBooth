"""Run in factory-startup Blender. No assets or renders required."""

import os
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager
from physbooth._engine.photographer_api import PhotographerAPI


class AutofocusTests(unittest.TestCase):
    def setUp(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        config = dict(
            camera_name="MainCamera", equipment={"settings": {}}, seed=0,
            width=160, device="cpu", actor="mannequin", correction={},
        )
        self.manager = Manager(config, fresh=True)
        self.api = PhotographerAPI(self.manager)
        self.cam = bpy.context.scene.camera
        self.dof = self.cam.data.dof
        self.target = bpy.context.scene.objects["Slate"]
        self.dof.focus_object = self.target
        bpy.context.view_layer.update()

    def test_subject_acquisition_and_manual_lock(self):
        head = self.manager.actor.anchors()["head"]["position"]
        axis = self.cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
        depth = (head - self.cam.location).dot(axis)
        self.api._apply_auto_focus()
        self.assertIsNone(self.dof.focus_object)
        self.assertAlmostEqual(self.dof.focus_distance, depth, places=5)
        self.api.set_auto_focus(False)
        self.manager.actor.mount.location += axis * 0.75
        bpy.context.view_layer.update()
        self.api._apply_auto_focus()
        self.assertAlmostEqual(self.dof.focus_distance, depth, places=5)
        self.api.set_auto_focus(True)
        self.api._apply_auto_focus()
        self.assertAlmostEqual(self.dof.focus_distance, depth + 0.75, places=5)

    def test_scaled_camera_uses_axial_world_distance(self):
        self.manager.actor.mount.location.x += 0.6
        for scale in ((0.75,) * 3, (1.2,) * 3, (1, 2, 1.365)):
            with self.subTest(scale=scale):
                self.cam.scale = scale
                bpy.context.view_layer.update()
                self.api._apply_auto_focus()
                head = self.manager.actor.anchors()["head"]["position"]
                axis = self.cam.rotation_euler.to_matrix() @ Vector((0, 0, -1))
                depth = (head - self.cam.location).dot(axis)
                self.assertAlmostEqual(self.dof.focus_distance, depth, places=5)

    def test_keep_authored_focus_until_acquisition(self):
        self.api.set_auto_focus(False)
        self.api._apply_auto_focus()
        self.assertEqual(self.dof.focus_object, self.target)
        self.api.set_auto_focus(True)
        self.dof.use_dof = False
        self.api._apply_auto_focus()
        self.assertEqual(self.dof.focus_object, self.target)
        self.dof.use_dof = True
        self.manager.actor.mount.location.y = -10
        bpy.context.view_layer.update()
        self.api._apply_auto_focus()
        self.assertEqual(self.dof.focus_object, self.target)
        self.manager.actor = None
        self.api._apply_auto_focus()
        self.assertEqual(self.dof.focus_object, self.target)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AutofocusTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Autofocus checks failed")
