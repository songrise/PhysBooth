"""Validate actual discrete impulse responses on a virtual 1 µm grid."""
from collections import Counter
import math
import unittest
from physbooth import Equipment, _lens_psf as psf
from physbooth.optics import LENSES

try:
    import numpy as np
except ImportError:
    np = None
else:
    from physbooth._engine import camera_optics as optics


def impulse_mtf50(profile, focal, aperture, radius):
    """Find the first half-contrast frequency after a modeled test pixel."""
    body = {"RF": "canon_r5", "E": "sony_a7", "G": "fuji_gfx100s_ii", "RX100": "sony_rx100_vii"}[LENSES[profile].mount]
    cfg = Equipment(lens=profile).resolve(body)["settings"]
    pitch = psf.CALIBRATIONS[profile].pitch_mm
    state = dict(f_stop=aperture, focal_length_mm=focal, focal_length_pixels=1000 * focal)
    opt = optics.parameters(cfg, state, 35800)
    # 97x97 ROI around a point on the horizontal meridian, on a virtual
    # oversized sensor. Leave at least 6 sigma to each reflective boundary.
    pos = 48
    image = np.zeros((2*pos+1, 2*pos+1, 1))
    image[pos, pos] = 1.
    offset = round(radius * opt["image_radius_px"])
    origin = (17900 + offset - pos, 11950 - pos)
    kernel = optics._field_core(image, opt, origin, 23900, False)
    line = kernel.sum(axis=(0, 2))
    distance_mm = (np.arange(len(line)) - pos) / 1000
    lo, hi = 0., 200.
    for _ in range(28):
        freq = (lo + hi) / 2
        amp = abs(line @ np.exp(-2j * np.pi * freq * distance_mm))
        if amp * np.sinc(pitch * freq) > .5:
            lo = freq
        else:
            hi = freq
    return (lo + hi) / 2


