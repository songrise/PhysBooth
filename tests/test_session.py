"""Opt-in test. Runs a tiny CPU session in the procedural studio."""

import os
import unittest

from physbooth import PhysBooth, SimulationError


@unittest.skipUnless(
    os.environ.get("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender"
)
class SessionTest(unittest.TestCase):
    def test_capture_and_rollback(self):
        with PhysBooth(width=160, samples=2, final_samples=3) as env:
            start = env.reset()
            self.assertEqual(env.capabilities["device"], "CPU")
            self.assertEqual(start.image.size[0], 160)
            cp = env.save_state()
            preview = env.step(
                [
                    dict(
                        action="set_pose",
                        params={"pose": {"joints": {"right_elbow": [-40, 0, 0]}}},
                    ),
                    dict(action="zoom", params={"focal_length": 55}),
                    dict(
                        action="set_light",
                        params={
                            "device_id": "key",
                            "energy": 24,
                            "distance": 2.2,
                            "azimuth": 35,
                            "elevation": 20,
                            "size": 1.3,
                        },
                    ),
                ]
            )
            self.assertEqual(preview.camera["focal_length_mm"], 55)
            self.assertEqual(len(preview.results), 3)
            with self.assertRaises(SimulationError) as error:
                env.apply(
                    [dict(action="zoom", params={"focal_length": f}) for f in (40, 900)]
                )
            self.assertTrue(error.exception.rolled_back)
            self.assertEqual(env.shoot().camera["focal_length_mm"], 55)
            env.restore_state(cp)
            self.assertEqual(
                env.observe().camera["focal_length_mm"], start.camera["focal_length_mm"]
            )
            env.release_state(cp)
            with self.assertRaises(SimulationError):
                env.restore_state(cp)
