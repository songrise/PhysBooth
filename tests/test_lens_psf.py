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

    def test_flux_and_tiles(self):
        cfg = Equipment(lens="prime_35_f18").resolve("sony_a7")["settings"]
        state = dict(f_stop=1.8, focal_length_mm=35, focal_length_pixels=11000,
                     optical_center_uv=[.41, .61], pixel_aspect_yx=1.2)
        opt = optics.parameters(cfg, state, 385)
        # Exercise multi-pass diffusion and strong field changes on a small grid.
        opt.update(image_radius_px=189., scatter_fraction=0., corner_loss_ev=0.)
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
