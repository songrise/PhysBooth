"""Focused optical contracts. Blender tests use the built-in studio only."""
import os
import math
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from physbooth import Equipment, ObservationPolicy, PhysBooth, Recorder, Task, replay
from physbooth.permissions import prepare_action, schemas
from physbooth._engine.camera_exposure import resolve, default_state

try:
    import numpy as np
except ImportError:
    np = None


def kit(filters="all", lens="standard_24_70_f28", body="sony_a7"):
    return Equipment(lens=lens, filters=filters).resolve(body)


class EquipmentTests(unittest.TestCase):
    def test_camera_body_and_metering(self):
        from physbooth.equipment import PROFILES
        from physbooth._engine.camera_sensor import PROFILES as sensors, capture_settings
        self.assertEqual(set(PROFILES), {"sony_a7", "sony_a6000", "apple_iphone_11", "canon_r5", "canon_r7", "fuji_gfx100s_ii", "sony_rx100_vii", "oracle"})
        self.assertEqual(set(PROFILES), set(sensors))
        self.assertEqual(PhysBooth()._description()["camera"], "sony_a7")
        phone = Equipment.parse("smartphone").resolve("sony_a7")
        self.assertEqual(phone["camera"]["body"], "apple_iphone_11")
        self.assertEqual(phone["settings"]["profile"], "apple_iphone_11")
        for body in PROFILES:
            expected = "spot" if body in ("sony_a6000", "apple_iphone_11") else "multi"
            defaults = Equipment().resolve(body)
            self.assertEqual(defaults["camera"]["metering"][0], expected)
            self.assertEqual(capture_settings({"profile": body})["auto_exposure_metering"],
                             defaults["settings"]["auto_exposure_metering"])
            for method, internal in [("multi", "matrix"), ("spot", "center")]:
                with self.subTest(body=body, method=method):
                    c = Equipment(camera={"body": body, "metering": [method]}).resolve("sony_a7")
                    self.assertEqual(c["camera"]["body"], body)
                    self.assertEqual(c["camera"]["metering"], [method])
                    self.assertEqual(c["settings"]["auto_exposure_metering"], internal)
                    self.assertEqual(capture_settings(c["settings"])["profile"], body)
        for old in ("full_frame", "aps_c", "smartphone", "sony_a7_matrix", "iphone_11", "dslr", "apsc", "aps-c", "phone"):
            with self.subTest(rejected=old):
                with self.assertRaises(ValueError):
                    PhysBooth(camera=old)
                with self.assertRaises(ValueError):
                    Equipment(camera=old).resolve("sony_a7")
                with self.assertRaises(ValueError):
                    capture_settings({"profile": old})

    def test_body_and_lens_are_independent(self):
        for body in ("sony_a6000", "sony_a7"):
            c = kit(body=body)["camera"]
            self.assertEqual(c["aperture_range"], [2.8, 22.])
            self.assertEqual(c["focal_length_mm"], [24., 70.])
        self.assertFalse(kit(lens="prime_50_f14")["camera"]["adjustable_focal_length"])
        self.assertEqual(kit(lens=None, body="apple_iphone_11")["camera"]["lens_profile"], "phone_dual_zoom")
        for kwargs in (dict(body="apple_iphone_11"), dict(lens="unknown"),
                       dict(lens={"profile": "standard_24_70_f28", "aperture": 2.0}),
                       dict(filters=["nd", "nd"]), dict(filters=["cpl"])):
            with self.assertRaises(ValueError):
                kit(**kwargs)

    def test_extended_lenses(self):
        from physbooth._engine.camera_sensor import capture_settings
        for name, limits in {
            "ultrawide_16_35_f28": [16, 35], "prime_24_f14": [24, 24],
            "prime_85_f14": [85, 85], "prime_135_f18": [135, 135],
            "macro_100_f28": [100, 100], "telephoto_70_200_f28": [70, 200],
        }.items():
            for body in ("sony_a7", "sony_a6000"):
                with self.subTest(name=name, body=body):
                    k = kit(lens=name, body=body)
                    self.assertEqual(k["camera"]["focal_length_mm"], limits)
                    self.assertNotIn("min_focus_m", k["camera"])
                    self.assertNotIn("corner_ev", k["camera"])
                    cfg = capture_settings(k["settings"])
                    self.assertEqual(cfg["lens"]["profile"], name)
                    cfg["lens"]["min_focus_m"] = .001
                    with self.assertRaises(ValueError):
                        capture_settings(cfg)
        with self.assertRaises(ValueError):
            kit(lens=dict(profile="prime_85_f14", min_focus_m=.1))

    def test_lens_manifest(self):
        from physbooth._lens_shading import CALIBRATIONS
        from physbooth.optics import LENSES
        self.assertEqual(set(CALIBRATIONS), set(LENSES))
        for name, spec in LENSES.items():
            table = CALIBRATIONS[name]
            with self.subTest(profile=name):
                self.assertEqual((table.rows[0][0], table.rows[-1][0]), spec.focal_mm)
                self.assertEqual(table.source == "estimated", name in ("generic_zoom", "phone_dual_zoom"))
                for mm, row in table.rows:
                    for aperture, ev in row:
                        self.assertAlmostEqual(table.loss_ev(mm, aperture), ev)
                    self.assertEqual(table.loss_ev(mm, 32), row[-1][1])
        self.assertEqual(CALIBRATIONS["prime_50_f14"].loss_ev(50, 1.4), 2.89)
        zoom = CALIBRATIONS["standard_24_70_f28"]
        self.assertAlmostEqual(zoom.loss_ev(32, math.sqrt(2.8 * 4)),
                               (2.39 + 1.53 + 1.68 + 1.00) / 4)

    def test_rf_equipment(self):
        from physbooth._engine.camera_sensor import capture_settings, profile_metadata
        from physbooth.optics import minimum_focus_m
        for body, width, height, capacity, noise in (
            ("canon_r5", 36., 24., 49605, 4.14), ("canon_r7", 22.3, 14.8, 25499, 3.97)
        ):
            cfg = kit(lens=None, body=body)["settings"]
            self.assertEqual(cfg["lens"]["profile"], "rf_24_70_f28")
            p = profile_metadata(cfg)["parameters"]
            self.assertEqual((p["sensor_width_mm"], p["sensor_height_mm"]), (width, height))
            self.assertEqual((p["full_well_e"], p["read_noise_e"]), (capacity, noise))
            self.assertEqual(p["adc_bits"], 14)
            lens = kit(lens=dict(profile="rf_24_70_f28", focal_length_mm=[35, 60]),
                       body=body)["settings"]["lens"]
            self.assertAlmostEqual(minimum_focus_m(lens, 47), .295)
            with self.assertRaisesRegex(ValueError, "mount"):
                kit(lens="standard_24_70_f28", body=body)
            with self.assertRaisesRegex(ValueError, "mount"):
                capture_settings(dict(cfg, profile="sony_a6000"))
            with self.assertRaises(ValueError):
                kit(lens=dict(profile="rf_50_f12", aperture=1.1), body=body)

    def test_rx100_equipment(self):
        from physbooth.optics import minimum_focus_m, aperture_at
        from physbooth._engine.camera_aperture import initial_aperture, validate_aperture
        from physbooth._engine.camera_exposure_motion import validate_path
        body = "sony_rx100_vii"
        kit = Equipment(camera=body).resolve("sony_a7")
        cfg, cap = kit["settings"], kit["camera"]
        self.assertEqual(cap["lens_profile"], "rx100_9_72")
        self.assertEqual(kit["initial"]["focal_length_mm"], 9.)
        self.assertEqual(cap["equivalent_focal_length_mm"], [24, 200])
        self.assertEqual(cap["modes"], ["A", "S", "M"])
        for mm, stop in [(9, 2.8), (10, 3.2), (13, 3.5), (18.6, 4), (37.4, 4), (72, 4.5)]:
            self.assertEqual(aperture_at(cfg["lens"], mm), (stop, 11))
            self.assertEqual(initial_aperture(2.8, cfg, focal_mm=mm), stop)
            self.assertEqual(validate_aperture(stop, cfg, focal_mm=mm), stop)
        self.assertAlmostEqual(minimum_focus_m(cfg["lens"], 9), .08)
        self.assertAlmostEqual(minimum_focus_m(cfg["lens"], 72), 1.)
        narrow = Equipment(camera=body, lens=dict(focal_length_mm=[50, 70])).resolve(body)
        self.assertEqual(narrow["camera"]["aperture_range"], [4.5, 11])
        with self.assertRaises(ValueError):
            Equipment(camera=dict(body=body, initial=dict(focal_length_mm=72, aperture=2.8))).resolve(body)
        with self.assertRaises(ValueError):
            Equipment(camera=body, lens=dict(aperture=2.8)).resolve(body)
        with self.assertRaises(ValueError):
            validate_path(dict(zoom_delta_mm=-63), 9, cfg, f_stop=2.8)
        validate_path(dict(zoom_delta_mm=-63), 9, cfg, f_stop=4.5)

    def test_gfx_equipment(self):
        from physbooth._engine.camera_sensor import capture_settings, profile_metadata
        body = "fuji_gfx100s_ii"
        defaults = kit(lens=None, body=body)
        self.assertEqual(defaults["camera"]["lens_profile"], "gf_55_f17")
        p = profile_metadata(defaults["settings"])["parameters"]
        self.assertEqual((p["sensor_width_mm"], p["sensor_height_mm"]), (43.8, 32.9))
        self.assertEqual((p["full_well_e"], p["read_noise_e"], p["adc_bits"]), (41871., 3.46, 16))
        for name, mm, aperture, blades, near in (
            ("gf_23_f4", 23, [4, 32], 9, .38), ("gf_55_f17", 55, [1.7, 22], 11, .5),
            ("gf_80_f17", 80, [1.7, 22], 9, .7), ("gf_110_f2", 110, [2, 22], 9, .9)
        ):
            cfg = kit(lens=name, body=body)
            cap = cfg["camera"]
            self.assertFalse(cap["adjustable_focal_length"])
            self.assertEqual(cap["focal_length_mm"], [mm, mm])
            self.assertEqual(cap["aperture_range"], aperture)
            settings = capture_settings(cfg["settings"])
            self.assertEqual(settings["lens"]["aperture_blades"], blades)
            self.assertEqual(settings["lens"]["min_focus_m"], near)
            with self.assertRaisesRegex(ValueError, "mount"):
                capture_settings(dict(settings, profile="canon_r5"))
        for foreign in ("rf_50_f12", "prime_50_f14", "generic_zoom", "macro_100_f28"):
            with self.assertRaisesRegex(ValueError, "mount"):
                kit(lens=foreign, body=body)

    def test_phone_zoom(self):
        from physbooth.optics import linked_aperture
        from physbooth._engine.camera_sensor import capture_settings
        from physbooth._engine.camera_exposure_motion import default_state, validate_path
        from physbooth.viewfinder import readout_labels
        resolved = kit(lens=None, body="apple_iphone_11")
        cap = resolved["camera"]
        self.assertEqual(cap["modes"], ["A", "M"])
        self.assertFalse(cap["adjustable_aperture"])
        self.assertTrue(cap["aperture_coupled_to_zoom"])
        self.assertEqual(cap["equivalent_focal_length_mm"], [13., 26.])
        self.assertEqual(resolved["initial"]["focal_length_mm"], 4.25)
        cfg = capture_settings(resolved["settings"])
        for f, aperture, ratio in [(2.125, 2.4, "0.5"), (3.1875, 2.1, "0.75"),
                                   (3.4, 2.04, "0.8"), (4.25, 1.8, "1")]:
            self.assertAlmostEqual(linked_aperture(cfg["lens"], f), aperture)
            label = readout_labels(dict(lens_profile=cap["lens_profile"], focal_length_mm=f))
            self.assertEqual(label["lens"], f"{ratio}× ({f:g} mm)")
        narrow = kit(lens=dict(focal_length_mm=[2.55, 3.4]), body="apple_iphone_11")
        self.assertAlmostEqual(narrow["camera"]["aperture_range"][0], 2.04)
        self.assertAlmostEqual(narrow["camera"]["aperture_range"][1], 2.28)
        self.assertEqual(narrow["initial"]["focal_length_mm"], 3.4)
        fixed = kit(lens=dict(focal_length_mm=3.4), body="apple_iphone_11")
        self.assertFalse(fixed["camera"]["adjustable_focal_length"])
        self.assertEqual(capture_settings(fixed["settings"])["lens"]["aperture_range"], [2.04, 2.04])
        for c in (dict(modes=["S"]), dict(initial=dict(aperture=2)),
                  dict(initial=dict(focal_length_mm=13))):
            with self.assertRaises(ValueError):
                Equipment(camera=dict(body="apple_iphone_11", **c)).resolve("apple_iphone_11")
        with self.assertRaises(ValueError):
            kit(lens=dict(aperture=1.8), body="apple_iphone_11")
        with self.assertRaises(ValueError):
            validate_path(dict(default_state(), zoom_delta_mm=1), 4.25, cfg)

    def test_policy_and_equipment(self):
        def context(task, filters):
            return Task.parse(task), ObservationPolicy.PHOTOGRAPHIC, kit(filters), None, [], {}
        nd, mist = "set_nd_filter", "set_diffusion_filter"
        for task in ("composition_only", "staging_only", "lighting_only"):
            self.assertFalse({nd, mist}.intersection(schemas(*context(task, "all"))))
        self.assertFalse({nd, mist}.intersection(schemas(*context("joint", None))))
        self.assertNotIn(mist, schemas(*context("joint", ["nd"])))
        ctx = context("lighting_exposure", ["black_mist", "nd"])
        self.assertEqual(schemas(*ctx)[mist]["properties"]["kind"]["enum"], ["off", "black_mist"])
        for name, args in [(nd, {"stops": x}) for x in (-1, 11, True, 1.5)] + [
            (mist, {"kind": "black_mist"}), (mist, {"kind": "off", "strength": "1"}),
            (mist, {"kind": "white_mist", "strength": "1"}),
            (mist, {"kind": "black_mist", "strength": "3/4"}),
        ]:
            with self.assertRaises(ValueError):
                prepare_action(dict(action=name, params=args), *ctx)
        for name, args in [(nd, {"stops": 0}), (nd, {"stops": 10}),
                           (mist, {"kind": "off"}), (mist, {"kind": "black_mist", "strength": "1"})]:
            prepare_action(dict(action=name, params=args), *ctx)


