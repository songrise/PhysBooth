"""A configured actor may still be absent from the shot."""

import os
import unittest

from physbooth import PhysBooth, SimulationError


class PlacementConfig(unittest.TestCase):
    def test_initial_placement(self):
        self.assertEqual(PhysBooth()._description()["initial_placement"], "deferred")
        env = PhysBooth.from_config({"initial_placement": "standing"})
        self.assertEqual(env._description()["initial_placement"], "standing")
        for value in ("hidden", False, None):
            with self.assertRaisesRegex(ValueError, "initial_placement"):
                PhysBooth(initial_placement=value)
        with self.assertRaisesRegex(ValueError, "requires an actor"):
            PhysBooth(actor=None, initial_placement="standing")


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class PlacementSession(unittest.TestCase):
    settings = dict(
        width=96,
        samples=1,
        preview_preset="draft",
        simulation={"noise": False, "handheld_blur": False},
    )

    def test_visibility_tools_and_restore(self):
        pose = dict(action="set_pose", params={"pose": {"target_uv": [0.5, 0.12]}})
        subject = {"orbit", "look_at_body_part", "camera_meter_human", "set_light"}
        with PhysBooth(actor=None, **self.settings) as empty:
            background = empty.reset()
            self.assertNotIn("set_pose", empty.available_actions())
        with PhysBooth(**self.settings) as env:
            first = env.reset()
            self.assertEqual(first.image.tobytes(), background.image.tobytes())
            self.assertEqual(
                first.camera["focus_distance"], background.camera["focus_distance"]
            )
            self.assertTrue(subject.isdisjoint(env.available_actions()))
            self.assertIn("set_pose", env.available_actions())
            cp = env.save_state()
            with self.assertRaises(SimulationError):
                env.camera.look_at("head", (0.5, 0.5))
            with self.assertRaises(SimulationError) as failure:
                env.apply([pose, dict(action="zoom", params=dict(focal_length=999))])
            self.assertTrue(failure.exception.rolled_back)
            self.assertTrue(subject.isdisjoint(env.available_actions()))
            self.assertEqual(first.image.tobytes(), env.observe().image.tobytes())
            placed = env.step([pose])
            self.assertTrue(subject.issubset(env.available_actions()))
            self.assertNotEqual(first.image.tobytes(), placed.image.tobytes())
            self.assertNotEqual(
                first.camera["focus_distance"], placed.camera["focus_distance"]
            )
            visible = env.save_state()
            env.restore_state(cp)
            self.assertTrue(subject.isdisjoint(env.available_actions()))
            self.assertEqual(first.image.tobytes(), env.observe().image.tobytes())
            env.restore_state(visible)
            self.assertTrue(subject.issubset(env.available_actions()))
            self.assertEqual(placed.image.tobytes(), env.observe().image.tobytes())
            env.set_task("pose_only")
            self.assertIn("set_pose", env.available_actions())

    def test_fixed_placement_and_host_setup(self):
        with PhysBooth(task="pose_only", **self.settings) as env:
            env.reset()
            self.assertNotIn("set_pose", env.available_actions())
        setup = [dict(action="set_pose", params={"pose": {"yaw_deg": 10}})]
        with PhysBooth(
            task="composition_only", initial_state=setup, **self.settings
        ) as env:
            env.reset()
            self.assertIn("look_at_body_part", env.available_actions())
            self.assertNotIn("set_pose", env.available_actions())
