"""Measurement-informed, spatially varying core PSF for eight Sony FE proxies.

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

LensTip points are digitized from plotted markers (~0.2 lp/mm per pixel).
Use stated numbers where reported. None denotes a fully obscured marker.
Rows are center, APS-C edge, full-frame edge. OpticalLimits rows are center,
near center, border and extreme in LW/PH, transcribed from the chart tables.
The respective field radii are assumptions. Do not enforce monotonic falloff.

LensTip uses Sony A7R II/III RAW. OpticalLimits documents 42 MP for the 24 mm.
Assume the same 42 MP format for its 24–70 mm chart (body unconfirmed).
Approximate the pixel aperture by a full-pitch box of height 24 mm / 5304.
Sensor dimensions https://www.sony.com/electronics/support/e-mount-body/ilce-7rm2/specifications
This removes only the modeled sampling aperture. Processing, focus, test
distance and sensor-stack effects may remain. The data do not identify phase,
coma, directional MTF or scatter. Only the achromatic Gaussian core is fitted.
"""

from functools import lru_cache
from math import log, log2, pi, sin
from typing import NamedTuple


MODEL = "field_mtf50_v1"
HEIGHT_MM = 24.
PITCH_MM = HEIGHT_MM / 5304
DIFFRACTION_UM = 1.028 * .55 / 2.355  # Airy central FWHM to Gaussian sigma per f-stop


class Calibration(NamedTuple):
    unit: str
    radii: tuple
    apertures: tuple
    # (focal length, rows of MTF50 measurements ordered by radius)
    samples: tuple
    # Reserved for measurements that separate radial and tangential response.
    directional_samples: tuple = ()


LT = ("lp/mm", (0., .65, 1.))
OL = ("LW/PH", (0., .35, .75, 1.))
ZOOM = (2.8, 4, 5.6, 8, 11, 16, 22)
FAST = (1.4, 2, 2.8, 4, 5.6, 8, 11, 16)
F18 = (1.8, 2, 2.8, 4, 5.6, 8, 11, 16, 22)


CALIBRATIONS = {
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
    if profile not in CALIBRATIONS:
        return "gaussian_mixture_v1", DIFFRACTION_UM
    return MODEL, HEIGHT_MM, PITCH_MM, DIFFRACTION_UM, CALIBRATIONS[profile]


def fit_sample(unit, aperture, value):
    """Return residual variance in µm² and a reproducible exclusion reason.

    H_system(nu) = sinc(pitch * nu) * exp(-2 pi² sigma² nu²).
    Remove the pixel aperture at the observed half-contrast frequency, then
    subtract the diffraction variance once. Unusable points are interpolated
    in residual variance, never treated as zero-width measured PSFs.
    """
    if value is None:
        return None, "occluded_marker"
    nu = value if unit == "lp/mm" else value / (2 * HEIGHT_MM)
    if not 0 < nu < .5 / PITCH_MM:
        return None, "sampling_limit"
    x = pi * PITCH_MM * nu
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
            variance, _ = fit_sample(table.unit, n, value)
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