@unittest.skipIf(np is None, "requires NumPy")
class FieldTests(unittest.TestCase):
    def test_calibrations(self):
        self.assertEqual(set(LENSES) - set(psf.CALIBRATIONS),
                         {"generic_zoom", "phone_dual_zoom", "macro_100_f28", "oracle"})
        coverage = Counter()
        for name, table in psf.CALIBRATIONS.items():
            self.assertEqual((table.samples[0][0], table.samples[-1][0]), LENSES[name].focal_mm)
            self.assertEqual(sorted(set(table.radii)), list(table.radii))
            self.assertEqual(sorted(set(table.apertures)), list(table.apertures))
            for mm, rows in table.samples:
                for r, row in zip(table.radii, rows, strict=True):
                    for n, raw in zip(table.apertures, row, strict=True):
                        _, flag = table.fit(n, raw)
                        coverage[flag] += 1
                        if flag != "fit":
                            continue
                        with self.subTest(name=name, mm=mm, n=n, r=r):
                            measured = raw if table.unit == "lp/mm" else raw / (2 * table.test_height_mm)
                            simulated = impulse_mtf50(name, mm, n, r)
                            self.assertLess(abs(simulated / measured - 1), .05)
        self.assertEqual(coverage, dict(fit=615, occluded_marker=27, below_diffraction_variance=188,
                                        sampling_limit=7))
        self.assertEqual(psf.fit_sample("lp/mm", 1.4, 120)[1], "sampling_limit")
        self.assertEqual(psf.fit_sample("LW/PH", 11, 4187)[1], "below_diffraction_variance")

    def test_gfx_test_chart_and_image_circle(self):
        table = psf.CALIBRATIONS["gf_80_f17"]
        self.assertAlmostEqual(table.pitch_mm, 32.9 / 8736)
        self.assertEqual(table.samples[0][1][1][0], 895 + 1125)
        self.assertAlmostEqual(impulse_mtf50("gf_80_f17", 80, 1.7, 0), 1515 / 32.9, delta=1.)
        self.assertEqual(psf.CALIBRATIONS["gf_55_f17"].test_height_px, 6192)
        cfg = Equipment(camera="fuji_gfx100s_ii", lens="gf_23_f4").resolve("sony_a7")
        params = optics.parameters(cfg["settings"], dict(f_stop=4., focal_length_mm=23.), 4380)
        self.assertAlmostEqual(params["image_radius_px"], math.hypot(2190, 1645))
        self.assertAlmostEqual(params["corner_loss_ev"], 2.129)
        self.assertEqual(params["psf_source"], "measured_mtf50_fit")

    def test_interpolation_and_format(self):
        z = "ultrawide_16_35_f28"
        def residual(mm, n):
            return np.array(psf.field_variances(z, mm, n)) - (psf.DIFFRACTION_UM*n)**2
        midpoint = residual(20, math.sqrt(2.8 * 4))
        np.testing.assert_allclose(midpoint, np.mean([residual(f, n) for f in (16, 24)
                                                    for n in (2.8, 4)], axis=0))
        self.assertTrue(np.all(np.isfinite(residual(24, 22))))
        v = psf.field_variances("prime_85_f14", 85., 1.4)
        self.assertLess(v[2], v[1])  # Measured non-monotonic outer field.
        full, crop = [optics.parameters(Equipment(lens=z).resolve(body)["settings"],
                                        dict(focal_length_mm=16, f_stop=2.8), 960)
                      for body in ("sony_a7", "sony_a6000")]
        for o in (full, crop):
            np.testing.assert_allclose(np.array(o["field_sigma_px"])*o["pixel_pitch_um"],
                                       np.sqrt(psf.field_variances(z, 16, 2.8)))
        self.assertGreater(crop["image_radius_px"], full["image_radius_px"])

    def test_scatter_reflects_at_frame_edges_only(self):
        # Sigma 2 uses three box radii (2, 2, 1). Compare against direct
        # window averages across strip boundaries and on a narrow crop.
        rng = np.random.default_rng(72)
        for shape in ((67, 131, 3), (2, 5, 3)):
            image = rng.random(shape, dtype=np.float32)[::-1]
            image[0, -1] = (32., 4., 1.)
            image.setflags(write=False)
            expected = image
            for radius in (2, 2, 1):
                for axis in (0, 1):
                    pad = [(0, 0)] * 3
                    pad[axis] = (radius, radius)
                    padded = np.pad(expected, pad, mode="symmetric")
                    windows = np.lib.stride_tricks.sliding_window_view(padded, 2*radius+1, axis)
                    expected = windows.mean(axis=-1, dtype=np.float64).astype(image.dtype)
            np.testing.assert_array_equal(optics._blur(image, 2.), expected)

    def test_lens_color_profiles(self):
        from physbooth import _lens_tca as tca
        from physbooth._engine.camera_sensor import PROFILES
        bodies = {"E": "sony_a7", None: "sony_a7", "G": "fuji_gfx100s_ii",
                  "RF": "canon_r5", "integrated": "apple_iphone_11",
                  "RX100": "sony_rx100_vii", "universal": "oracle"}
        for name, spec in LENSES.items():
            body = bodies[spec.mount]
            cfg = Equipment(lens=name).resolve(body)["settings"]
            for focal in spec.focal_mm:
                opt = optics.parameters(cfg, dict(focal_length_mm=focal), 96)
                self.assertEqual(opt["scatter_fraction"], spec.scatter)
                if name == "oracle":
                    self.assertEqual(opt["tca_source"], "ideal")
                    self.assertIsNone(opt["tca_model"])
                    continue
                source = "calibrated" if name == "standard_24_70_f28" else "estimated"
                self.assertEqual(opt["tca_source"], source)
                self.assertEqual(opt["tca_reference"], "standard_24_70_f28")
                sensor = PROFILES[body]
                diagonal = math.hypot(sensor.sensor_width_mm, sensor.sensor_height_mm)
                scale = 1 if spec.mount in ("E", "RF", None) else math.hypot(36, 24)/diagonal
                self.assertAlmostEqual(opt["tca_reference_mm"], min(70., max(24., focal * scale)))
                self.assertAlmostEqual(opt["tca_radius_px"], 12 * 96 / sensor.sensor_width_mm / scale)
        # A crop body changes field coverage but doesn't change a mounted lens.
        for lens, body in [("standard_24_70_f28", "sony_a6000"), ("rf_24_70_f28", "canon_r7")]:
            cfg = Equipment(lens=lens).resolve(body)["settings"]
            opt = optics.parameters(cfg, dict(focal_length_mm=28), 1920)
            self.assertEqual(opt["tca_reference_mm"], 28)
            self.assertGreater(opt["tca_radius_px"], 950)
        # Check the displacement bound used by spot-meter padding.
        for mm, _ in tca.ANCHORS:
            model = tca.parameters(tca.REFERENCE, mm, tca.FULL_DIAGONAL, 1.)
            u = np.linspace(0, tca.CORNER * 1.001, 101)
            for a, b, c in model["tca_coefficients"]:
                self.assertLess(np.max(np.abs(1 / (1 + a + u*(b+c*u)) - 1)), .001)

    def test_lateral_color_registration(self):
        cfg = Equipment(lens="standard_24_70_f28").resolve("sony_a7")["settings"]
        opt = optics.parameters(cfg, dict(focal_length_mm=24), 1921)
        # Absolute position encoded as radiance on a small crop near the corner.
        ramp = np.broadcast_to(np.arange(1810., 1880.)[None, :, None], (72, 70, 3))
        result = optics._lateral_color(ramp, opt, (1810, 30), 1281, False)
        np.testing.assert_array_equal(result[..., 1], ramp[..., 1])
        # Forward-project the sampled point with the independent 24 mm reference.
        r = math.hypot(885, 574) / opt["tca_radius_px"]
        for ch, (a, b, c) in [(0, (1.0006429, -.0005966, .0002524)),
                              (2, (.99979815, .0004978, -.0001692))]:
            u = r * (result[36, 35, ch] - 960) / 885
            self.assertAlmostEqual(u * (a + u*(b+c*u)), r, places=10)
        self.assertFalse(ramp.flags.writeable)

    def test_multiscale_wings(self):
        src = np.zeros((9, 1024, 3))
        src[4, 512] = 1.
        scattered = optics._lens_scatter(src, 1024, .01)
        expected = src * .99
        for radius, weight in ((.0015, .0055), (.0075, .003), (.025, .0015)):
            expected += weight * optics._blur(src, 1024*radius)
        np.testing.assert_allclose(scattered, expected, atol=1e-14)
        np.testing.assert_allclose(scattered.sum((0, 1)), 1., atol=1e-12)
        self.assertGreater(scattered[4, 513, 0], scattered[4, 536, 0])
        self.assertGreater(scattered[4, 536, 0], 0.)

    def test_flux_and_tiles(self):
        cfg = Equipment(lens="prime_35_f18").resolve("sony_a7")["settings"]
        state = dict(f_stop=1.8, focal_length_mm=35, focal_length_pixels=11000,
                     optical_center_uv=[.41, .61], pixel_aspect_yx=1.2)
        opt = optics.parameters(cfg, state, 385)
        # Exercise multi-pass diffusion and strong field changes on a small grid.
        # Test reciprocity of the diffusion core in isolation. A radial
        # coordinate warp is directional and has a non-unit Jacobian.
        opt.update(image_radius_px=189., scatter_fraction=0., corner_loss_ev=0., tca_model=None)
        rng = np.random.default_rng(11)
        x, y = rng.random((2, 297, 385, 3))
        def blur(a):
            return optics.apply(a, opt)
        z = blur(x)
        self.assertGreaterEqual(z.min(), 0.)
        np.testing.assert_allclose(z.sum((0, 1)), x.sum((0, 1)), rtol=1e-12)
        np.testing.assert_array_equal(blur(np.ones_like(x)), 1.)
        self.assertAlmostEqual(np.sum(z*y) / np.sum(x*blur(y)), 1., places=12)
        np.testing.assert_allclose(optics.apply(x[::-1], opt, bottom_up=True), z[::-1], atol=1e-12)
        margin = optics.support_radius(opt)
        crop = optics.apply(x[90:200, 40:260], opt, origin=(40, 90), frame_height=len(x))
        interior = np.s_[margin:-margin, margin:-margin]
        np.testing.assert_allclose(crop[interior], z[90:200, 40:260][interior], atol=1e-12)
