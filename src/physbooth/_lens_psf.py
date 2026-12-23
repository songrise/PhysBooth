"""Measurement-informed, spatially varying core PSF for Sony FE, RX100 VII, Canon RF and Fujinon GF proxies.

Sources (MTF50 vs aperture, same generation as the lens shading manifest)
-----------------------------------------------------------------------
* ultrawide_16_35_f28 — Sony FE 16-35 mm f/2.8 GM II, LensTip.
  https://www.lenstip.com/654.4-Lens_review-Sony_FE_16-35_mm_f_2.8_GM_II_Image_resolution.html
* standard_24_70_f28 — Sony FE 24-70 mm f/2.8 GM II, OpticalLimits.
  https://opticallimits.com/sony/sony-fe-24-70mm-f-2-8-gm-ii/
* telephoto_70_200_f28 — Sony FE 70-200 mm f/2.8 GM OSS II, LensTip.
  https://www.lenstip.com/617.4-Lens_review-Sony_FE_70-200_mm_f_2.8_GM_OSS_II_Image_resolution.html
* prime_24_f14 — Sony FE 24 mm f/1.4 GM, OpticalLimits.
  https://opticallimits.com/sony/sony-fe-full-format/sony-fe-24mm-f-1-4-gm-sel24f14gm-review/
* prime_35_f18 — Sony FE 35 mm f/1.8, LensTip.
  https://www.lenstip.com/593.4-Lens_review-Sony_FE_35_mm_f_1.8_Image_resolution.html
* prime_50_f14 — Sony FE 50 mm f/1.4 GM, LensTip.
  https://www.lenstip.com/645.4-Lens_review-Sony_FE_50_mm_f_1.4_GM_Image_resolution.html
* prime_85_f14 — Sony FE 85 mm f/1.4 GM II, LensTip.
  https://www.lenstip.com/674.4-Lens_review-Sony_FE_85_mm_f_1.4_GM_II_Image_resolution.html
* prime_135_f18 — Sony FE 135 mm f/1.8 GM, LensTip.
  https://www.lenstip.com/635.4-Lens_review-Sony_FE_135_mm_f_1.8_GM_Image_resolution.html

Sony RX100 VII, Photo Review Imatest resolution vs aperture and focal
length. Approximate readings in LW/PH (rounded to 10), used as MTF50
proxies on the 3648-row grid. Assume edge at 0.8 of the half-diagonal.
Processing may include sharpening. None also marks unavailable apertures.
https://www.photoreview.com.au/reviews/compact-fixed-lens-cameras/sony-cyber-shot-rx100-vii-dscrx100m7/
https://www.photoreview.com.au/wp-content/uploads/2019/10/RX100VII_Res-vs-FL_graph.jpg

Fujinon GF measurements, referenced to 32.9 mm picture height.
* gf_23_f4, gf_80_f17 and gf_110_f2 use Jim Kasson's GFX 100S
  white-balanced raw MTF50 charts (cycles per picture height), rounded
  to about 5 cy/PH. Approximate the right-side measurement at 0.8 of
  half-diagonal. Hold its value to the corner. Average the two edge
  orientations in frequency for the common isotropic core.
  https://blog.kasson.com/the-last-word/off-axis-testing-of-the-fuji-23-4-gf-on-the-gfx-100s/
  https://blog.kasson.com/gfx-50s/off-axis-testing-of-the-fuji-80-gf-on-the-gfx-100s-2/
  https://blog.kasson.com/gfx-50s/off-axis-testing-of-the-fuji-110-2-gf-on-the-gfx-100s/
* gf_55_f17 uses Photo Review's GFX 100 II Imatest resolution graph
  (LW/PH, approximate MTF50 proxy, rounded to 10 LW/PH). Use its reduced
  6192-row grid, exclude points above sampling limits, and assume field
  radii 0, 0.5, 0.8. Downsampling and sharpening remain confounders.
  https://www.photoreview.com.au/reviews/medium_format/fujinon-gf-55mm-f-1-7-r-wr-lens/
  https://www.photoreview.com.au/tips/buying/understanding-our-camera-test-procedures/

Canon RF, OpticalLimits full-frame MTF50 charts (LW/PH). Assume a 24 mm
image height with EOS R sampling (4480 rows) for the 30 MP charts and
EOS R5 sampling (5464 rows) for the 45 MP 28–70 chart. Test sampling
is independent of the body and render resolution used by the SDK.
* rf_15_35_f28 — https://opticallimits.com/canon/canon-rf-15-35mm-f-2-8-usm-l-is-review-30mp/
* rf_24_70_f28 — https://opticallimits.com/canon/canon-rf-24-70mm-f-2-8-usm-l-is-review-30mp/
* rf_70_200_f28 — https://opticallimits.com/canon/canon-rf/canon-rf-70-200mm-f-2-8-usm-l-is-review-30mp/
* rf_50_f12 — https://opticallimits.com/canon/canon-rf/canon-rf-50mm-f-1-2-usm-l-review/
* rf_85_f12 — https://opticallimits.com/canon/canon-rf-85mm-f-1-2-usm-l-review-30mp/
* rf_28_70_f2 — https://opticallimits.com/canon/canon-rf/canon-rf-28-70mm-f-2-usm-l/

LensTip points are digitized from plotted markers (~0.2 lp/mm per pixel).
Use stated numbers where reported. None denotes a fully obscured marker.
Rows are center, APS-C edge, full-frame edge. OpticalLimits rows are center,
near center, border and extreme in LW/PH, transcribed from the chart tables.
The respective field radii are assumptions. Do not enforce monotonic falloff.

LensTip uses Sony A7R II/III RAW. OpticalLimits documents 42 MP for the 24 mm.
Assume the same 42 MP format for its 24–70 mm chart (body unconfirmed).
Approximate the pixel aperture by a full-pitch box of height 24 mm / 5304 for Sony.
Sensor dimensions https://www.sony.com/electronics/support/e-mount-body/ilce-7rm2/specifications
This removes only the modeled sampling aperture. Processing, focus, test
distance and sensor-stack effects may remain. The data do not identify phase,
coma, directional MTF or scatter. Only the achromatic Gaussian core is fitted.
"""