@unittest.skipIf(np is None, "host NumPy unavailable")
class OpticsTests(unittest.TestCase):
    def test_rf_crop(self):
        from physbooth._engine import camera_optics
        state = dict(focal_length_mm=15., f_stop=2.8)
        full, crop = [
            camera_optics.parameters(kit(lens="rf_15_35_f28", body=b)["settings"], state, 900)
            for b in ("canon_r5", "canon_r7")
        ]
        self.assertEqual(full["corner_loss_ev"], 4.57)
        self.assertAlmostEqual(full["image_radius_px"], math.hypot(450, 300))
        self.assertAlmostEqual(crop["image_radius_px"]/full["image_radius_px"], 36/22.3)
        for cfg in (full, crop):
            self.assertEqual(cfg["psf_source"], "measured_mtf50_fit")
        image = np.ones((600, 900, 3))
        self.assertGreater(camera_optics.apply(image, crop)[0, 0, 1],
                           camera_optics.apply(image, full)[0, 0, 1])

    def test_psf(self):
        from physbooth._engine.camera_optics import apply, parameters, support_radius
        cfg = kit()["settings"]
        src = np.zeros((129, 193, 3))
        src[64, 96] = 100
        def psf(f, kind=None):
            state = {"f_stop": f}
            if kind:
                state["diffusion_filter"] = dict(kind=kind, strength="1/2")
            return parameters(cfg, state, src.shape[1])
        self.assertLess(psf(5.6)["core_sigma_px"], psf(22)["core_sigma_px"])
        # At 24 mm, the GM II chart peaks at f/2.8 in the center and
        # f/5.6 at the extreme edge. They need not peak together.
        self.assertLess(psf(2.8)["core_sigma_px"], psf(5.6)["core_sigma_px"])
        self.assertLess(psf(5.6)["field_sigma_px"][-1], psf(2.8)["field_sigma_px"][-1])
        frames = []
        for kind in (None, "black_mist", "white_mist"):
            # Isolate kernel energy from radial transmission and magnification.
            optics = dict(psf(4, kind), corner_loss_ev=0., tca_model=None)
            frame = apply(src, optics)
            frames.append(frame)
            np.testing.assert_allclose(frame.sum((0, 1)), 100)
            np.testing.assert_allclose(apply(np.ones_like(src), optics), 1.)
            self.assertGreater(frame[64, 100, 0], 0)
            self.assertGreater(frame[64, 96, 0], 1)
            m = support_radius(optics)
            crop = apply(src[60-m:68+m, 92-m:100+m], optics,
                         origin=(92-m, 60-m), frame_height=len(src))
            np.testing.assert_allclose(crop[m:-m, m:-m], frame[60:68, 92:100], atol=1e-9)
        a, b, c = [f[64, 100, 0] for f in frames]
        self.assertLess(a, b)
        self.assertLess(b, c)
        self.assertEqual(src.sum(), 300)

    def test_vignette(self):
        from physbooth._engine.camera_optics import apply, parameters
        src = np.ones((401, 601, 3))
        def flat(body, aperture, focal):
            cfg = kit(lens="ultrawide_16_35_f28", body=body)["settings"]
            opt = parameters(cfg, dict(f_stop=aperture, focal_length_mm=focal), 601)
            return apply(src, opt)
        wide = flat("sony_a7", 2.8, 16)
        self.assertAlmostEqual(wide[200, 300, 0], 1., places=4)
        # The outer pixel center is inside the design corner, and PSF mixes
        # neighboring pixels. Check optical amplitude separately below.
        self.assertAlmostEqual(-np.log2(wide[0, 0, 0]), 3.47, delta=.04)
        self.assertGreater(flat("sony_a7", 8., 16)[0, 0, 0], wide[0, 0, 0])
        self.assertGreater(flat("sony_a7", 2.8, 35)[0, 0, 0], wide[0, 0, 0])
        self.assertGreater(flat("sony_a6000", 2.8, 16)[0, 0, 0], wide[0, 0, 0])
        np.testing.assert_allclose(wide, wide[::-1, ::-1])
        np.testing.assert_array_equal(src, 1.)

    def test_cfa_shading_and_variance(self):
        from physbooth._engine import camera_isp as isp, camera_optics as optics
        from physbooth._engine.camera_sensor import capture_settings
        cfg = capture_settings(kit(lens="prime_50_f14")["settings"])
        shape = (259, 385)
        opt = optics.parameters(cfg, dict(f_stop=1.4, optical_center_uv=[.4, .6]), shape[1])
        src = np.full((*shape, 3), .25)
        src[0, 0] = -.01
        src[-1, -1] = 1.

        def readout(sample, stream):
            return sample, dict(gain_ev=0, parameters=dict(full_well_e=10000, read_noise_e=2,
                                adc_bits=14, adc_black_level_dn=512), saturated_channel_fraction=0.,
                                low_snr_channel_fraction=0., expected_photoelectrons_mean=10.)

        # Inspect the signed CFA and its noise estimate before demosaicing.
        with patch.object(isp, "develop") as develop:
            isp.capture_isp(src, cfg, readout, None, rng=None, optics=opt)
        raw, variance = develop.call_args.args[:2]
        y, x = np.indices(shape)
        r2 = np.minimum(1., ((x+.5-.4*385)**2 + (y+.5-.4*259)**2) / opt["image_radius_px"]**2)
        gain = 2 ** (.8 * 2.89 * r2 * (.4 + .6*r2))
        fraction = src[..., 0]
        np.testing.assert_allclose(raw, fraction * gain, rtol=1e-6)
        estimate = np.maximum(fraction, 0)/10000 + (2/10000)**2 + 1/(12*15871**2)
        np.testing.assert_allclose(variance, estimate * gain**2, rtol=1e-6)
        self.assertLess(raw[0, 0], 0.)
        self.assertGreater(raw[-1, -1], 1.)

    def test_flat_field_light_and_noise(self):
        from physbooth._engine import camera_isp as isp, camera_sensor as sensor
        cfg = dict(kit(lens="prime_50_f14")["settings"], handheld_blur=False, seed=13)
        state = dict(f_stop=1.4, shutter_seconds=.01, iso=100, focal_length_mm=50.)
        # Inspect the actual sensor pipeline before nonlinear tone mapping.
        src = np.ones((401, 601, 3), dtype=np.float32)
        with patch.object(isp, "develop") as develop:
            sensor.sensor_capture(src, settings=dict(cfg, noise=False), capture_state=state)
            clean = develop.call_args.args[0]
            sensor.sensor_capture(src, settings=dict(cfg, noise=True), capture_state=state)
            noisy = develop.call_args.args[0]
        self.assertAlmostEqual(np.log2(clean[200, 300] / clean[0, 0]), .578, delta=.025)
        relative = (noisy - clean) / clean
        self.assertGreater(relative[:24, :24].std(), 1.8 * relative[188:212, 288:312].std())

    def test_shading_switches(self):
        from physbooth._engine.camera_sensor import sensor_capture
        from physbooth._engine.camera_isp import ISP_VERSION
        state = dict(default_state(), f_stop=1.4, focal_length_mm=50)
        src = np.ones((201, 301, 3))
        cfg = dict(kit(lens="prime_50_f14")["settings"], handheld_blur=False, noise=False)
        for sensor, isp in [(True, True), (True, False), (False, False)]:
            with self.subTest(sensor=sensor, isp=isp):
                settings = dict(cfg, sensor=sensor, isp={"enabled": isp})
                _, meta = sensor_capture(src, settings=settings, capture_state=state)
                optics = meta["optics"]
                self.assertEqual(optics["corner_loss_ev"], 2.89)
                self.assertAlmostEqual(optics["residual_corner_ev"], .578 if isp else 2.89)
                if isp:
                    self.assertEqual(meta["isp"]["version"], ISP_VERSION)
                    expected = meta["expected_photoelectrons_mean"]
                elif sensor:
                    self.assertAlmostEqual(meta["expected_photoelectrons_mean"], expected)

    def test_shifted_spot_matches_frame(self):
        from physbooth._engine.camera_optics import apply, parameters, support_radius
        src = np.random.default_rng(17).random((213, 321, 3))
        opt = parameters(kit()["settings"], dict(f_stop=2.8, optical_center_uv=[.4, .6]), 321)
        full = apply(src, opt)
        np.testing.assert_allclose(apply(src[::-1], opt, bottom_up=True), full[::-1])
        margin = support_radius(opt)
        y, x = 48, 264
        crop = src[::-1][y-margin:y+margin+8, x-margin:x+margin+8]
        spot = apply(crop, opt, origin=(x-margin, y-margin), frame_height=len(src), bottom_up=True)
        np.testing.assert_allclose(spot[margin:-margin, margin:-margin], full[::-1][y:y+8, x:x+8])

    def test_through_lens(self):
        from physbooth._engine.camera_sensor import sensor_capture
        from physbooth._engine.camera_metering import evaluate_auto_exposure
        from physbooth._engine.camera_optics import apply, parameters
        cfg = dict(kit()["settings"], noise=False, handheld_blur=False)
        x = np.full((32, 48, 3), 3., dtype=np.float32)
        states = [dict(default_state(), nd_stops=k) for k in (0, 2)]
        evs = [evaluate_auto_exposure(apply(x, parameters(cfg, st, 48)), "matrix")["ev100"] for st in states]
        self.assertAlmostEqual(evs[0] - evs[1], 2., places=5)
        for mode, key, ratio in [("A", "shutter_seconds", 4.), ("S", "f_stop", .5)]:
            outcomes = [resolve(dict(st, mode=mode), 4., meter_ev100=ev + 2)[key]
                        for st, ev in zip(states, evs)]
            self.assertAlmostEqual(outcomes[1]/outcomes[0], ratio, places=5)
        for sensor, isp in [(True, True), (True, False), (False, False)]:
            readings = []
            for st in states:
                out, meta = sensor_capture(x, settings=dict(cfg, sensor=sensor, isp={"enabled": isp}),
                    capture_state=st, flash_rgb=x, flash_time_window=(-.5, -.4))
                readings.append(meta["expected_photoelectrons_mean"] if sensor else out.mean())
            self.assertAlmostEqual(readings[0]/readings[1], 4., places=5)


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class CaptureTests(unittest.TestCase):
    def test_rx100_studio(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "compact"
            with PhysBooth(equipment=Equipment(camera="sony_rx100_vii"),
                           width=192, threads=4, samples=2, final_samples=2,
                           preview_preset="draft", final_preset="draft") as env:
                env.attach(Recorder(src, images="all"))
                wide = env.reset().camera
                self.assertEqual(wide["focal_length_mm"], 9.)
                self.assertEqual(wide["equivalent_focal_length_mm"], 24.)
                env.camera.set_mode("M")
                env.camera.set_aperture(2.8)
                env.camera.zoom(72.)
                tele = env.observe().camera
                self.assertEqual(tele["f_stop"], 4.5)
                self.assertEqual(tele["equivalent_focal_length_mm"], 200.)
                from physbooth.errors import SimulationError
                with self.assertRaises(SimulationError) as bad:
                    env.camera.set_aperture(2.8)
                self.assertEqual(bad.exception.code, "OUT_OF_RANGE")
                self.assertEqual(bad.exception.details["minimum"], 4.5)
                self.assertTrue(env.camera.set_focus_distance(.2)["focus_limited"])
                checkpoint = env.save_state()
                env.camera.zoom(9.)
                env.camera.set_aperture(2.8)
                env.restore_state(checkpoint)
                shot = env.shoot()
                self.assertEqual(shot.camera["focal_length_mm"], 72.)
                self.assertEqual(shot.camera["f_stop"], 4.5)
            report = replay(src, Path(d) / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])

    def test_rx100_composition(self):
        kit = Equipment(camera=dict(body="sony_rx100_vii", initial=dict(aperture=2.8)))
        with PhysBooth(equipment=kit, task="composition_only", width=192, samples=2,
                       threads=4, preview_preset="draft") as env:
            env.reset()
            env.camera.zoom(13.)
            self.assertAlmostEqual(env.observe().camera["f_stop"], 3.5)
            env.camera.zoom(72.)
            self.assertAlmostEqual(env.observe().camera["f_stop"], 4.5)
            env.camera.zoom(9.)
            self.assertAlmostEqual(env.observe().camera["f_stop"], 4.5)

    def test_gfx_studio(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "gfx"
            with PhysBooth(equipment=Equipment(camera="fuji_gfx100s_ii", lens="gf_80_f17"),
                           width=192, threads=4, samples=2, final_samples=2,
                           preview_preset="draft", final_preset="draft") as env:
                env.attach(Recorder(src, images="all"))
                obs = env.reset()
                self.assertEqual(obs.camera["profile"], "fuji_gfx100s_ii")
                self.assertEqual(obs.camera["focal_length_mm"], 80.)
                self.assertTrue(env.camera.set_focus_distance(.5)["focus_limited"])
                env.camera.set_focus_distance(2.)
                env.camera.set_aperture(1.7)
                checkpoint = env.save_state()
                env.camera.set_aperture(8.)
                env.restore_state(checkpoint)
                shot = env.shoot()
                self.assertAlmostEqual(shot.camera["f_stop"], 1.7, places=5)
                self.assertEqual(shot.camera["lens_profile"], "gf_80_f17")
                self.assertIsNotNone(shot.image.getbbox())
            report = replay(src, Path(d) / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])

    def test_rf_studio(self):
        for body, lens, aperture in (("canon_r5", "rf_50_f12", 1.2),
                                     ("canon_r7", "rf_24_70_f28", 2.8)):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as d:
                src = Path(d) / "run"
                with PhysBooth(equipment=Equipment(camera=body, lens=lens), width=192,
                               samples=2, final_samples=2, threads=4,
                               preview_preset="draft", final_preset="draft") as env:
                    env.attach(Recorder(src, images="all"))
                    obs = env.reset()
                    self.assertEqual(obs.camera["profile"], body)
                    cam = env.camera
                    cam.set_aperture(aperture)
                    if body == "canon_r7":
                        cam.zoom(24)
                        cam.set_focus_distance(.25)
                        self.assertAlmostEqual(env.observe().camera["focus_distance"], .25)
                        cam.zoom(70)
                        self.assertTrue(env.observe().camera["focus_limited"])
                        cam.set_focus_distance(2.)
                    photo = env.shoot()
                    self.assertEqual(photo.camera["lens_profile"], lens)
                    self.assertAlmostEqual(photo.camera["f_stop"], aperture, places=5)
                    self.assertIsNotNone(photo.image.getbbox())
                report = replay(src, Path(d) / "replay")
                self.assertTrue(report["metadata_match"], report["differences"])

    def test_private_focus_stop(self):
        with PhysBooth(equipment=Equipment(lens="prime_85_f14"), width=160, samples=1,
                       preview_preset="draft", simulation={"noise":False, "handheld_blur":False}) as env:
            env.reset()
            p = env.planner
            self.assertNotIn("min_focus_m", str(p.capabilities))
            self.assertNotIn("min_focus_m", str(p.action_schemas()))
            self.assertTrue(p.camera.set_focus_distance(.1)["focus_limited"])
            saved = p.save_state()
            p.camera.set_focus_distance(1.2)
            self.assertAlmostEqual(p.observe().camera["focus_distance"], 1.2, places=5)
            p.restore_state(saved)
            limited = p.observe().camera
            self.assertTrue(limited["focus_limited"])
            self.assertIsNone(limited["focus_distance"])
            self.assertEqual(limited["focus_mode"], "MF")
            self.assertEqual(limited["focal_length_mm"], 85.)

    def test_phone_composition(self):
        from physbooth.viewfinder import readout_labels
        kit = Equipment(camera=dict(body="apple_iphone_11", initial=dict(focal_length_mm=3.4)))
        with PhysBooth(equipment=kit, task="composition_only", width=256, samples=2,
                       preview_preset="draft", simulation={"noise":False, "handheld_blur":False}) as env:
            first = env.reset()
            self.assertAlmostEqual(first.camera["f_stop"], 2.04, places=5)
            self.assertAlmostEqual(first.camera["equivalent_focal_length_mm"], 20.8, places=4)
            handle = env.save_state()
            for f, aperture in [(2.125, 2.4), (4.25, 1.8)]:
                env.camera.zoom(f)
                frame = env.observe()
                self.assertAlmostEqual(frame.camera["f_stop"], aperture, places=5)
                self.assertAlmostEqual(frame.camera["focal_length_mm"], f)
                self.assertIn("×", readout_labels(frame.camera)["lens"])
            env.restore_state(handle)
            self.assertAlmostEqual(env.observe().camera["f_stop"], 2.04, places=5)

    def test_phone_locked_and_manual(self):
        with PhysBooth(equipment="smartphone", width=160, samples=1, preview_preset="draft",
                       simulation={"noise":False, "handheld_blur":False}) as env:
            initial = env.reset()
            self.assertAlmostEqual(initial.camera["focal_length_mm"], 4.25)
            cam = env.camera
            cam.set_ae_lock(True)
            cam.zoom(2.125)
            wide = env.observe().camera
            self.assertTrue(wide["ael_active"])
            expected = min(.25, initial.camera["shutter_seconds"] * (2.4 / 1.8)**2)
            self.assertAlmostEqual(wide["shutter_seconds"], expected, places=6)
            cam.set_mode("M")
            cam.set_shutter_speed("1/125")
            cam.zoom(4.25)
            manual = env.observe().camera
            self.assertAlmostEqual(manual["f_stop"], 1.8, places=5)
            self.assertAlmostEqual(manual["shutter_seconds"], 1 / 125)

    def test_metering_independent_of_isp(self):
        def readings(enabled):
            with PhysBooth(width=192, samples=2, preview_preset="draft", seed=17,
                    simulation=dict(isp=enabled, noise=False, handheld_blur=False),
                    equipment=Equipment(lens="prime_50_f14", camera=dict(initial=dict(aperture=1.4)))) as env:
                auto = env.reset().camera
                spot = env.camera.meter_uv((.92, .13), adjust_exposure=False)["ev100"]
                env.camera.set_flash(enabled=True, ttl_enabled=True)
                flash = env.observe().camera["flash_metering"]
                return auto["shutter_seconds"], spot, flash
        on, off = readings(True), readings(False)
        for a, b in zip(on[:2], off[:2]):
            self.assertAlmostEqual(a, b, places=5)
        self.assertEqual(on[2], off[2])

    def test_studio(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "run"
            with PhysBooth(width=192, threads=4, samples=2, final_samples=2,
                    preview_preset="draft", final_preset="draft",
                    simulation={"noise": False, "handheld_blur": False},
                    equipment=Equipment(lens="standard_24_70_f28", filters="all")) as env:
                env.attach(Recorder(src, images="all"))
                first = env.reset()
                self.assertEqual(first.camera["nd_stops"], 0)
                self.assertIsNone(first.camera["diffusion_filter"])
                cam = env.camera
                cam.set_iso(1600)
                def spot(uv):
                    return cam.meter_uv(uv, adjust_exposure=False)["ev100"]
                e = spot((.5, .5))
                cam.set_nd_filter(2)
                self.assertAlmostEqual(spot((.5, .5)), e - 2, places=3)
                cam.set_diffusion_filter("black_mist", "1/4")
                handle = env.save_state()
                cam.set_nd_filter(0)
                cam.set_diffusion_filter("off")
                env.restore_state(handle)
                cam.set_flash(enabled=True, ttl_enabled=True)
                obs = env.shoot()
                self.assertTrue(obs.camera["flash_metering"]["ttl_applied"])
                self.assertEqual(obs.camera["diffusion_filter"]["strength"], "1/4")
                self.assertEqual(obs.camera["nd_stops"], 2)
                self.assertEqual(obs.camera["lens_profile"], "standard_24_70_f28")
                cam.set_diffusion_filter("white_mist", "1/8")
                self.assertTrue(math.isfinite(spot((1., 0.))))
            with patch("physbooth._lens_shading.LSC_FRACTION", .5):
                with self.assertRaisesRegex(ValueError, "Lens shading calibration mismatch"):
                    replay(src, Path(d) / "mismatch")
            with patch("physbooth._lens_psf.MODEL", "other_fit"):
                with self.assertRaisesRegex(ValueError, "Lens PSF calibration mismatch"):
                    replay(src, Path(d) / "psf-mismatch")
            report = replay(src, Path(d) / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])
