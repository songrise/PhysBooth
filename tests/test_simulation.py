"""Small, offline checks for host settings and the capture branches."""

from dataclasses import asdict
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from physbooth import Equipment, PhysBooth, SimulationConfig, action_schemas


class SimulationTests(unittest.TestCase):
    def test_host_settings(self):
        self.assertEqual(PhysBooth().simulation, SimulationConfig())
        self.assertEqual(
            PhysBooth(handheld_blur=False, motion_blur=True).simulation,
            SimulationConfig(handheld_blur=False, motion_blur=True),
        )
        cfg = PhysBooth.from_config(
            Path(__file__).resolve().parents[1] / "examples" / "simulation.yaml"
        )
        self.assertEqual(
            cfg.simulation, SimulationConfig(isp=False, handheld_blur=False)
        )
        self.assertFalse(hasattr(cfg.planner, "simulation"))
        self.assertNotIn("set_simulation", action_schemas())
        self.assertFalse(SimulationConfig(sensor=False).noise)
        self.assertFalse(SimulationConfig(sensor=False).isp)
        for request in (
            {"sensor": False, "isp": True},
            {"sensor": False, "noise": True},
            {"isp": "off"},
            {"sensor": 0},
            {"handheld_blur": 1},
            {"ispp": False},
        ):
            with self.subTest(request=request), self.assertRaises(ValueError):
                PhysBooth(simulation=request)
        with self.assertRaises(ValueError):
            PhysBooth(simulation={"motion_blur": False}, motion_blur=True)

    @unittest.skipUnless(
        importlib.util.find_spec("numpy"), "optional host NumPy for sensor math"
    )
    def test_readout_switches(self):
        import numpy as np
        from physbooth._engine import camera_sensor as sensor

        profile = Equipment.parse(None).resolve("sony_a7_matrix")["settings"]
        rgb = np.full((20, 22, 3), 4, dtype=np.float32)

        def capture(sim, **kwargs):
            return sensor.sensor_capture(
                rgb, settings=sim.capture_settings(profile), **kwargs
            )

        default, meta = capture(SimulationConfig())
        np.testing.assert_array_equal(
            default, sensor.sensor_capture(rgb, settings=profile)[0]
        )
        self.assertEqual(meta["isp"]["bayer_pattern"], "RGGB")
        with patch(
            "physbooth._engine.camera_isp.capture_isp", side_effect=AssertionError
        ):
            noisy, info = capture(SimulationConfig(isp=False))
            self.assertFalse(info["isp"]["enabled"])
            self.assertIn("expected_photoelectrons_mean", info)
            clean, _ = capture(SimulationConfig(isp=False, noise=False))
            self.assertGreater(np.ptp(noisy), 0)
            self.assertEqual(np.ptp(clean), 0)
        clean, info = capture(SimulationConfig(noise=False))
        self.assertFalse(info["noise"])
        self.assertEqual(info["isp"]["bayer_pattern"], "RGGB")
        with patch.object(sensor, "_sensor_readout", side_effect=AssertionError):
            bypass = SimulationConfig(sensor=False, handheld_blur=False)
            frame, info = capture(
                bypass, capture_state=dict(iso=200, f_stop=4, shutter_seconds=0.002)
            )
            np.testing.assert_allclose(frame, 0.16)
            self.assertNotIn("expected_photoelectrons_mean", info)
            pulse, _ = capture(bypass, flash_rgb=rgb, flash_time_window=(-0.5, -0.4))
            np.testing.assert_allclose(pulse, 0.08)


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class BlenderSimulationTests(unittest.TestCase):
    def test_studio(self):
        for sim in (
            SimulationConfig(isp=False),
            SimulationConfig(sensor=False, handheld_blur=False),
        ):
            with (
                self.subTest(sim=sim),
                PhysBooth(
                    simulation=sim,
                    width=128,
                    samples=1,
                    final_samples=1,
                    task="composition_only",
                ) as env,
            ):
                preview = env.reset()
                self.assertEqual(preview.camera["camera_mode"], "A")
                checkpoint = env.save_state()
                env.camera.zoom(55)
                env.restore_state(checkpoint)
                photo = env.shoot()
                self.assertEqual(
                    preview.camera["focal_length_mm"], photo.camera["focal_length_mm"]
                )
                self.assertTrue(photo.image.getbbox())
                for name in ("view", "photo"):
                    meta = json.loads(
                        (Path(env._temp.name) / f"{name}.png.capture.json").read_text()
                    )
                    self.assertEqual(meta["simulation"], asdict(sim))
                    self.assertEqual("expected_photoelectrons_mean" in meta, sim.sensor)
                    self.assertEqual("low_snr_channel_fraction" in meta, sim.sensor)
                    self.assertFalse(meta["isp"]["enabled"])