from functools import lru_cache
from math import log, log2, pi, sin
from typing import NamedTuple

from . import _lens_tca


IDEAL_MODEL = "ideal_projection_v1"
MODEL = "field_mtf50_v1"
# Sigma as a fraction of frame width, then share of each lens's scatter budget.
SCATTER_WINGS = ((.0015, .55), (.0075, .30), (.025, .15))
HEIGHT_MM = 24.
PITCH_MM = HEIGHT_MM / 5304
DIFFRACTION_UM = 1.028 * .55 / 2.355  # Airy central FWHM to Gaussian sigma per f-stop


class Calibration(NamedTuple):
    unit: str
    radii: tuple
    apertures: tuple
    # (focal length, rows of MTF50 measurements ordered by radius)
    samples: tuple
    # Optional original edge observations (radial, tangential) in cy/PH.
    directional_samples: tuple = ()
    test_height_px: int = 5304
    test_height_mm: float = HEIGHT_MM

    @property
    def pitch_mm(self):
        return self.test_height_mm / self.test_height_px

    def fit(self, aperture, value):
        return fit_sample(self.unit, aperture, value, pitch_mm=self.pitch_mm,
                          height_mm=self.test_height_mm)


LT = ("lp/mm", (0., .65, 1.))
OL = ("LW/PH", (0., .35, .75, 1.))
ZOOM = (2.8, 4, 5.6, 8, 11, 16, 22)
FAST = (1.4, 2, 2.8, 4, 5.6, 8, 11, 16)
F18 = (1.8, 2, 2.8, 4, 5.6, 8, 11, 16, 22)


