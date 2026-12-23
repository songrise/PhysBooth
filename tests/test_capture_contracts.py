"""Developer checks for photographic behaviour. No assets or services required."""

import unittest
from copy import deepcopy

from physbooth import PhysBooth
from physbooth.optics import lens_profile
from physbooth._engine import camera_exposure as exposure
from physbooth._engine import camera_exposure_motion as motion
from physbooth._engine import camera_flash as flash
from physbooth._engine import camera_meter_target as target

try:
    import numpy as np
except ImportError:
    np = None


class ExposureTests(unittest.TestCase):
    def test_equal_exposure_and_limits(self):
        state = exposure.default_state()
        def shutter(iso, aperture):
            return exposure.resolve(dict(state, iso=iso), aperture, meter_ev100=7)["shutter_seconds"]

        baseline = shutter(100, 4)
        self.assertAlmostEqual(shutter(400, 8), baseline)
        self.assertAlmostEqual(shutter(800, 4), baseline / 8)
        self.assertAlmostEqual(exposure.resolve(state, 4, meter_ev100=-6)["shutter_seconds"], .25)
        self.assertAlmostEqual(exposure.resolve(state, 4, meter_ev100=32)["shutter_seconds"], 1/8000)
        self.assertEqual(state, exposure.default_state())

    def test_lock_vs_manual(self):
        state = dict(exposure.default_state(), ae_lock_enabled=True, locked_ev100=7,
                     locked_meter_reference=dict(version=1, method="matrix"))
        locked = exposure.resolve(state, 4, meter_ev100=15)
        self.assertFalse(exposure.needs_meter(locked))
        self.assertEqual(locked["shutter_seconds"],
                         exposure.resolve(state, 4, meter_ev100=3)["shutter_seconds"])
        self.assertEqual(target.camera_meter_selection(None, state, {})["method"], "matrix")
        manual = dict(state, mode="M", shutter_seconds=1/125)
        self.assertEqual(exposure.resolve(manual, 8, meter_ev100=2)["shutter_seconds"], 1/125)
        del state["locked_meter_reference"]
        missing = target.camera_meter_selection(None, state, {"auto_exposure_metering": "matrix"})
        self.assertFalse(missing["available"])

    def test_short_shutter_clips_pulse(self):
        pulse = dict(pulse_duration_seconds=.001, energy_j=10)
        for sync, sign in (("front", -1), ("rear", 1)):
            with self.subTest(sync=sync):
                window = flash.pulse_window(dict(pulse, sync=sync), .1)
                self.assertAlmostEqual(window["center_offset_seconds"], sign * .0495)
                short = flash.pulse_window(dict(pulse, sync=sync), .00025)
                self.assertTrue(short["pulse_clipped"])
                self.assertEqual(short["effective_energy_j"], 2.5)
                self.assertEqual(short["handheld_time_window"], [-.5, .5])

    def test_zoom_both_endpoints_and_rotation_bounds(self):
        state = dict(motion.default_state(), enabled=True, zoom_delta_mm=-5)
        settings = {"lens": lens_profile("standard_24_70_f28", "sony_a7")}
        motion.validate_path(state, 65, settings)
        with self.assertRaises(ValueError):
            motion.validate_path(state, 66, settings)
        with self.assertRaises(ValueError):
            motion.validate_path(dict(state, zoom_delta_mm=6), 29, settings)
        motion.validate_update(roll_delta_deg=180, tilt_delta_deg=-180)
        for bad in (180.001, -181, float("nan"), float("inf"), True):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                motion.validate_update(pan_delta_deg=bad)


