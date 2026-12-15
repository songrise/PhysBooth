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
from physbooth._engine.realization import _pelvis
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
        # Measure the actual skin independently of the seat solver.
        pelvis = _pelvis(self.rig)
        mesh = next(o for o in self.rig.children if o.type == "MESH")
        obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        points = (obj.matrix_world @ v.co for v in obj.data.vertices)
        lowest = min(p.z for p in points if (p - pelvis).xy.length < 0.14
                     and pelvis.z - 0.25 < p.z < pelvis.z)
        self.assertAlmostEqual(lowest, 0.42, delta=1e-3)

    def sit(self, height=0.42, *, support="auto", shape=0, cross=False, side=False, xy=(0, 0)):
        body = [(0, 0, 0)] * 21
        body[0] = body[1] = (-math.pi / 2, 0, 0)
        body[3] = body[4] = (math.pi / 2, 0, 0)
        if cross:
            body[0] = (-1.98, 0, -0.56)
        if side:
            body[0] = (-2.35, 0, 0)
        pose = SMPLXPose(
            translation=(*xy, height + 0.12), body_pose=body, betas=(shape,) + (0,) * 9
        )
        return self.actor.set_pose(dict(smplx=pose.to_dict(), support=support))[
            "contact"
        ]

    def test_instanced_seat(self):
        seat = cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        group = bpy.data.collections.new("Bench")
        group.objects.link(seat)
        self.actor.scene.collection.objects.unlink(seat)
        copy = bpy.data.objects.new("Nearby bench", None)
        copy.instance_type = "COLLECTION"
        copy.instance_collection = group
        copy.location.x = 0.8
        self.actor.scene.collection.objects.link(copy)
        bpy.context.view_layer.update()
        info = self.sit(xy=(0.8, 0), support="seated")
        self.assertLessEqual(abs(info["seat_gap_mm"]), 2)
        seat["pb_physical_role"] = "nonphysical"
        info = self.sit(xy=(0.8, 0), support="seated")
        self.assertEqual(info["status"], "support_not_found")

    def test_bench_ik_and_repeated_pose(self):
        cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        info = self.sit()
        self.assertEqual(info["mode"], "seated")
        self.assertLessEqual(abs(info["seat_gap_mm"]), 2)
        for side, height in zip(("left", "right"), self.soles()):
            foot = info["feet"][side]
            self.assertTrue(foot["ik_applied"], foot)
            self.assertGreater(foot["gap_before_mm"], 5)
            self.assertLess(abs(height), 0.002)
            for joint, limit in zip(("hip", "knee", "ankle"), (5, 10, 12)):
                self.assertLessEqual(foot["delta_deg"][joint], limit)
        before = _pelvis(self.rig)
        again = self.sit(support="seated")
        self.assertEqual(again["feet"], info["feet"])
        self.assertLess((_pelvis(self.rig) - before).length, 1e-5)
        for beta in (-1.2, 1.2):
            self.assertLessEqual(abs(self.sit(shape=beta)["seat_gap_mm"]), 2)
        self.assertEqual(self.sit(side=True)["mode"], "seated")

    def test_tall_stool_and_footrest(self):
        cube((0, 0.1, 0.375), (0.48, 0.27, 0.375))
        info = self.sit(0.75)
        self.assertTrue(
            all(f["reason"] == "outside_5cm" for f in info["feet"].values())
        )
        self.assertGreater(min(self.soles()), 0.30)
        cube((0, -0.46, 0.30), (0.25, 0.18, 0.03))
        info = self.sit(0.75)
        self.assertTrue(all(f["ik_applied"] for f in info["feet"].values()))
        for height in self.soles():
            self.assertAlmostEqual(height, 0.33, delta=0.002)

    def test_crossed_and_edge(self):
        seat = cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        info = self.sit(cross=True)
        self.assertTrue(all(not f["ik_applied"] for f in info["feet"].values()))
        self.assertEqual(info["feet"]["right"]["reason"], "crossed")
        seat.location.y = 0.285
        info = self.sit()
        self.assertEqual(info["mode"], "seated")
        self.assertGreaterEqual(info["samples"], 16)
        self.assertGreater(info["seat_translation_mm"][1], 0)
        self.assertLessEqual(abs(info["seat_gap_mm"]), 2)

    def test_local_seat_recovery(self):
        cube((0, 0.015, 0.39), (0.18, 0.18, 0.03))
        cube((0, 0.19, 0.66), (0.18, 0.025, 0.24))
        for x, y, z in ((0, 0, 0.2), (0, 0, -0.15), (-0.2, 0, 0),
                        (0, 0.15, 0), (0.12, -0.15, 0.16)):
            with self.subTest(x=x, y=y, z=z):
                info = self.sit(0.492 + z, xy=(x, y))
                self.assertEqual(info["mode"], "seated")
                self.assertLess(abs(info["seat_gap_mm"]), 2)
                dx, dy, dz = info["seat_translation_mm"]
                self.assertLessEqual(math.hypot(dx, dy), 200)
                self.assertAlmostEqual(dz, -1000 * z, delta=2)
                self.assertGreaterEqual(info["samples"], 16)
                for side in ("left", "right"):
                    self.assertGreaterEqual(info["coverage"][side], 6)
                pelvis = _pelvis(self.rig)
                self.assertAlmostEqual(pelvis.x, x + dx / 1000, delta=1e-4)
                self.assertAlmostEqual(pelvis.y, y + dy / 1000, delta=1e-4)
                self.assertLessEqual(pelvis.y, 0.01)
                if x == y == 0:
                    self.assertEqual((dx, dy), (0, 0))

    def test_upholstery_over_frame(self):
        cube((0, 0.015, 0.35), (0.18, 0.18, 0.03))
        pad = cube((0, 0.015, 0.40), (0.18, 0.18, 0.02))
        # The input sits directly on the buried frame.
        info = self.sit(0.452, support="seated")
        self.assertAlmostEqual(info["seat_translation_mm"][2], 40, delta=2)
        self.assertAlmostEqual(self.actor.mount["support_z"], 0.42, delta=0.001)
        self.assertAlmostEqual(pad.location.z, 0.40, delta=1e-5)

    def test_seat_search_limits(self):
        cube((0, 0.015, 0.39), (0.18, 0.18, 0.03))
        for x, z, mode in ((0.39, 0, "seated"), (0, 0.33, "seated"), (0, 0.33, "auto")):
            info = self.sit(0.492 + z, xy=(x, 0), support=mode)
            self.assertEqual(info["status"], "support_not_found")
            self.assertLess((_pelvis(self.rig) - Vector((x, 0, 0.612 + z))).length, 1e-5)

    def test_no_seat_and_contact_disabled(self):
        for support, status in (("seated", "support_not_found"), ("none", "disabled")):
            self.assertEqual(self.sit(support=support)["status"], status)
            self.assertAlmostEqual(_pelvis(self.rig).z, 0.54, delta=1e-5)
        self.assertEqual(self.sit()["mode"], "standing")
        self.assertAlmostEqual(min(self.soles()), 0, delta=0.001)
        cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        self.actor.correction["contact"] = False
        self.assertEqual(self.sit(support="seated")["status"], "disabled")
        self.assertAlmostEqual(_pelvis(self.rig).z, 0.54, delta=1e-5)

    def test_low_seat_and_clutter(self):
        cube((0, 0.1, 0.19), (0.48, 0.27, 0.19))
        # Nearby tabletop should not lift the pelvis or become a floor.
        cube((0, -0.68, 0.62), (0.55, 0.20, 0.03))
        info = self.sit(0.38)
        self.assertLess(abs(info["seat_gap_mm"]), 2)
        self.assertLess(info["feet"]["left"]["gap_before_mm"], -5)
        self.assertLess(abs(self.soles()[0]), 0.002)
        self.assertEqual(info["feet"]["right"]["reason"], "angle_limit")
        self.assertFalse(info["feet"]["right"]["ik_applied"])

    def test_contact_boundaries_and_squat(self):
        from physbooth._engine.support_contact import _leg, _solve, _within_reach

        for sign in (-1, 1):
            for mm in (49, 50, 51):
                self.assertEqual(_within_reach(sign * mm / 1000), mm <= 50)
        self.assertFalse(_solve(self.rig, _leg(self.rig, "left"), -2))
        body = [(0, 0, 0)] * 21
        body[0] = body[1] = (-1.75, 0, 0)
        body[3] = body[4] = (2.47, 0, 0)
        pose = SMPLXPose(body_pose=body, translation=(0, 0, 0.34))
        info = self.actor.set_pose(dict(smplx=pose.to_dict()))["contact"]
        self.assertEqual(info["mode"], "standing")
        self.assertAlmostEqual(min(self.soles()), 0, delta=0.001)

    def test_explicit_uv_and_excluded_seat(self):
        from bpy_extras.object_utils import world_to_camera_view

        seat = cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        scene = self.actor.scene
        uv = world_to_camera_view(scene, scene.camera, Vector((0.08, 0.01, 0.42)))
        pose = SMPLXPose(translation=(0, 0, 0.54))
        result = self.actor.set_pose(
            dict(smplx=pose.to_dict(), support="none", target_uv=[uv.x, uv.y])
        )
        self.assertEqual(result["contact"]["status"], "disabled")
        self.assertLess((_pelvis(self.rig) - Vector((0.08, 0.01, 0.54))).length, 1e-4)
        self.actor.geometry.rules = [dict(exclude_pattern=seat.name)]
        info = self.sit(support="seated")
        self.assertEqual(info["status"], "support_not_found")
        self.assertAlmostEqual(_pelvis(self.rig).z, 0.54, delta=1e-5)

    def test_unsafe_leg_candidate_rolls_back_locally(self):
        from physbooth._engine.support_contact import place, _snapshot, _leg

        cube((0, 0.1, 0.21), (0.48, 0.27, 0.21))
        self.actor.correction["collision"] = False
        self.sit(support="none")
        info, fitting = place(self.actor, self.rig, _pelvis(self.rig), None, "seated")
        bones = _leg(self.rig, "left")
        initial = _snapshot(bones)
        # Inject a newly detected shin intersection after the first candidate.
        checks = iter([{}, {"obstacle": 0.01}, {}, {}])
        fitting.fit(lambda side: next(checks))
        self.assertEqual(info["feet"]["left"]["reason"], "obstacle")
        self.assertTrue(info["feet"]["right"]["ik_applied"])
        for q, bone in zip(initial, bones):
            self.assertAlmostEqual(
                q.rotation_difference(bone.rotation_quaternion).angle, 0, delta=1e-4
            )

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