def _gf_raw(focal, apertures, center, radial, tangential):
    # Two line widths per cycle. The edge mean in LW/PH is the sum in cy/PH.
    center_lw = tuple(2 * c for c in center)
    edge_lw = tuple(r + t for r, t in zip(radial, tangential, strict=True))
    return Calibration("LW/PH", (0., .8), apertures, ((focal, (center_lw, edge_lw)),),
                       directional_samples=(radial, tangential),
                       test_height_px=8736, test_height_mm=32.9)


CALIBRATIONS = {
    "rx100_9_72": Calibration("LW/PH", (0., .8), (2.8, 3.2, 3.5, 4, 4.5, 5, 5.6, 8, 11), (
        (9, ((2780, 2820, 2760, 2680, 2530, 2490, 2360, 2310, 1960),
             (2570, 2610, 2460, 2410, 2360, 2340, 2320, 2240, 1910))),
        (13, ((None, None, 2660, 2650, 2610, 2580, 2530, 2450, 2010),
              (None, None, 2470, 2500, 2470, 2400, 2390, 2370, 1970))),
        (18.6, ((None, None, None, 2630, 2640, 2610, 2600, 2560, 2020),
                (None, None, None, 2300, 2460, 2490, 2570, 2510, 2000))),
        (37.4, ((None, None, None, 2580, 2610, 2580, 2560, 2490, 2040),
                (None, None, None, 2350, 2400, 2440, 2450, 2360, 1980))),
        (72, ((None, None, None, None, 2500, 2520, 2560, 2440, 2010),
              (None, None, None, None, 2240, 2300, 2360, 2370, 1950))),
    ), test_height_px=3648, test_height_mm=8.8),
    "gf_23_f4": _gf_raw(23, (4, 5.6, 8, 11),
                         (1955, 2340, 2185, 1830),
                         (1685, 2110, 2025, 1720),
                         (1290, 1435, 1365, 1250)),
    "gf_55_f17": Calibration("LW/PH", (0., .5, .8),
        (1.7, 2, 2.2, 2.5, 2.8, 3.2, 3.6, 4, 4.5, 5, 5.6, 8, 11, 16, 22), (
        (55, (
            (6150, 6370, 6650, 6560, 6520, 6280, 6250, 6240, 6150, 6120, 6000, 5900, 5720, 5470, 4900),
            (4450, 4770, 4810, 4800, 4790, 4780, 4740, 4660, 4610, 4530, 4500, 4410, 4340, 4130, 3860),
            (3730, 3900, 4270, 4270, 4320, 4330, 4360, 4390, 4380, 4370, 4290, 4230, 4200, 4010, 3720),
        )),
    ), test_height_px=6192, test_height_mm=32.9),
    "gf_80_f17": _gf_raw(80, (1.7, 2, 2.8, 4, 5.6, 8, 11),
                          (1515, 1780, 2170, 2320, 2265, 2010, 1660),
                          (895, 1090, 1815, 2095, 2120, 1925, 1615),
                          (1125, 1195, 1495, 1650, 1605, 1485, 1295)),
    "gf_110_f2": _gf_raw(110, (2, 2.8, 4, 5.6, 8, 11),
                          (2210, 2695, 2800, 2540, 2140, 1760),
                          (1075, 1260, 1545, 1755, 1785, 1600),
                          (1185, 1465, 1775, 1940, 1890, 1640)),

    "rf_15_35_f28": Calibration(*OL, ZOOM[:5], (
        (15, (
            (4268, 4249, 4041, 3853, 3587),
            (3619, 3827, 3905, 3780, 3536),
            (3133, 3455, 3647, 3419, 3188),
            (2905, 2973, 3104, 3075, 2939),
        )),
        (18, (
            (4185, 4235, 4215, 3840, 3589),
            (3463, 3668, 3857, 3769, 3546),
            (2852, 3114, 3335, 3392, 3227),
            (2710, 3023, 3317, 3317, 3086),
        )),
        (24, (
            (4019, 4133, 4156, 3853, 3539),
            (3582, 3627, 3764, 3739, 3538),
            (3143, 3295, 3469, 3476, 3310),
            (2814, 2955, 3140, 3301, 3179),
        )),
        (35, (
            (3805, 4125, 4048, 3872, 3550),
            (3123, 3446, 3739, 3641, 3462),
            (2966, 3327, 3596, 3570, 3299),
            (2909, 3242, 3459, 3519, 3276),
        )),
    ), test_height_px=4480),
    "rf_24_70_f28": Calibration(*OL, ZOOM[:5], (
        (24, (
            (4151, 4021, 3882, 3755, 3451),
            (3776, 3840, 3782, 3644, 3409),
            (3190, 3363, 3390, 3354, 3107),
            (2700, 3030, 3283, 3258, 2963),
        )),
        (35, (
            (4077, 4130, 3967, 3768, 3490),
            (3715, 3939, 3901, 3724, 3473),
            (3310, 3453, 3519, 3452, 3192),
            (2499, 2770, 3054, 3152, 3066),
        )),
        (50, (
            (3836, 4083, 3994, 3810, 3511),
            (3614, 3956, 3909, 3737, 3464),
            (3104, 3337, 3487, 3449, 3219),
            (3018, 3194, 3358, 3260, 3097),
        )),
        (70, (
            (3746, 4078, 3963, 3816, 3550),
            (3400, 3913, 3891, 3738, 3479),
            (2864, 3174, 3278, 3246, 3093),
            (2505, 2872, 3070, 3065, 2996),
        )),
    ), test_height_px=4480),
    "rf_70_200_f28": Calibration(*OL, ZOOM[:5], (
        (70, (
            (3741, 3994, 3918, 3709, 3526),
            (3612, 3889, 3788, 3654, 3412),
            (3255, 3588, 3637, 3462, 3272),
            (3066, 3349, 3470, 3364, 3188),
        )),
        (135, (
            (3744, 4066, 3964, 3764, 3516),
            (3554, 3847, 3825, 3696, 3465),
            (3417, 3674, 3700, 3616, 3429),
            (3181, 3330, 3439, 3402, 3319),
        )),
        (200, (
            (3764, 4060, 3977, 3760, 3482),
            (3587, 3952, 3927, 3698, 3467),
            (3447, 3735, 3856, 3645, 3419),
            (3278, 3489, 3592, 3491, 3325),
        )),
    ), test_height_px=4480),
    "rf_50_f12": Calibration(*OL, (1.2, 1.6, 2, 2.8, 4, 5.6, 8), (
        (50, (
            (3877, 3979, 4064, 4019, 3965, 3823, 3635),
            (3756, 3855, 3908, 3858, 3814, 3775, 3592),
            (3215, 3271, 3617, 3689, 3717, 3710, 3557),
            (3074, 3112, 3232, 3510, 3571, 3599, 3502),
        )),
    ), test_height_px=4480),
    "rf_85_f12": Calibration(*OL, (1.2, 1.6, 2, 2.8, 4, 5.6, 8, 11), (
        (85, (
            (3940, 4107, 4271, 4162, 4080, 3930, 3677, 3415),
            (3901, 4068, 4199, 4105, 4019, 3847, 3640, 3353),
            (3460, 3794, 3999, 4036, 3954, 3829, 3635, 3342),
            (3382, 3537, 3688, 3958, 3913, 3815, 3583, 3297),
        )),
    ), test_height_px=4480),
    "rf_28_70_f2": Calibration(*OL, (2, 2.8, 4, 5.6, 8, 11), (
        (28, (
            (4912, 5167, 5119, 4956, 4707, 4367),
            (4637, 4937, 4992, 4909, 4683, 4360),
            (4262, 4529, 4536, 4453, 4350, 4154),
            (3751, 4197, 4253, 4249, 4245, 3975),
        )),
        (40, (
            (5119, 5350, 5192, 4956, 4665, 4349),
            (4599, 5208, 5135, 4930, 4592, 4347),
            (4277, 4590, 4754, 4724, 4517, 4248),
            (3503, 4018, 4216, 4324, 4360, 4169),
        )),
        (70, (
            (4914, 5130, 5109, 4941, 4676, 4378),
            (4548, 4954, 4870, 4773, 4532, 4279),
            (3620, 3922, 4042, 4036, 3954, 3768),
            (3220, 3567, 3673, 3717, 3616, 3547),
        )),
    ), test_height_px=5464),
    "ultrawide_16_35_f28": Calibration(*LT, ZOOM, (
        (16, (
            (64.4, 68.6, 69.3, 62.2, 52.1, 39, 29.2),
            (59.2, 64.4, 63.7, 58.9, 50, 37.2, 28.5),
            (58.7, 63.3, 61.7, 57.6, 47.2, 35.4, 26.9),
        )),
        (24, (
            (60.1, 68.1, 70.1, 62.8, 52.3, 39.3, 29.6),
            (51.8, 58.5, 62.2, 61.4, 50.2, 38.3, None),
            (50, 48.9, 53, 55.5, 48, 35.6, 27.1),
        )),
        (35, (
            (66.5, 68.5, 68.8, 62.4, 51.4, 39.5, 29.9),
            (55.9, 56.6, 61, 58.7, 49.6, 37.9, 29.4),
            (48.6, 50.2, 55, 54.8, 47.2, 36.9, 28.3),
        )),
    )),
    "standard_24_70_f28": Calibration(*OL, ZOOM[:5], (
        (24, (
            (5021, 4963, 4861, 4580, 4090),
            (4260, 4357, 4454, 4294, 3937),
            (3815, 3988, 4030, 3843, 3540),
            (3707, 3839, 3895, 3793, 3406),
        )),
        (40, (
            (4894, 5162, 5087, 4601, 4069),
            (4576, 4894, 4825, 4425, 3975),
            (3892, 4201, 4307, 4096, 3776),
            (3568, 3884, 4098, 3921, 3614),
        )),
        (70, (
            (4673, 4943, 4958, 4623, 4123),
            (4292, 4830, 4831, 4517, 3980),
            (3603, 3906, 3907, 3764, 3511),
            (3226, 3454, 3604, 3590, 3406),
        )),
    )),
    "telephoto_70_200_f28": Calibration(*LT, ZOOM, (
        (70, (
            (68, 76.4, 74.1, 64.4, 52.2, 40.2, 30.2),
            (60.2, 61.4, 64.6, 60.8, 50.5, 38.7, 29.6),
            (52, 50.9, 53.8, 54.5, 46.1, 38.5, 28.5),
        )),
        (135, (
            (71.6, 81, None, 66.7, 53.9, 40.4, None),
            (64.6, 75.8, 73.9, 65, 52.8, 40.1, 29.8),
            (57.7, 66.5, 67.4, 60.8, 50.9, 39.1, 29.2),
        )),
        (200, (
            (77.7, 79.2, 75.4, 64.6, 53.8, 39.9, 30),
            (69.5, 70.3, 66.3, 59.5, 50.1, 38.3, 29.2),
            (59.8, 60.6, 59.3, 54.1, 46.3, 37.2, 28.1),
        )),
    )),
    "prime_24_f14": Calibration(*OL, FAST[:7], (
        (24, (
            (4713, 5302, 5300, 5274, 5241, 4921, 4187),
            (3826, 4183, 4430, 4599, 4667, 4454, 4039),
            (3102, 3630, 4073, 4045, 3960, 3748, 3454),
            (2788, 3396, 3861, 3925, 3816, 3597, 3202),
        )),
    )),
    "prime_35_f18": Calibration(*LT, F18, (
        (35, (
            (47.4, 50.8, 66.4, 71.4, 71.1, 62.5, 52.6, 41.1, 30.8),
            (42.5, 44.1, 49.2, 54.2, 57.8, 56.9, 48.4, 38.7, 29.4),
            (37.5, 40.7, 47.7, 49.7, 51.3, 50.2, 43.8, 36.4, 27.8),
        )),
    )),
    "prime_50_f14": Calibration(*LT, FAST, (
        (50, (
            (75.7, 88.6, 90.9, 85.9, 77.6, 65.4, 51.9, 39.9),
            (68.4, 69.3, 79.5, 78, 74, 63.7, 51.7, 39.1),
            (59.2, 57.9, 61.8, 64.3, 66, 59.6, 48.5, 37.2),
        )),
    )),
    "prime_85_f14": Calibration(*LT, FAST, (
        (85, (
            (70.7, 79.8, 85.8, 84.3, 76.7, 64.6, 51.7, 38.8),
            (64.4, 65.7, 71.8, 75.4, 72.6, 62.5, 50.8, 38.8),
            (65, 66.9, 68.8, 67.6, 65, 61.2, 49.4, 37.3),
        )),
    )),
    "prime_135_f18": Calibration(*LT, F18, (
        (135, (
            (62.4, 64.9, 76.7, 80.6, 74.5, 64.7, 52.4, 40.6, 30.6),
            (47.1, 47.6, 52.2, 56.3, 59.8, 58.4, 50, 39.2, 30.2),
            (38.2, 39.2, 43.7, 48, 53.3, 53.1, 47.6, 38.2, 29.2),
        )),
    )),
}


