"""Small, offline checks for host settings and the capture branches."""

from dataclasses import asdict
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from physbooth import Equipment, PhysBooth, SimulationConfig, SimulationError, action_schemas


class SimulationTests(unittest.TestCase):
    def test_render_presets(self):
        cfg = PhysBooth()._description()
        self.assertEqual((cfg["preview_preset"], cfg["samples"]), ("standard", 64))
        self.assertEqual((cfg["final_preset"], cfg["final_samples"]), ("high", 256))
        for name, expected in (("draft", (8, 32)), ("standard", (64, 64)), ("high", (256, 256))):
            cfg = PhysBooth(preview_preset=name, final_preset=name)._description()
            self.assertEqual((cfg["samples"], cfg["final_samples"]), expected)
        cfg = PhysBooth.from_config(
            dict(preview_preset="high", final_preset="standard", samples=24),
            final_samples=72,
        )._description()
        self.assertEqual((cfg["preview_preset"], cfg["samples"]), ("high", 24))
        self.assertEqual((cfg["final_preset"], cfg["final_samples"]), ("standard", 72))
        for bad in (
            dict(preview_preset="fast", samples=1),
            dict(final_preset=None),
            dict(samples=False),
            dict(final_samples=4097),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PhysBooth(**bad)

    def test_draft_time_limit(self):
        from physbooth.rendering import PRESETS
        from physbooth._engine.render_state import render_capture

        manager = Mock()
        cycles = manager.scene.cycles
        cycles.time_limit = 37.0
        for failure in (False, True):
            def render(path, *, samples):
                self.assertEqual((cycles.time_limit, samples), (10.0, 48))
                if failure:
                    raise RuntimeError("render failed")
                return path

            manager.render_image.side_effect = render
            if failure:
                with self.assertRaisesRegex(RuntimeError, "render failed"):
                    render_capture(manager, "test.png", name="draft", samples=48)
            else:
                self.assertEqual(
                    render_capture(manager, "test.png", name="draft", samples=48),
                    "test.png",
                )
            self.assertEqual(cycles.time_limit, 37.0)
        self.assertEqual(PRESETS["standard"].cycles_time_limit, 20.0)
        self.assertEqual(PRESETS["high"].cycles_time_limit, 60.0)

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
        from physbooth._engine import camera_optics as optics

        profile = Equipment.parse(None).resolve("full_frame")["settings"]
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
            # A flat target still has optical falloff. Mirror symmetry
            # isolates readout noise without assuming constant irradiance.
            self.assertFalse(np.array_equal(noisy, noisy[::-1, ::-1]))
            np.testing.assert_array_equal(clean, clean[::-1, ::-1])
            self.assertGreater(clean[10, 11, 0], clean[0, 0, 0])
        clean, info = capture(SimulationConfig(noise=False))
        self.assertFalse(info["noise"])
        self.assertEqual(info["isp"]["bayer_pattern"], "RGGB")
        with patch.object(sensor, "_sensor_readout", side_effect=AssertionError):
            bypass = SimulationConfig(sensor=False, handheld_blur=False)
            frame, info = capture(
                bypass, capture_state=dict(iso=200, f_stop=4, shutter_seconds=0.002)
            )
            shaded = optics.apply(rgb, optics.parameters(profile, dict(f_stop=4), 22))
            np.testing.assert_allclose(frame, shaded * .04, rtol=1e-6)
            self.assertNotIn("expected_photoelectrons_mean", info)
            pulse, _ = capture(bypass, flash_rgb=rgb, flash_time_window=(-0.5, -0.4))
            np.testing.assert_allclose(pulse, shaded * .02, rtol=1e-6)


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class BlenderSimulationTests(unittest.TestCase):
    def test_disabled_sweep_does_not_constrain_zoom(self):
        with PhysBooth(width=96, samples=1, preview_preset="draft") as env:
            env.reset()
            cam = env.camera
            cam.zoom(38)
            cam.set_exposure_motion(enabled=True, zoom_delta_mm=3)
            with self.assertRaises(SimulationError):
                cam.zoom(10)
            cam.set_exposure_motion(enabled=False)
            cam.zoom(10)
            checkpoint = env.save_state()
            with self.assertRaises(SimulationError) as rejected:
                cam.set_exposure_motion(enabled=True)
            self.assertTrue(rejected.exception.rolled_back)
            still = env.observe().camera
            self.assertEqual(still["focal_length_mm"], 10)
            self.assertNotIn("focal_length_exposure_mm", still)
            cam.zoom(38)
            env.restore_state(checkpoint)
            cam.zoom(38)
            cam.set_exposure_motion(enabled=True)
            self.assertEqual(env.observe().camera["focal_length_exposure_mm"], [35, 38])
            env.release_state(checkpoint)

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
