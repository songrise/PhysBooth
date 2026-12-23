"""Lateral chromatic aberration relative to green, before CFA sampling.

Reference data adapted from Lensfun contributors, CC BY-SA 3.0.
https://github.com/lensfun/lensfun/blob/master/data/db/mil-sony.xml
https://creativecommons.org/licenses/by-sa/3.0/
FE 24-70mm f/2.8 GM II, poly3. Average duplicate entries at 24 and 70 mm.
Store (v - 1, c, b) in parts per million for red, then blue.
"""
import math


REFERENCE = "standard_24_70_f28"
MODEL = "radial_poly3_v1"
FULL_DIAGONAL = math.hypot(36., 24.)
CORNER = FULL_DIAGONAL / 24.  # Lensfun radius units are half the short side.
# The table alone retains its source data license (see NOTICE).
ANCHORS = (
    (24., (642.9, -596.6, 252.4, -201.85, 497.8, -169.2)),
    (34., (244.1, 0., 0., -203.3, 186.8, -94.)),
    (35., (194.6, 73.3, -25.8, -45.7, -167.4, 50.2)),
    (48., (61., 0., 0., -81.6, -100.6, -4.7)),
    (50., (61., 0., 0., -89.2, -72.6, -23.7)),
    (70., (-23.1, 88., -71.45, -244.1, 0., 0.)),
)


def parameters(name, focal, design_diagonal, px_mm):
    """Use the lens design format, even when the body crops the image circle."""
    if name == "oracle":
        return dict(tca_source="ideal", tca_model=None)
    # The two full-frame mount families use nominal 36 x 24 mm dimensions.
    scale = FULL_DIAGONAL / design_diagonal
    mm = min(ANCHORS[-1][0], max(ANCHORS[0][0], focal * scale))
    left, first = ANCHORS[0]
    for right, last in ANCHORS[1:]:
        if mm <= right:
            t = (mm - left) / (right - left)
            terms = [(a + t * (b - a)) * 1e-6 for a, b in zip(first, last)]
            break
        left, first = right, last
    return dict(tca_source="calibrated" if name == REFERENCE else "estimated",
                tca_model=MODEL, tca_reference=REFERENCE, tca_reference_mm=mm,
                tca_radius_px=12. * px_mm / scale,
                tca_coefficients=[terms[:3], terms[3:]])
