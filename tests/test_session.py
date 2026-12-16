"""Opt-in test. Runs a tiny CPU session in the procedural studio."""

import os
import threading
import unittest
from pathlib import Path

from physbooth import Equipment, PhysBooth, Profiler, SimulationError


class SessionConfigTest(unittest.TestCase):
    def test_timeout_before_startup(self):
        for value in (None, 0.1, 1, 300):
            with self.subTest(timeout=value):
                PhysBooth(timeout=value)
        for value in (
            True, False, "5", [], 0, -1, float("inf"), float("nan"),
            threading.TIMEOUT_MAX + 1, 10**500,
        ):
            with self.subTest(timeout=value), self.assertRaisesRegex(ValueError, "timeout"):
                PhysBooth(timeout=value)


@unittest.skipUnless(
    os.environ.get("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender"
)
class SessionTest(unittest.TestCase):
    def test_worker_exit_and_reset(self):
        with PhysBooth(width=96, samples=1, preview_preset="draft") as env:
            env.reset()
            folder = Path(env._temp.name)
            worker = env._process
            worker.terminate()
            worker.wait(timeout=10)
            with self.assertRaises(SimulationError) as lost:
                env.observe()
            self.assertEqual(lost.exception.code, "SESSION_LOST")
            self.assertFalse(lost.exception.rolled_back)
            self.assertFalse(folder.exists())
            with self.assertRaises(SimulationError) as closed:
                env.observe()
            self.assertEqual(closed.exception.code, "SESSION_CLOSED")
            self.assertEqual(env.reset().image.width, 96)

    def test_settings_undo_and_preflight(self):
        kit = Equipment(lens="standard_24_70_f28", filters="all", flash=True)
        with PhysBooth(width=96, samples=1, equipment=kit) as env:
            profile = env.attach(Profiler())
            before = env.reset()
            usage = env.usage
            actions = [
                dict(action="set_camera_mode", params=dict(mode="M")),
                dict(action="set_iso", params=dict(iso=400)),
                dict(action="set_shutter_speed", params=dict(speed="1/15")),
                dict(action="set_aperture", params=dict(f_stop=4)),
                dict(action="set_ae_lock", params=dict(locked=True)),
                dict(action="set_white_balance", params=dict(kelvin=3200)),
                dict(action="set_nd_filter", params=dict(stops=2)),
                dict(action="set_diffusion_filter", params=dict(kind="black_mist", strength="1/4")),
                dict(action="set_camera_flash", params=dict(enabled=True)),
                dict(action="set_exposure_motion", params=dict(enabled=True, roll_delta_deg=2)),
                dict(action="set_camera_mode", params=dict(mode="A")),
                dict(action="set_shutter_speed", params=dict(speed="1/15")),
            ]
            with self.assertRaises(SimulationError) as failure:
                env.apply(actions)
            self.assertEqual(failure.exception.code, "EXPOSURE_MODE_CONFLICT")
            self.assertEqual(failure.exception.action_index, len(actions) - 1)
            self.assertTrue(failure.exception.rolled_back)
            with self.assertRaises(SimulationError) as early:
                env.camera.zoom(200)
            self.assertEqual(early.exception.code, "OUT_OF_RANGE")
            self.assertEqual(early.exception.action_index, 0)
            self.assertTrue(early.exception.rolled_back)
            self.assertEqual(usage, env.usage)
            counts = profile.summary["calls"]
            self.assertEqual(counts["state.camera_restore"], 1)
            self.assertNotIn("state.save", counts)
            self.assertNotIn("state.load", counts)
            self.assertFalse((Path(env._temp.name) / "rollback.blend").exists())
            after = env.observe()
            self.assertEqual(before.camera, after.camera)
            self.assertEqual(before.image.tobytes(), after.image.tobytes())

    def test_capture_and_rollback(self):
        with PhysBooth(width=160, samples=2, final_samples=3) as env:
            start = env.reset()
            self.assertEqual(env.capabilities["device"], "CPU")
            self.assertEqual(start.image.size[0], 160)
            cp = env.save_state()
            initial = env.usage
            for method in (env.restore_state, env.release_state):
                for handle in ([], {}, None, True, 1, "", "bad", "g" * 32, cp + " "):
                    with self.subTest(method=method.__name__, handle=handle):
                        with self.assertRaisesRegex(ValueError, "checkpoint handle"):
                            method(handle)
            self.assertEqual(env.usage, initial)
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
            with self.assertRaises(SimulationError) as expired:
                env.restore_state(cp)
            self.assertEqual(expired.exception.code, "CHECKPOINT_EXPIRED")