def calibration_signature(profile):
    if profile == "oracle":
        return (IDEAL_MODEL,)
    effects = (SCATTER_WINGS, _lens_tca.MODEL, _lens_tca.REFERENCE, _lens_tca.ANCHORS)
    if profile not in CALIBRATIONS:
        return "gaussian_mixture_v1", DIFFRACTION_UM, effects
    table = CALIBRATIONS[profile]
    data = (table.unit, table.radii, table.apertures, table.samples, table.directional_samples)
    return MODEL, table.test_height_mm, table.pitch_mm, DIFFRACTION_UM, data, effects


def fit_sample(unit, aperture, value, *, pitch_mm=PITCH_MM, height_mm=HEIGHT_MM):
    """Return residual variance in µm² and a reproducible exclusion reason.

    H_system(nu) = sinc(pitch * nu) * exp(-2 pi² sigma² nu²).
    Remove the pixel aperture at the observed half-contrast frequency, then
    subtract the diffraction variance once. Unusable points are interpolated
    in residual variance, never treated as zero-width measured PSFs.
    """
    if value is None:
        return None, "occluded_marker"
    nu = value if unit == "lp/mm" else value / (2 * height_mm)
    if not 0 < nu < .5 / pitch_mm:
        return None, "sampling_limit"
    x = pi * pitch_mm * nu
    total = log(2 * sin(x) / x) / (2 * (pi * nu / 1000)**2)
    residual = total - (DIFFRACTION_UM * aperture)**2
    if residual < 0:
        return None, "below_diffraction_variance"
    return residual, "fit"


