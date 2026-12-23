"""Run with Blender --factory-startup. No capture or external assets."""

import os
from pathlib import Path
import sys
import unittest

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager
from physbooth._engine.mesh_sweep import _triangles
from physbooth._engine.scene_geometry import SceneGeometry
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

    def cache_scene(self):
        self.geo = SceneGeometry(self.scene, self.geo.owner, [], cache=True)
        self.camera.collision_geometry = self.geo

    def test_index_follows_instances_rules_and_mesh_edits(self):
        self.cache_scene()
        copy = self.instance(1)
        first = self.placements()
        self.assertEqual(len(first), 1)
        a = _CollisionDetector(first)
        b = _CollisionDetector(self.placements())
        self.assertIs(next(iter(a.bvh_trees.values()))[0], next(iter(b.bvh_trees.values()))[0])
        self.assertAlmostEqual(self.travel(), 0.7, places=5)
        copy.location.x += 1
        self.assertAlmostEqual(self.travel(), 1.7, places=5)
        for v in self.cube.data.vertices:
            v.co.x *= 2
        self.cube.data.update()
        self.assertAlmostEqual(self.travel(), 1.5, places=5)
        copy.hide_render = True
        self.assertFalse(self.placements())
        copy.hide_render = False
        self.assertEqual(len(self.placements()), 1)
        self.geo.rules.append(dict(exclude_pattern=copy.name))
        self.assertFalse(self.placements())
        self.geo.rules.clear()
        self.assertEqual(len(self.placements()), 1)
        bpy.data.objects.remove(copy, do_unlink=True)
        self.assertFalse(self.placements())

    def test_owned_mesh_moves_without_stale_contacts(self):
        self.cache_scene()
        self.geo.owner.objects.link(self.cube)
        self.cube.location = self.start + Vector((1, 0, 0))
        self.assertFalse(self.placements())
        self.assertAlmostEqual(self.travel(), 0.7, places=5)
        self.cube.location.x += 1
        self.assertAlmostEqual(self.travel(), 1.7, places=5)
        self.cube.hide_render = True
        self.assertAlmostEqual(self.travel(), 3, places=5)

    def test_cached_blocks_preserve_faces_and_support(self):
        self.cache_scene()
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=110, y_subdivisions=110, size=8)
        grid = bpy.context.object
        grid.rotation_euler.y = 0.17
        grid.scale = (-1.1, 0.7, 1.3)
        grid.location = self.start + Vector((0, 0, -0.5))
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        floor = next(p for p in self.geo.lighting_obstacles(graph, None) if p.source == grid)
        mesh = grid.evaluated_get(graph).data
        for point in (grid.location, grid.location + Vector((0.3, 0.7, 0)), self.top):
            lo, hi = np.asarray(point) - .15, np.asarray(point) + .15
            expected = list(_triangles(mesh, floor.matrix_world, lo, hi))
            actual = list(floor.triangles(graph, lo, hi))
            self.assertEqual(len(expected), len(actual))
            for x, y in zip(actual, expected):
                np.testing.assert_array_equal(x, y)
        self.assertEqual(len(floor.cache.blocks.entries), 1)
        self.assertIn(grid, [p.source for p in self.geo.support_surfaces(graph, None)])
        old = self.geo.index
        self.scene.frame_set(self.scene.frame_current + 1)
        self.placements()
        self.assertIsNot(old, self.geo.index)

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

        # A new asset declaration must take precedence over the old marker.
        self.cube["pb_physical_role"] = "solid"
        self.assertEqual(len(self.placements()), 1)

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
