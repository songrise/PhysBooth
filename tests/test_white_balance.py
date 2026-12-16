"""Focused checks for the ISP white balance control."""
import os
import tempfile
import unittest
from pathlib import Path

from physbooth import Equipment, ObservationPolicy, PhysBooth, Recorder, Task, replay
from physbooth.permissions import prepare_action, schemas
from physbooth import white_balance as wb

try:
    import numpy as np
except ImportError:
    np = None


class WhiteBalanceTests(unittest.TestCase):
    def test_contract(self):
        name = "set_white_balance"
        kit = Equipment().resolve("full_frame")
        def context(task):
            return Task.parse(task), ObservationPolicy.PHOTOGRAPHIC, kit, None, [], {}
        for task in ("joint", "lighting_exposure", "camera_only", "available_light",
                     Task(controllable=["isp.white_balance"])):
            self.assertIn(name, schemas(*context(task)))
        for task in ("staging_only", "composition_only", "exposure_only", "lighting_only"):
            self.assertNotIn(name, schemas(*context(task)))
        ctx = context("joint")
        for args in (dict(kelvin=2500), dict(mode="manual", kelvin=10000), dict(mode="auto")):
            prepare_action(dict(action=name, params=args), *ctx)
        for args in ({}, dict(mode="manual"), dict(kelvin=2499), dict(kelvin=10001),
                     dict(kelvin=True), dict(mode="auto", kelvin=6500), dict(mode="sun")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                prepare_action(dict(action=name, params=args), *ctx)
        kit["settings"]["isp"]["enabled"] = False
        self.assertNotIn(name, schemas(*ctx))
        with self.assertRaises(ValueError):
            PhysBooth(simulation={"isp": False}, equipment=Equipment(
                camera={"initial": {"white_balance": {"mode": "auto"}}}))

    @unittest.skipIf(np is None, "requires NumPy")
    def test_sensor(self):
        from physbooth._engine.camera_sensor import sensor_capture
        def capture(setting, rgb=(1., 1., 1.)):
            return sensor_capture(np.full((45, 39, 3), rgb, dtype=np.float32) * 30,
                settings=dict(noise=False, handheld_blur=False),
                capture_state={} if setting is None else dict(white_balance=setting))
        base, meta = capture(None)
        np.testing.assert_array_equal(base, capture(wb.neutral())[0])
        cold, cold_meta = capture(dict(kelvin=3200))
        warm, warm_meta = capture(dict(kelvin=8800))
        self.assertLess(cold[..., 0].mean(), warm[..., 0].mean())
        self.assertGreater(cold[..., 2].mean(), warm[..., 2].mean())
        for key in ("expected_photoelectrons_mean", "saturated_channel_fraction"):
            self.assertEqual(cold_meta[key], meta[key])
            self.assertEqual(warm_meta[key], meta[key])
        for k in (3200, 6500, 8800):
            auto, auto_meta = capture({"mode": "auto"}, wb.illuminant_rgb(k))
            self.assertEqual(auto_meta["isp"]["white_balance"],
                             dict(mode="auto", kelvin=k, fallback=False))
            np.testing.assert_array_equal(auto, capture(dict(kelvin=k), wb.illuminant_rgb(k))[0])
        for raw in (np.zeros((31, 27)), np.ones((31, 27))):
            self.assertEqual(wb.resolve(raw, {"mode":"auto"}, [1, 1, 1])[1],
                             dict(mode="auto", kelvin=6500, fallback=True))

    @unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER"), "requires Blender")
    def test_studio(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "run"
            kit = Equipment(camera={"body":"full_frame", "initial":{"white_balance":{"kelvin":4500}}})
            with PhysBooth(width=192, threads=4, samples=2, final_samples=2,
                    preview_preset="draft", final_preset="draft", task="lighting_exposure",
                    simulation={"noise":False, "handheld_blur":False}, equipment=kit) as env:
                env.attach(Recorder(src, images="all"))
                initial = env.reset()
                p = env.planner
                self.assertEqual(p.capabilities["camera"]["white_balance"], wb.capabilities())
                self.assertIn("set_white_balance", p.action_schemas())
                self.assertEqual(initial.camera["white_balance"], dict(mode="manual", kelvin=4500))
                handle = p.save_state()
                p.camera.set_white_balance(kelvin=3200)
                self.assertEqual(p.observe().camera["white_balance"]["kelvin"], 3200)
                p.camera.set_white_balance(mode="auto")
                self.assertEqual(p.shoot().camera["white_balance"]["mode"], "auto")
                p.restore_state(handle)
                self.assertEqual(p.observe().camera["white_balance"], initial.camera["white_balance"])
                env.set_task("composition_only")
                self.assertNotIn("set_white_balance", p.action_schemas())
            report = replay(src, Path(d) / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])

    @unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER"), "requires Blender")
    def test_bypass(self):
        with PhysBooth(width=160, threads=4, samples=1, preview_preset="draft",
                       simulation={"isp": False}) as env:
            obs = env.reset()
            self.assertNotIn("white_balance", obs.camera)
            self.assertNotIn("white_balance", env.planner.capabilities["camera"])
            self.assertNotIn("set_white_balance", env.planner.action_schemas())