@lru_cache(maxsize=None)
def _curves(table):
    """Keep only defensible aperture anchors at each focal length and radius."""
    def curve(row):
        points = []
        for n, value in zip(table.apertures, row, strict=True):
            variance, _ = table.fit(n, value)
            if variance is not None:
                points.append((log2(n), variance))
        if not points:
            raise ValueError("No usable MTF50 anchors for field position")
        return tuple(points)
    return tuple((mm, tuple(curve(row) for row in rows)) for mm, rows in table.samples)


def _linear(points, x):
    x0, y0 = points[0]
    if x <= x0:
        return y0
    for x1, y1 in points[1:]:
        if x <= x1:
            return y0 + (y1 - y0) * ((x - x0) / (x1 - x0))
        x0, y0 = x1, y1
    return y0


def field_variances(profile, focal_mm, aperture):
    """Total optical variance in µm² at each field anchor for one exposure.

    Interpolate in log f-number, then linear mm. Hold the nearest residual
    outside coverage, but evaluate diffraction at the actual aperture.
    """
    table = CALIBRATIONS[profile]
    curves = _curves(table)
    stop = log2(aperture)
    diffraction = (DIFFRACTION_UM * aperture)**2
    return tuple(
        diffraction + _linear(tuple((mm, _linear(rows[i], stop)) for mm, rows in curves), focal_mm)
        for i in range(len(table.radii))
    )
