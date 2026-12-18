"""PhysBooth lens shading manifest and calibration sources.

Each row is (physical focal length in mm, ((f-number, corner loss in EV), ...)).
For interchangeable lenses the reference corner is at the full-frame half
diagonal. Positive EV values denote loss. Published full-frame measurements
serve as proxies for the SDK lens classes. Test protocols differ (including
JPEG examples on LensTip), so these are not uniform uncorrected RAW scans.
Only the sampled corner losses are sourced. The radial shape, interpolation,
endpoint holds and 80% compensation in EV are simulator choices.

Sources by lens profile
-----------------------
* ultrawide_16_35_f28 — LensTip, Sony FE 16–35 mm f/2.8 GM II,
  full frame, 16/24/35 mm, from f/2.8.
  https://www.lenstip.com/654.8-Lens_review-Sony_FE_16-35_mm_f_2.8_GM_II_Vignetting.html
* standard_24_70_f28 — OpticalLimits, Sony FE 24–70 mm f/2.8 GM II,
  full-frame RAW, 24/40/70 mm, f/2.8–8. Values from the chart before correction.
  https://opticallimits.com/sony/sony-fe-24-70mm-f-2-8-gm-ii/
  https://opticallimits.com/images/8Reviews/lenses/sony_2470_28_mk2/vignetting_raw.png
* telephoto_70_200_f28 — LensTip, Sony FE 70–200 mm f/2.8 GM OSS II,
  full frame, 70/135/200 mm, f/2.8–8.
  https://www.lenstip.com/617.8-Lens_review-__Vignetting.html
* prime_24_f14 — phillipreeve.net, Sony FE 24 mm f/1.4 GM,
  full-frame light falloff, f/1.4–16.
  https://phillipreeve.net/blog/review-sony-fe-24mm-1-4-gm/
* prime_35_f18 — LensTip, Sony FE 35 mm f/1.8, full frame, f/1.8–16.
  https://www.lenstip.com/593.8-Lens_review-Sony_FE_35_mm_f_1.8_Vignetting.html
* prime_50_f14 — LensTip, Sony FE 50 mm f/1.4 GM, full frame, f/1.4–8.
  https://www.lenstip.com/645.8-Lens_review-__Vignetting.html
* prime_85_f14 — LensTip, Sony FE 85 mm f/1.4 GM II, full frame, f/1.4–16.
  https://www.lenstip.com/674.8-Lens_review-Sony_FE_85_mm_f_1.4_GM_II_Vignetting.html
* prime_135_f18 — LensTip, Sony FE 135 mm f/1.8 GM, full frame, f/1.8–5.6.
  https://www.lenstip.com/635.8-Lens_review-Sony_FE_135_mm_f_1.8_GM_Vignetting.html
* macro_100_f28 — LensTip, Panasonic Lumix S 100 mm f/2.8 Macro,
  full frame, f/2.8–11. No focus-distance dependence is inferred.
  https://www.lenstip.com/732.8-Lens_review-Panasonic_Lumix_S_100_mm_f_2.8_Macro_Vignetting.html
* generic_zoom — synthetic wide, normal and telephoto estimates. No measured
  lens spans this virtual 10–200 mm f/1.4 range.
* phone_dual_zoom — synthetic corner losses at the two coupled focal length
  and aperture endpoints, referenced to the smartphone sensor diagonal.
  Neither synthetic profile represents measured hardware.
"""

from math import log2
from typing import NamedTuple


MODEL = "radial_ev_v2"
LSC_FRACTION = 0.8


def _interpolate(points, value, *, logarithmic=False):
    """Hold endpoints outside the measured range. Use log2 for f-numbers."""
    x0, y0 = points[0]
    if value <= x0:
        return y0
    for x1, y1 in points[1:]:
        if value <= x1:
            if logarithmic:
                t = log2(value / x0) / log2(x1 / x0)
            else:
                t = (value - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
        x0, y0 = x1, y1
    return y0


class Shading(NamedTuple):
    """Immutable lens calibration. See the module docstring for source URLs."""
    rows: tuple[tuple[float, tuple[tuple[float, float], ...]], ...]
    source: str = "published_full_frame"

    def loss_ev(self, focal_mm, f_number):
        # Different focal lengths may have different measured aperture grids.
        curve = tuple((mm, _interpolate(row, f_number, logarithmic=True))
                      for mm, row in self.rows)
        return _interpolate(curve, focal_mm)

    @property
    def wide_open_endpoints(self):
        return [self.rows[i][1][0][1] for i in (0, -1)]


CALIBRATIONS = {
    "generic_zoom": Shading((
        (10, ((1.4, 3.0), (2.8, 2.4), (4, 1.8), (8, 1.2))),
        (50, ((1.4, 2.4), (2.8, 1.4), (4, 1.0), (8, .65))),
        (200, ((1.4, 1.6), (2.8, 1.1), (4, .6), (8, .25))),
    ), "estimated"),
    "phone_dual_zoom": Shading((
        (2.125, ((2.4, 2.0),)),
        (4.25, ((1.8, 1.2),)),
    ), "estimated"),
    "ultrawide_16_35_f28": Shading((
        (16, ((2.8, 3.47), (4, 2.40), (5.6, 1.77), (8, 1.50), (11, 1.40))),
        (24, ((2.8, 1.54), (4, 1.30), (5.6, 1.07), (8, .94))),
        (35, ((2.8, 1.27), (4, .88), (5.6, .73))),
    )),
    "standard_24_70_f28": Shading((
        (24, ((2.8, 2.39), (4, 1.53), (5.6, 1.00), (8, .80))),
        (40, ((2.8, 1.68), (4, 1.00), (5.6, .62), (8, .47))),
        (70, ((2.8, 1.75), (4, .98), (5.6, .46), (8, .28))),
    )),
    "telephoto_70_200_f28": Shading((
        (70, ((2.8, 1.68), (4, .77), (5.6, .42), (8, .23))),
        (135, ((2.8, 1.56), (4, .66), (5.6, .33), (8, .15))),
        (200, ((2.8, 1.76), (4, .88), (5.6, .49), (8, .24))),
    )),
    "prime_24_f14": Shading((
        (24, ((1.4, 2.8), (2, 2.1), (2.8, 1.9), (4, 1.8), (16, 1.8))),
    )),
    "prime_35_f18": Shading((
        (35, ((1.8, 3.17), (2, 3.11), (2.8, 2.98), (4, 2.76),
              (5.6, 2.54), (8, 2.37), (11, 2.14), (16, 1.95))),
    )),
    "prime_50_f14": Shading((
        (50, ((1.4, 2.89), (2, 1.84), (2.8, 1.42), (4, 1.11), (5.6, .87), (8, .72))),
    )),
    "prime_85_f14": Shading((
        (85, ((1.4, 2.07), (2, 1.26), (2.8, 1.12), (4, .94),
              (5.6, .73), (8, .52), (11, .33), (16, .21))),
    )),
    "prime_135_f18": Shading((
        (135, ((1.8, 1.56), (2, 1.27), (2.8, .56), (4, .34), (5.6, .24))),
    )),
    "macro_100_f28": Shading((
        (100, ((2.8, 1.52), (4, .76), (5.6, .50), (8, .33), (11, .31))),
    )),
}


def calibration_signature(profile):
    """Replay depends only on the selected profile and the shared shading policy."""
    return MODEL, CALIBRATIONS[profile].rows, LSC_FRACTION