@unittest.skipIf(np is None, "requires NumPy in the development interpreter")
class ImagingTests(unittest.TestCase):
    def test_spot_vs_matrix_and_preflash(self):
        from physbooth._engine.flash_metering import evaluate_preflash

        state = exposure.default_state("M")
        profile = flash.flash_settings({})
        saved = dict(flash.default_state(profile), enabled=True, output_level="1/32")
        ambient = np.ones((48, 64, 3))
        ambient[24:] *= 8  # Render buffer rows start at the bottom.
        pulse = np.full_like(ambient, 20.)

        def meter(method, uv=None, ttl=False):
            return evaluate_preflash(ambient, pulse, state=state, profile=profile,
                                     saved_flash=dict(saved, ttl_enabled=ttl),
                                     method=method, uv_point=uv)

        dark = meter("spot", (.5, .25))
        bright = meter("spot", (.5, .75))
        matrix = meter("matrix")
        self.assertAlmostEqual(bright["ambient_deviation_ev"] - dark["ambient_deviation_ev"], 3)
        self.assertLess(dark["ambient_deviation_ev"], matrix["ambient_deviation_ev"])
        self.assertLess(matrix["ambient_deviation_ev"], bright["ambient_deviation_ev"])
        self.assertEqual(dark["effective_output_level"], "1/32")
        self.assertGreater(dark["total_deviation_ev"], dark["ambient_deviation_ev"])
        auto = meter("spot", (.5, .25), True)
        self.assertEqual(auto["manual_output_level"], "1/32")
        self.assertEqual(len(auto["candidates"]), len(profile["output_levels"]))
        self.assertLess(abs(auto["total_deviation_ev"]), abs(dark["total_deviation_ev"]))
        self.assertEqual(meter("spot", (.5, .25)), dark)

    def test_bayer_grid_and_strips(self):
        from physbooth._engine.camera_isp import bayer_sample

        rgb = np.broadcast_to([1., 2., 3.], (7, 6, 3))
        raw = bayer_sample(rgb)
        np.testing.assert_array_equal(raw[:2, :2], [[1, 2], [2, 3]])
        np.testing.assert_array_equal(raw[3:], bayer_sample(rgb[3:], row_offset=3))

    def test_tone_curve_preserves_rgb_gain_and_peak_limit(self):
        from physbooth._engine.camera_sensor import PROFILES, _smooth_shadow_response

        profile = PROFILES["sony_a7"]
        gray = 2**-profile.highlight_headroom_ev
        samples = [[0, 0, 0], [gray]*3, [.001, .0002, .0001], [.25, 1, .5], [1, .5, .25]]
        for dtype in (np.float32, np.float64):
            rgb = np.array(samples, dtype=dtype)
            rgb.setflags(write=False)
            mapped = _smooth_shadow_response(rgb, profile)
            np.testing.assert_array_equal(mapped[0], 0.)
            np.testing.assert_allclose(mapped[1], .18)
            # In deep shadows the luminance sets gain. At full well the
            # peak caps gain at unity for the entire colour triplet.
            y = np.sum(rgb[2] * (.2126, .7152, .0722))
            neutral = _smooth_shadow_response(np.full((1, 3), y), profile)
            np.testing.assert_allclose(mapped[2], rgb[2].astype(np.float64) * (neutral[0, 0] / y), rtol=1e-12)
            np.testing.assert_allclose(mapped[3:], rgb[3:], rtol=1e-12)

    def test_sensor_noise_and_integrated_flash(self):
        from physbooth._engine.camera_sensor import sensor_capture

        rgb = np.full((32, 40, 3), 3.0)
        for isp in (True, False):
            with self.subTest(isp=isp):
                cfg = dict(seed=37, isp=dict(enabled=isp), handheld_blur=False)
                saved = deepcopy(cfg)
                actual, _ = sensor_capture(rgb, settings=cfg)
                repeated, _ = sensor_capture(rgb, settings=cfg)
                other, _ = sensor_capture(rgb, settings=dict(cfg, seed=39))
                np.testing.assert_array_equal(repeated, actual)
                self.assertTrue(np.isfinite(actual).all())
                self.assertFalse(np.array_equal(actual, other))
                summed, _ = sensor_capture(rgb * 2, settings=cfg)
                flashed, _ = sensor_capture(rgb, settings=cfg, flash_rgb=rgb,
                                             flash_time_window=(.49, .5))
                np.testing.assert_array_equal(summed, flashed)
                self.assertEqual(cfg, saved)
        clean, _ = sensor_capture(rgb, settings={"enabled": False})
        np.testing.assert_array_equal(clean, rgb)
        self.assertFalse(np.shares_memory(clean, rgb))


class BoundaryTests(unittest.TestCase):
    def test_meter_readout_replay_tolerance_is_local(self):
        from physbooth.playback import _camera_matches

        cam = dict(meter_deviation_ev=-3.0072430559012666, shutter_seconds=.25,
                   exposure_compensation_ev=0.)
        measured = dict(cam, meter_deviation_ev=-3.0072084276346445)
        self.assertTrue(_camera_matches(cam, measured))
        for key in ("shutter_seconds", "exposure_compensation_ev"):
            self.assertFalse(_camera_matches(cam, dict(measured, **{key: cam[key]+.000035})))
        for value in (None, float("nan"), -3.007):
            self.assertFalse(_camera_matches(cam, dict(cam, meter_deviation_ev=value)))
        self.assertFalse(_camera_matches(cam, {}))

    def test_host_controls_absent_from_planner(self):
        planner = PhysBooth().planner
        for name in ("set_task", "reset", "attach", "close", "validate"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(planner, name))


if __name__ == "__main__":
    unittest.main()
