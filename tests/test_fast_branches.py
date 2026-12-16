"""Opt-in, small Blender studio checks for camera transactions and branching."""

import os
from pathlib import Path
import tempfile
import unittest

from physbooth import PhysBooth, Profiler, Recorder, SimulationError, replay


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class FastBranchTests(unittest.TestCase):
    def test_composition_failure_and_shared_snapshot(self):
        with PhysBooth(width=96, samples=1, initial_placement="standing", equipment="portrait") as env:
            profile = env.attach(Profiler())
            env.reset()
            env.camera.meter_spot((.5, .45))
            initial = env.observe()
            first = env.save_state()
            folder = Path(env._temp.name)
            usage = env.usage
            with self.assertRaises(SimulationError) as failure:
                env.step([
                    dict(action="pan", params=dict(direction="right", degree=7)),
                    dict(action="set_focus_distance", params=dict(distance_m=1.3)),
                    dict(action="zoom", params=dict(focal_length=40)),
                    dict(action="zoom", params=dict(focal_length=150)),
                ])
            self.assertTrue(failure.exception.rolled_back)
            self.assertEqual(failure.exception.action_index, 3)
            self.assertEqual(usage, env.usage)
            self.assertEqual(initial.camera, env.observe().camera)
            later = env.step([
                dict(action="zoom", params=dict(focal_length=40)),
                dict(action="set_focus_distance", params=dict(distance_m=1.5)),
            ])
            second = env.save_state()
            self.assertFalse((folder / "rollback.blend").exists())
            env.restore_state(first)
            restored = env.observe()
            self.assertEqual(initial.camera, restored.camera)
            self.assertEqual(initial.image.tobytes(), restored.image.tobytes())
            env.release_state(first)
            env.restore_state(second)
            self.assertEqual(later.camera, env.observe().camera)
            self.assertEqual(profile.summary["calls"]["state.save"], 1)
            self.assertNotIn("state.load", profile.summary["calls"])
            self.assertEqual(profile.summary["calls"]["checkpoint.restore_memory"], 2)
            env.release_state(second)
            self.assertFalse((folder / (first + ".blend")).exists())

    def test_cold_and_warm_branches(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with PhysBooth(width=96, samples=1, initial_placement="standing") as env:
                profile = env.attach(Profiler())
                env.attach(Recorder(root / "rec"))
                env.reset()
                env.camera.set_flash(enabled=True, ttl_enabled=True)
                env.observe()
                plain = env.save_state()
                env.camera.zoom(42)
                env.camera.set_iso(400)
                second = env.save_state()
                env.release_state(plain)
                env.lighting.set_light("key", distance=1.6, azimuth=40, elevation=20, energy=30)
                env.camera.set_flash(enabled=False)
                lit = env.observe()
                base = env.save_state()
                env.lighting.set_light("key", energy=15, color_temperature=4100, size=.7)
                changed = env.observe()
                other = env.save_state()
                env.restore_state(base)
                self.assertEqual(lit.image.tobytes(), env.observe().image.tobytes())
                self.assertNotIn("state.load", profile.summary["calls"])
                env.restore_state(second)
                old = env.observe().camera
                self.assertEqual(old["iso"], 400)
                self.assertEqual(old["focal_length_mm"], 42)
                self.assertTrue(old["flash"]["enabled"])
                self.assertFalse(env.deployed_devices)
                env.restore_state(other)
                self.assertEqual(changed.camera["iso"], env.observe().camera["iso"])
                self.assertIn("key", env.deployed_devices)
                env.apply([dict(action="set_pose", params=dict(pose=dict(yaw_deg=20)))])
                env.restore_state(base)
                self.assertEqual(profile.summary["calls"]["checkpoint.restore_file"], 3)
                for handle in (second, base, other):
                    env.release_state(handle)
            report = replay(root / "rec", root / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])

    def test_modifier_and_group_restore(self):
        with PhysBooth(width=96, samples=1, initial_placement="standing", equipment="studio") as env:
            profile = env.attach(Profiler())
            env.reset()
            lights = env.lighting
            lights.set_light("key", distance=1.6, azimuth=40, elevation=20, energy=30)
            lights.set_black_flag("flag", position=[1.2, 0, 1], width=1, height=1)
            lights.set_reflector("bounce", azimuth=-75, elevation=0, distance=1,
                                 width=1, height=1, tint="white")
            before = env.observe()
            original = env.save_state()
            lights.adjust_group(brightness_delta_ev=-1)
            lights.set_reflector("bounce", tint="silver", yaw=10)
            lights.set_black_flag("flag", enabled=False)
            after = env.observe()
            variant = env.save_state()
            self.assertNotEqual(before.image.tobytes(), after.image.tobytes())
            for handle, expected, enabled in [(original, before, True), (variant, after, False)]:
                env.restore_state(handle)
                self.assertEqual(env.deployed_devices["flag"]["enabled"], enabled)
                self.assertEqual(env.observe().image.tobytes(), expected.image.tobytes())
            self.assertEqual(profile.summary["calls"]["checkpoint.restore_memory"], 2)
            self.assertNotIn("state.load", profile.summary["calls"])
