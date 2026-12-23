"""Independent ideal-detector and ideal-projection controls."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from physbooth import Equipment, PhysBooth, Recorder, replay

try:
    import numpy as np
except ImportError:
    np = None


class HardwareTests(unittest.TestCase):
    def test_default_and_overrides(self):
        for kit in (Equipment(camera="oracle"), Equipment(camera="oracle", lens="oracle")):
            cap = kit.resolve("sony_a7")["camera"]
            self.assertEqual((cap["body"], cap["lens_profile"]), ("oracle", "oracle"))
            self.assertEqual(cap["focal_length_mm"], [1., 2000.])
            self.assertEqual(cap["aperture_range"], [.1, 128.])
        restricted = Equipment(camera="oracle", lens=dict(profile="oracle", focal_length_mm=[35, 60]))
        self.assertEqual(restricted.resolve("sony_a7")["camera"]["focal_length_mm"], [35., 60.])
        for body, lens in [("apple_iphone_11", "oracle"), ("sony_rx100_vii", "oracle"),
                           ("oracle", "rx100_9_72"), ("oracle", "phone_dual_zoom")]:
            with self.subTest(body=body, lens=lens), self.assertRaises(ValueError):
                Equipment(camera=body, lens=lens).resolve("sony_a7")
        for field, val in (("aperture", .09), ("aperture", 129), ("focal_length_mm", 2001)):
            with self.assertRaises(ValueError):
                Equipment(camera="oracle", lens={"profile": "oracle", field: val}).resolve("sony_a7")

    def test_effective_switches(self):
        env = PhysBooth(equipment=Equipment(camera="oracle", lens="prime_50_f14"),
                        simulation=dict(noise=True, motion_blur=True))
        self.assertFalse(env.simulation.noise)
        self.assertTrue(env.simulation.isp and env.simulation.motion_blur and env.simulation.handheld_blur)
        self.assertFalse(env._description()["simulation"]["noise"])
        self.assertTrue(PhysBooth(equipment=Equipment(lens="oracle")).simulation.noise)


@unittest.skipIf(np is None, "requires NumPy")
class ImageTests(unittest.TestCase):
    state = dict(f_stop=4., shutter_seconds=.001, iso=100, focal_length_mm=50.)

    def test_detector_is_linear_above_white_and_below_adc_step(self):
        from physbooth._engine.camera_sensor import _sensor_readout
        samples = np.array([1e-5, .01234, 18., 500., 10000.])
        for iso, f, t, factor in ((100, 4., .001, 1.), (800, 4., .001, 8.),
                                  (100, 2., .001, 4.), (100, 4., .002, 2.)):
            state = dict(self.state, iso=iso, f_stop=f, shutter_seconds=t)
            raw, meta = _sensor_readout(samples, settings={"profile": "oracle"}, capture_state=state)
            np.testing.assert_allclose(raw, samples * (.01 * factor), rtol=1e-12)
            self.assertEqual(meta["readout"], "ideal_linear")
            self.assertIsNone(meta["parameters"]["full_well_e"])
            self.assertIsNone(meta["parameters"]["adc_bits"])
            self.assertFalse(meta["noise"])
            json.dumps(meta, allow_nan=False)
        cfg = Equipment(camera="sony_a7", lens="oracle").resolve("sony_a7")["settings"]
        raw, meta = _sensor_readout(samples, settings=cfg, capture_state=self.state)
        self.assertLessEqual(raw[-1], 1.)
        quiet, _ = _sensor_readout(samples, settings=dict(cfg, noise=False), capture_state=self.state)
        self.assertEqual(quiet[-1], 1.)
        self.assertFalse(np.array_equal(raw, quiet))
        self.assertGreater(meta["saturated_channel_fraction"], 0.)
        self.assertTrue(meta["noise"])

    def test_projection_and_optional_filters(self):
        from physbooth._engine import camera_optics as optics
        image = np.zeros((40, 96, 3))
        image[0, 0] = 1.
        image[20, 48] = 10.
        for body in ("oracle", "canon_r7", "fuji_gfx100s_ii"):
            cfg = Equipment(camera=body, lens="oracle", filters="all").resolve("sony_a7")["settings"]
            for f, mm in ((.1, 1.), (128., 2000.)):
                params = optics.parameters(cfg, dict(f_stop=f, focal_length_mm=mm), 96)
                self.assertEqual(optics.support_radius(params), 0)
                self.assertEqual(params["corner_loss_ev"], 0.)
                np.testing.assert_array_equal(optics.apply(image, params), image)
            nd = optics.parameters(cfg, dict(self.state, nd_stops=2), 96)
            np.testing.assert_array_equal(optics.apply(image, nd), image / 4)
            mist = optics.parameters(cfg, dict(self.state, diffusion_filter=dict(kind="white_mist", strength="1")), 96)
            self.assertLess(optics.apply(image, mist)[20, 48, 0], 10.)
            self.assertEqual(image[20, 48, 0], 10.)
        cfg = Equipment(camera="oracle", lens="gf_55_f17").resolve("sony_a7")["settings"]
        params = optics.parameters(cfg, dict(f_stop=1.7, focal_length_mm=55.), 360)
        self.assertGreater(params["corner_loss_ev"], 0.)
        self.assertGreater(params["core_sigma_px"], 0.)
        self.assertAlmostEqual(params["image_radius_px"], 5 * np.hypot(43.8, 32.9))

    def test_isp_extreme_highlights_stay_finite(self):
        from physbooth._engine.camera_sensor import sensor_capture

        # At this signal level both float32 finite-difference probes round
        # to the same value. The ideal detector still has zero variance.
        image = np.full((17, 25, 3), 1e6, dtype=np.float32)
        cfg = dict(profile="oracle", handheld_blur=False, isp=dict(enabled=True))
        with np.errstate(divide="raise", invalid="raise"):
            out, _ = sensor_capture(image, settings=cfg, capture_state=self.state)
        self.assertTrue(np.isfinite(out).all())
        self.assertTrue((out > .99).all())

    def test_isp_variance_and_display_boundary(self):
        from physbooth._engine import camera_isp
        from physbooth._engine.camera_sensor import sensor_capture
        cfg = dict(profile="oracle", handheld_blur=False)
        image = np.full((17, 25, 3), 18.)
        image[:4] = 500.
        with patch.object(camera_isp, "develop", wraps=camera_isp.develop) as develop:
            out, info = sensor_capture(image, settings=cfg, capture_state=self.state)
            raw, var = develop.call_args.args[:2]
        self.assertGreater(raw.max(), 1.)
        self.assertEqual(var.max(), 0.)
        self.assertEqual(info["isp"]["bayer_pattern"], "RGGB")
        self.assertFalse(info["noise"])
        self.assertAlmostEqual(out[12, 12, 0], .18, places=4)
        other, _ = sensor_capture(image, settings=dict(cfg, seed=91), capture_state=self.state)
        np.testing.assert_array_equal(out, other)
        for bypass in (dict(isp={"enabled": False}), dict(sensor=False)):
            direct, meta = sensor_capture(image, settings=dict(cfg, **bypass), capture_state=self.state)
            np.testing.assert_allclose(direct, np.minimum(image * .01, 1.))
            self.assertEqual(meta["readout"], "exposure_only" if "sensor" in bypass else "ideal_linear")


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class CaptureTests(unittest.TestCase):
    def test_studio(self):
        for body in ("oracle", "sony_a7"):
            for lens in ("oracle", "prime_50_f14"):
                with self.subTest(body=body, lens=lens), tempfile.TemporaryDirectory() as d:
                    src = Path(d) / "run"
                    with PhysBooth(equipment=Equipment(camera=body, lens=lens),
                                   simulation=dict(handheld_blur=False), device="cpu",
                                   width=192, samples=2, final_samples=2, threads=4,
                                   preview_preset="draft", final_preset="draft") as env:
                        if body == lens:
                            env.attach(Recorder(src, images="all"))
                        env.reset()
                        cam = env.camera
                        if body == lens:
                            for mm, aperture in ((1., .1), (2000., 128.)):
                                cam.zoom(mm)
                                cam.set_aperture(aperture)
                                view = env.observe().camera
                                self.assertAlmostEqual(view["focal_length_mm"], mm)
                                self.assertAlmostEqual(view["f_stop"], aperture)
                        if lens == "oracle":
                            cam.zoom(50.)
                        cam.set_aperture(2.8)
                        shot = env.shoot()
                        self.assertEqual(shot.camera["profile"], body)
                        self.assertEqual(shot.camera["lens_profile"], lens)
                        self.assertAlmostEqual(shot.camera["focal_length_mm"], 50.)
                        self.assertAlmostEqual(shot.camera["f_stop"], 2.8, places=5)
                        self.assertIsNotNone(shot.image.getbbox())
                    if body == lens:
                        report = replay(src, Path(d) / "replay")
                        self.assertTrue(report["metadata_match"], report["differences"])
