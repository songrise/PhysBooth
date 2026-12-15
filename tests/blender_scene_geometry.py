"""Run with Blender --factory-startup. No capture or external assets."""

import os
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager
from physbooth._engine.utils.collision_solver import _CollisionDetector, _is_point_inside_mesh


class GeometryTests(unittest.TestCase):
    def setUp(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        self.manager = Manager(dict(
            camera_name="MainCamera", equipment={"settings": {}}, seed=0,
            width=96, device="cpu", actor=None, correction={},
        ), fresh=True)
        self.scene = bpy.context.scene
        self.geo = self.manager.geometry
        self.camera = self.manager.camera_wrapper
        self.start = self.camera.location
        self.top = self.start + Vector((1, 0, 1))
        bpy.ops.mesh.primitive_cube_add(size=0.4)
        self.cube = bpy.context.object
        self.group = bpy.data.collections.new("Group")
        self.group.objects.link(self.cube)
        self.scene.collection.objects.unlink(self.cube)

    def instance(self, distance):
        copy = bpy.data.objects.new("Copy", None)
        copy.instance_type = "COLLECTION"
        copy.instance_collection = self.group
        self.scene.collection.objects.link(copy)
        copy.location = self.start + Vector((distance, 0, 0))
        bpy.context.view_layer.update()
        return copy

    def placements(self):
        bpy.context.view_layer.update()
        return [p for p in self.geo.obstacles(None) if p.source == self.cube]

    def support_z(self):
        hit = self.geo.support_hit(self.top, Vector((0, 0, -1)))
        return hit[1].z if hit else None

    def travel(self):
        self.camera.location = self.start
        self.camera.truck(3, physical=True)
        return self.camera.last_movement["actual_distance_m"]

    def test_transformed_instances_share_tree(self):
        first = self.instance(1)
        second = self.instance(2)
        second.rotation_euler.z = 0.65
        second.scale = (0.5, 1.4, 1)
        copies = self.placements()
        self.assertEqual(len(copies), 2)
        detector = _CollisionDetector(copies)
        self.assertEqual(len(detector.bvh_trees), 2)
        self.assertEqual(len({id(entry[0]) for entry in detector.bvh_trees.values()}), 1)
        for obj in (first, second):
            self.assertTrue(_is_point_inside_mesh(obj.location, detector)[0])
        self.assertFalse(_is_point_inside_mesh(self.start, detector)[0])
        self.assertAlmostEqual(self.support_z(), 1.5, places=5)
        self.assertAlmostEqual(self.travel(), 0.7, places=5)
        first.hide_render = True
        self.assertEqual(len(self.placements()), 1)
        self.assertAlmostEqual(self.support_z(), 0, places=5)
        # The rotated second face redirects part of the motion sideways.
        self.assertLess(self.travel(), 3)
        self.assertGreater(abs(self.camera.location.y - self.start.y), 0.1)
        self.geo.rules = [dict(exclude_pattern=second.name)]
        self.assertFalse(self.placements())
        self.assertAlmostEqual(self.travel(), 3, places=5)
        self.geo.rules = []
        self.cube["a3pose_physical_role"] = "nonphysical"
        self.assertFalse(self.placements())
        self.assertAlmostEqual(self.travel(), 3, places=5)

    def test_collection_paths_and_roles(self):
        hidden = bpy.data.collections.new("Hidden parent")
        self.scene.collection.children.link(hidden)
        hidden.children.link(self.group)
        hidden.hide_render = True
        self.cube.location = self.start + Vector((1, 0, 0))
        self.assertFalse(self.placements())
        self.assertAlmostEqual(self.support_z(), 0, places=5)
        self.assertAlmostEqual(self.travel(), 3, places=5)
        self.scene.collection.objects.link(self.cube)
        self.assertEqual(len(self.placements()), 1)
        self.assertAlmostEqual(self.travel(), 0.7, places=5)
        self.cube["pb_physical_role"] = "nonphysical"
        self.assertFalse(self.placements())
        self.assertAlmostEqual(self.support_z(), 0, places=5)
        self.assertAlmostEqual(self.travel(), 3, places=5)
        self.geo.rules = [dict(pattern=self.cube.name, role="solid")]
        self.assertEqual(len(self.placements()), 1)
        self.geo.rules = []
        self.cube["pb_physical_role"] = "collision_only"
        self.cube.hide_render = True
        self.assertEqual(len(self.placements()), 1)
        self.assertAlmostEqual(self.support_z(), 0, places=5)
        self.assertAlmostEqual(self.travel(), 0.7, places=5)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GeometryTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Scene geometry checks failed")
