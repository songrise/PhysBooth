"""Run in factory-startup Blender. No assets or renders required."""

import os
from pathlib import Path
import sys
import unittest
import tempfile

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager, load_scene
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

    def test_legacy_camera_settings_on_private_load(self):
        data = self.cam.data
        data.pop("pb_auto_focus_enabled", None)
        data["a3pose_auto_focus_enabled"] = False
        data["a3pose_camera_flash_v1"] = "old"
        data["pb_camera_flash_v1"] = "current"
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "old.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
            scene = load_scene(dict(
                scene_file=path, scene_origin=folder, scene_id="test",
                camera_name="MainCamera", equipment={"settings": {}}, seed=0, width=160,
            ))
            self.assertFalse(scene.camera.data["pb_auto_focus_enabled"])
            self.assertEqual(scene.camera.data["pb_camera_flash_v1"], "current")
            self.assertNotIn("a3pose_scene_state_collection", scene)
            self.assertIn("pb_owner", scene)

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

    def test_uv_uses_axial_distance_and_ignores_hidden_geometry(self):
        # A small off-axis patch at a known depth exercises projection, UV
        # orientation, object scale and the distinction from radial range.
        scene = bpy.context.scene
        self.cam.scale = (1.6, 0.7, 1.3)
        self.cam.data.shift_x = 0.04
        bpy.context.view_layer.update()
        world = self.cam.matrix_world.normalized()
        frame = self.cam.data.view_frame(scene=scene)
        uv = (.78, .85)
        x, y = ([v[i] for v in frame] for i in range(2))
        for z in (1.5, 0.9):
            local = Vector((min(x) + uv[0]*(max(x)-min(x)),
                            min(y) + uv[1]*(max(y)-min(y)), frame[0].z))
            bpy.ops.mesh.primitive_plane_add(size=.07, location=world @ (local * (-z/local.z)),
                                             rotation=self.cam.rotation_euler)
            bpy.context.object.hide_render = z < 1
        from physbooth._engine.camera_exposure import read_state
        before = read_state(scene)
        self.assertTrue(self.api.focus_uv(uv)["applied"])
        self.assertIsNone(self.dof.focus_object)
        self.assertAlmostEqual(self.dof.focus_distance, 1.5, places=5)
        self.assertFalse(self.cam.data["pb_auto_focus_enabled"])
        self.assertEqual(read_state(scene), before)

    def test_miss_preserves_mode_distance_and_focus_object(self):
        self.cam.data.clip_end = .5
        distance = self.dof.focus_distance
        for enabled in (True, False):
            self.api.set_auto_focus(enabled)
            self.assertEqual(self.api.focus_uv((.5, .5)),
                             {"applied": False, "reason": "target_unavailable"})
            self.assertEqual(self.cam.data["pb_auto_focus_enabled"], enabled)
            self.assertEqual(self.dof.focus_object, self.target)
            self.assertEqual(self.dof.focus_distance, distance)
        self.api.set_focus_distance(2.5)
        self.assertIsNone(self.dof.focus_object)
        self.assertAlmostEqual(self.dof.focus_distance, 2.5)

    def test_shared_near_stop(self):
        # A plane closer than the generic zoom's focus stop.
        axis = -self.cam.matrix_world.col[2].xyz.normalized()
        bpy.ops.mesh.primitive_plane_add(size=.1, location=self.cam.location + axis * .18,
                                         rotation=self.cam.rotation_euler)
        self.assertTrue(self.api.focus_uv((.5, .5))["focus_limited"])
        self.assertAlmostEqual(self.dof.focus_distance, .30)
        self.assertTrue(self.api.set_focus_distance(.05)["focus_limited"])
        self.assertAlmostEqual(self.dof.focus_distance, .30)
        self.assertIsNone(self.dof.focus_object)
        self.api.set_auto_focus(True)
        self.api._apply_auto_focus()
        self.assertGreater(self.dof.focus_distance, 1.)
        self.assertFalse(self.cam.data["pb_focus_limited"])
        head = self.manager.actor.anchors()["head"]["position"]
        self.cam.location = head - axis * .15
        bpy.context.view_layer.update()
        self.manager.camera_wrapper.sync()
        self.api._apply_auto_focus()
        self.assertTrue(self.cam.data["pb_auto_focus_enabled"])
        self.assertTrue(self.cam.data["pb_focus_limited"])
        self.assertAlmostEqual(self.dof.focus_distance, .30)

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
