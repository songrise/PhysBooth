"""Run with factory-startup Blender and PHYSBOOTH_SMPLX_DATA. No rendering."""

import math
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth import SMPLXPose
from physbooth._engine import studio
from physbooth._engine.actor import Actor
from physbooth._engine.realization import _pelvis, _seat_offset
from physbooth._engine.utils.collision_solver import (
    CollisionInfo, CollisionSolver, _filter_nearby_collisions,
)


def cube(position, scale):
    bpy.ops.mesh.primitive_cube_add(location=position, scale=scale)
    bpy.context.view_layer.update()
    return bpy.context.object


class FootSupportTests(unittest.TestCase):
    def setUp(self):
        scene = studio.build()
        scene["pb_studio"] = True
        self.floor = scene.objects["Floor"]
        owner = bpy.data.collections.new("Actor")
        scene.collection.children.link(owner)
        config = dict(
            actor="smplx",
            correction=dict(anatomical=True, collision=True, contact=True),
        )
        self.actor = Actor(owner, config, fresh=True)
        self.rig = self.actor.rig
        self.solver = CollisionSolver(self.rig)

    def stage(self, uv=None, **kwargs):
        payload = dict(smplx=SMPLXPose(**kwargs).to_dict())
        if uv is not None:
            payload["target_uv"] = uv
        self.actor.set_pose(payload)

    def soles(self):
        # Independent check of both sides for the uncrossed poses in this fixture.
        center = _pelvis(self.rig).x
        mesh = next(o for o in self.rig.children if o.type == "MESH")
        obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        world = obj.matrix_world
        low = [math.inf, math.inf]
        for vertex in obj.data.vertices:
            p = world @ vertex.co
            i = int(p.x < center)
            low[i] = min(low[i], p.z)
        return low

    def test_standing(self):
        for uv in ([0.5, 0.08], [0.68, 0.035], [0.285, 0.065]):
            with self.subTest(uv=uv):
                self.stage(uv)
                for height in self.soles():
                    self.assertAlmostEqual(height, 0, delta=1e-5)
                for side in ("left", "right"):
                    self.assertLess(self.rig.pose.bones[side + "_knee"].rotation_quaternion.angle, 1e-5)
        cube((0, 0, 0.1), (0.8, 0.8, 0.1))
        self.stage(translation=(0, 0, 1.1), betas=(0.8,) + (0,) * 9)
        for height in self.soles():
            self.assertAlmostEqual(height, 0.2, delta=1e-3)

    def test_single_support(self):
        for index, leg in enumerate(("left_leg", "right_leg")):
            body = [(0, 0, 0)] * 21
            body[3 + index] = (0.66, 0, 0)
            self.stage(body_pose=body)
            results = self.solver.resolve([self.floor])
            self.assertIsNone(results[leg].support_preserved)
            self.assertTrue(results[("right_leg", "left_leg")[index]].support_preserved)
            self.assertGreater(self.soles()[index], 0.01)
            self.assertAlmostEqual(self.soles()[1 - index], 0, delta=1e-3)

    def test_seat(self):
        cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        body = [(0, 0, 0)] * 21
        body[0] = body[1] = (-math.pi / 2, 0, 0)
        body[3] = body[4] = (math.pi / 2, 0, 0)
        self.stage(translation=(0, 0, 0.54), body_pose=body)
        self.assertAlmostEqual(_pelvis(self.rig).z - _seat_offset(self.rig), 0.42, delta=1e-3)

    def test_obstacle(self):
        self.stage([0.5, 0.08])
        toe = self.rig.matrix_world @ self.rig.pose.bones["left_foot"].head
        box = cube(toe + Vector((0, -0.04, 0.04)), (0.02, 0.015, 0.034))
        meshes = [self.floor, box]
        before = self.solver.detect(meshes)["left_leg"]
        self.assertTrue(any(c.is_inside and c.mesh_object == box for c in before))
        result = self.solver.resolve(meshes)["left_leg"]
        self.assertTrue(result.support_preserved and result.resolved)
        self.assertFalse(any(c.is_inside for c in self.solver.detect(meshes)["left_leg"]))
        for height in self.soles():
            self.assertAlmostEqual(height, 0, delta=1e-3)

    def test_support_conflict(self):
        self.stage([0.5, 0.08])
        toe = self.rig.matrix_world @ self.rig.pose.bones["left_foot"].head
        box = cube(toe + Vector((0, -0.04, 0.04)), (0.02, 0.015, 0.034))
        # No ankle adjustment is permitted in this trial.
        cfg = self.solver._limb_configs["left_leg"]
        cfg.phase3_min_angle = cfg.phase3_max_angle = 0
        result = self.solver.resolve([self.floor, box])["left_leg"]
        self.assertTrue(result.support_rollback and result.support_preserved)
        self.assertFalse(result.resolved)
        self.assertGreater(result.end_bone_penetration_after, 0)
        self.assertAlmostEqual(self.soles()[0], 0, delta=1e-5)

    def test_hard_floor_and_hand_contacts(self):
        self.stage()
        wrist = self.rig.matrix_world @ self.rig.pose.bones["left_wrist"].head
        box = cube(wrist, (0.035,) * 3)
        self.assertTrue(any(c.is_inside for c in self.solver.detect([box])["left_arm"]))
        result = self.solver.resolve([self.floor, box])
        self.assertGreater(result["left_arm"].total_rotation_applied, 0)
        self.assertIsNone(result["left_arm"].support_preserved)
        self.actor.mount.location.z -= 0.035
        bpy.context.view_layer.update()
        self.assertTrue(any(c.is_inside for c in self.solver.detect([self.floor])["left_leg"]))
        result = self.solver.resolve([self.floor])["left_leg"]
        self.assertIsNone(result.support_preserved)
        self.assertGreater(result.total_rotation_applied, 0)

    def test_dedup(self):
        def hit(x, hard=False):
            return CollisionInfo(Vector((x, 0, 0)), Vector((0, 0, 1)), 0.01,
                                 "left_foot", self.floor, hard)
        for offset in (-2e-6, 0, 2e-6):
            hits = [hit(0), hit(0.04 + offset), hit(0, True)]
            kept = _filter_nearby_collisions(hits, 0.04)
            self.assertEqual(len(kept), 2)
            self.assertTrue(kept[0].is_inside)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(FootSupportTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Foot support checks failed")
