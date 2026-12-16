"""Run in Blender with --factory-startup. No external assets or rendering."""

import os
import json
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager
from physbooth._engine.photographer_api import PhotographerAPI
from physbooth._engine.lighting_devices import enumerate_devices
from physbooth._engine.lighting_placement import resolve, PlacementBlocked


class PlacementTests(unittest.TestCase):
    def setUp(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        self.m = Manager(
            dict(
                camera_name="MainCamera",
                equipment={"settings": {}},
                seed=0,
                width=96,
                device="cpu",
                actor="mannequin",
                correction={},
            ),
            fresh=True,
        )
        self.api = PhotographerAPI(self.m)
        self.head = self.m._get_cached_joint_position("head")
        self.log = []

    def cube(self, offset, scale):
        bpy.ops.mesh.primitive_cube_add(location=self.head + Vector(offset), scale=scale)
        return bpy.context.object

    def act(self, action="set_light", **args):
        getattr(self.api, action)(**args)
        resolve(self.m, action, args, {}, self.log)
        return self.log[-1]

    def light(self, **overrides):
        return self.act(
            **dict(
                dict(device_id="key", distance=2, azimuth=0, elevation=0, size=0.6, energy=35),
                **overrides,
            )
        )

    def test_off_axis_thin_obstacle_and_roles(self):
        obj = self.cube((0.273, -1.4, 0.21), (0.012, 0.001, 0.01))
        obj["pb_physical_role"] = "nonphysical"
        self.assertEqual(self.light()["method"], "direct")
        obj.hide_render = True
        obj["pb_physical_role"] = "collision_only"
        report = self.light()
        self.assertEqual(report["method"], "radial")
        self.assertAlmostEqual(report["actual_distance_m"], 1.3589, places=4)
        self.assertEqual(report["obstacle"], obj.name)
        lamp = enumerate_devices(self.m._get_current_collection())["key"]
        self.assertEqual(lamp.data.energy, 35)
        self.assertAlmostEqual((lamp.location - self.head).length, 1.3589, places=4)

    def test_small_edge_overlap_keeps_actual_size(self):
        # A 1.2 m softbox has a .54 m proxy half-width plus .03 m clearance.
        edge = self.cube((0.585, -1.4, 0), (0.005, 0.01, 0.02))
        self.assertEqual(self.light(size=1.2)["method"], "direct")
        edge.location.x = 0.55
        self.assertEqual(self.light(size=1.2)["method"], "radial")
        lamp = enumerate_devices(self.m._get_current_collection())["key"]
        self.assertAlmostEqual(lamp.data.size, 1.2, places=5)
        self.assertEqual(lamp.data.energy, 35)

    def test_slide_around_post_and_reaim(self):
        self.cube((0, -0.7, 0), (0.02, 0.01, 0.6))
        report = self.light(size=0.12)
        self.assertEqual(report["method"], "slide")
        self.assertLessEqual(abs(report["azimuth_delta_deg"]), 15.001)
        self.assertLessEqual(abs(report["elevation_delta_deg"]), 10.001)
        self.assertAlmostEqual(report["actual_distance_m"], 2)
        lamp = enumerate_devices(self.m._get_current_collection())["key"]
        self.assertGreater(
            lamp.matrix_world.col[2].xyz.dot((lamp.location - self.head).normalized()), 0.9999
        )
        report = self.act(
            "set_reflector",
            device_id="card",
            width=0.1,
            height=0.5,
            yaw=15,
            distance=2,
            azimuth=0,
            elevation=0,
        )
        self.assertEqual(report["method"], "slide")
        panel = enumerate_devices(self.m._get_current_collection())["card"]
        self.assertAlmostEqual(
            (panel.location - self.head).angle(-panel.matrix_world.col[1].xyz), 0.2618, places=3
        )

    def test_sphere_and_thin_flag(self):
        obstacle = self.cube((0, -1.4, 0), (0.5, 0.001, 0.5))
        report = self.light(light_type="POINT", size=0.2)
        self.assertAlmostEqual(report["actual_distance_m"], 1.1889, places=4)
        report = self.act(device_id="spot", light_type="SPOT", distance=2, azimuth=0, elevation=0)
        lamp = enumerate_devices(self.m._get_current_collection())["spot"]
        self.assertAlmostEqual(
            report["actual_distance_m"],
            1.3689 - 0.9 * max(0.05, lamp.data.shadow_soft_size),
            places=4,
        )
        report = self.act(
            "set_black_flag",
            device_id="f",
            width=0.6,
            height=0.5,
            position=list(self.head + Vector((0, -2, 0))),
            rotation_euler=[0, 0, 90],
        )
        self.assertEqual(report["obstacle"], obstacle.name)
        self.assertAlmostEqual(report["actual_distance_m"], 1.0989, places=4)

    def test_inside_actor_and_short_distances(self):
        with self.assertRaises(PlacementBlocked):
            self.light(distance=0.04, size=0.01)
        self.assertEqual(self.log[-1]["method"], "blocked")

    def test_room_envelope_and_instanced_obstacle(self):
        from physbooth._engine.utils.collision_solver import _RoomBoundary

        obj = self.cube((0, 0, 0), (0.3, 0.1, 0.3))
        group = bpy.data.collections.new("stored obstacle")
        group.objects.link(obj)
        self.m.scene_manager.scene.collection.objects.unlink(obj)
        copy = bpy.data.objects.new("placed obstacle", None)
        copy.instance_type = "COLLECTION"
        copy.instance_collection = group
        copy.location.y = -1.5
        self.m.scene_manager.scene.collection.objects.link(copy)
        self.assertAlmostEqual(self.light()["actual_distance_m"], 1.3599, places=4)
        copy.hide_render = True
        obj["a3pose_room_boundary_v1"] = json.dumps(
            dict(
                room_lower=[-3, -1.2, 0],
                room_upper=[3, 4, 3],
                outer_lower=[-4, -2, -1],
                outer_upper=[4, 5, 4],
            )
        )
        self.m.camera_wrapper.room_boundaries = (_RoomBoundary.read(obj),)
        self.assertAlmostEqual(self.light()["actual_distance_m"], 1.1599, places=4)

    def test_preset_and_group(self):
        self.cube((0, 0, 1.3), (4, 4, 0.05))
        self.act("apply_lighting_preset", preset="three_point", energy=40)
        self.assertEqual(len(self.log), 3)
        self.assertTrue(any(r["placement_limited"] for r in self.log))
        self.log.clear()
        self.act("control_light_group", distance_delta=0.4)
        self.assertEqual(len(self.log), 3)
        self.assertTrue(any(r["placement_limited"] for r in self.log))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PlacementTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Lighting placement checks failed")
