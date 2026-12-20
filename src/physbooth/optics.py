"""Lens specifications and filter inventory, shared by the SDK and Blender.

See physbooth._lens_shading for falloff and physbooth._lens_psf for the
measured MTF50 tables, test-body assumptions and sources.
"""
from copy import deepcopy
from typing import NamedTuple

from . import _lens_psf
from ._lens_shading import CALIBRATIONS

BODY_MOUNTS = {"sony_a7": "E", "sony_a6000": "E", "apple_iphone_11": "integrated",
               "canon_r5": "RF", "canon_r7": "RF", "fuji_gfx100s_ii": "G",
               "sony_rx100_vii": "RX100", "oracle": "universal"}
RX_LENS = "rx100_9_72"
PHONE_LENS = "phone_dual_zoom"
DEFAULT_LENSES = {"RX100": RX_LENS, "integrated": PHONE_LENS, "E": "generic_zoom",
                  "RF": "rf_24_70_f28", "G": "gf_55_f17", "universal": "oracle"}
MIST = ("black_mist", "white_mist")
STRENGTHS = ("1/8", "1/4", "1/2", "1")
FILTERS = ("nd", *MIST)


class _Lens(NamedTuple):
    """Native lens limits with illustrative scatter. None denotes a virtual mount."""
    focal_mm: tuple[float, float]
    f_numbers: tuple[float, float]
    blades: int
    sigma_um: float
    scatter: float
    min_focus_m: float
    mount: str | None = "E"
    tele_focus_m: float | None = None


LENSES = {
    # Ideal geometric projection. Finite simulation bounds, in mm and metres.
    # A zero blade count is the round Cycles aperture. No scatter or PSF.
    "oracle": _Lens((1., 2000.), (.1, 128.), 0, 0., 0., .001, "universal"),
    "generic_zoom": _Lens((10., 200.), (1.4, 22.), 9, 5., .015, .30, None),
    "ultrawide_16_35_f28": _Lens((16., 35.), (2.8, 22.), 9, 4.5, .012, .28),
    "standard_24_70_f28": _Lens((24., 70.), (2.8, 22.), 9, 4., .010, .30),
    "telephoto_70_200_f28": _Lens((70., 200.), (2.8, 22.), 11, 4., .010, 1.),
    "prime_24_f14": _Lens((24., 24.), (1.4, 16.), 9, 4.5, .010, .25),
    "prime_35_f18": _Lens((35., 35.), (1.8, 22.), 9, 3., .007, .22),
    "prime_50_f14": _Lens((50., 50.), (1.4, 16.), 9, 4., .009, .45),
    "prime_85_f14": _Lens((85., 85.), (1.4, 16.), 11, 4., .009, .80),
    "prime_135_f18": _Lens((135., 135.), (1.8, 22.), 11, 3.5, .008, .90),
    "macro_100_f28": _Lens((100., 100.), (2.8, 32.), 9, 2.5, .006, .30, None),
    # Sony DSC-RX100M7. Use the lens-front AF distances as approximate
    # near stops at the projection center. Model a round aperture.
    # https://www.sony.com/electronics/support/compact-cameras-dsc-rx-series/dsc-rx100m7/specifications
    RX_LENS: _Lens((9., 72.), (2.8, 11.), 0, 0., .012, .08, "RX100", 1.),
    PHONE_LENS: _Lens((2.125, 4.25), (1.8, 2.4), 0, .9, .008, .10, "integrated"),
    # Fujinon GF primes. Dimensions, blade counts and closest focus from
    # https://www.fujifilm-x.com/global/products/lenses/gf23mmf4-r-lm-wr/specifications/
    # https://www.fujifilm-x.com/global/products/lenses/gf55mmf17-r-wr/specifications/
    # https://www.fujifilm-x.com/global/products/lenses/gf80mmf17-r-wr/specifications/
    # https://www.fujifilm-x.com/global/products/lenses/gf110mmf2-r-lm-wr/specifications/
    "gf_23_f4": _Lens((23., 23.), (4., 32.), 9, 0., .012, .38, "G"),
    "gf_55_f17": _Lens((55., 55.), (1.7, 22.), 11, 0., .009, .50, "G"),
    "gf_80_f17": _Lens((80., 80.), (1.7, 22.), 9, 0., .009, .70, "G"),
    "gf_110_f2": _Lens((110., 110.), (2., 22.), 9, 0., .008, .90, "G"),
    # Canon RF L lenses (original IS USM zooms, non-DS 85 mm).
    # https://files.canon-europe.com/files/webcontent/rf-lens-world/features/rf-lineup/index.html
    "rf_15_35_f28": _Lens((15., 35.), (2.8, 22.), 9, 0., .012, .28, "RF"),
    "rf_24_70_f28": _Lens((24., 70.), (2.8, 22.), 9, 0., .010, .21, "RF", .38),
    "rf_70_200_f28": _Lens((70., 200.), (2.8, 32.), 9, 0., .010, .70, "RF"),
    "rf_50_f12": _Lens((50., 50.), (1.2, 16.), 10, 0., .009, .40, "RF"),
    "rf_85_f12": _Lens((85., 85.), (1.2, 16.), 9, 0., .009, .85, "RF"),
    "rf_28_70_f2": _Lens((28., 70.), (2., 22.), 9, 0., .010, .39, "RF"),
}


def minimum_focus_m(lens, focal_mm):
    """Approximate the RF 24–70 and RX100 near stops between the two published endpoints.

    https://www.usa.canon.com/support/p/rf24-70mm-f2-8l-is-usm
    Use native focal limits even if the host restricts the zoom range.
    """
    near = lens["min_focus_m"]
    if "tele_focus_m" not in lens:
        return near
    lo, hi = LENSES[lens["profile"]].focal_mm
    t = min(1., max(0., (focal_mm - lo) / (hi - lo)))
    return near + (lens["tele_focus_m"] - near) * t


def phone_ratio(focal_mm):
    """Relative to the main camera, even when the kit restricts zoom."""
    return focal_mm / LENSES[PHONE_LENS].focal_mm[1]


def phone_equivalent_mm(focal_mm):
    return 26.0 * phone_ratio(focal_mm)


# Approximate physical breakpoints from the RX100 VI (same lens).
# CameraLabs reports 25/30/40/110 mm equivalent. Map those positions
# linearly between Sony's nominal 24–200 mm and physical 9–72 mm.
# https://www.cameralabs.com/sony-rx100-vi-review/
RX_STOPS = ((9., 2.8), (9.36, 3.2), (11.15, 3.5), (14.73, 4.), (39.78, 4.5))


def rx_equivalent_mm(focal_mm):
    """Nominal EXIF-style range. Never used in optical calculations."""
    return 24. + (focal_mm - 9.) * 176. / 63.


def aperture_at(lens, focal_mm):
    """Return allowed f-numbers, accounting for zoom and any host limits."""
    low, high = lens["aperture_range"]
    if lens["profile"] == RX_LENS:
        for mm, stop in RX_STOPS:
            if focal_mm < mm - 1e-6:
                break
            low = max(low, stop)
    return low, high


def normalize_rx_limits(lens):
    """The configured aperture interval must work throughout the zoom."""
    lo, hi = lens["focal_length_mm"]
    minimum, maximum = aperture_at(lens, hi)
    if minimum > maximum:
        raise ValueError(f"At {hi:g} mm the RX100 requires f/{minimum:g} or narrower")
    lens["aperture_range"] = list(aperture_at(lens, lo))


def linked_aperture(lens, focal_mm):
    """Interpolate on the native lens range, never on a restricted kit range."""
    if lens["profile"] != PHONE_LENS:
        return None
    short, long = LENSES[PHONE_LENS].focal_mm
    fast, slow = LENSES[PHONE_LENS].f_numbers
    t = min(1., max(0., (focal_mm - short) / (long - short)))
    return slow + (fast - slow) * t


def linked_limits(lens):
    return [linked_aperture(lens, f) for f in reversed(lens["focal_length_mm"])]


def lens_profile(name, sensor):
    mount = BODY_MOUNTS[sensor]
    phone = mount == "integrated"
    if name is None:
        name = DEFAULT_LENSES[mount]
    if not isinstance(name, str) or name not in LENSES:
        raise ValueError(f"Unknown lens profile {name!r}")
    if mount == "RX100" and name != RX_LENS:
        raise ValueError("The RX100 VII has fixed rx100_9_72 optics")
    if (name == PHONE_LENS) != phone:
        raise ValueError("The smartphone has integrated phone_dual_zoom optics")
    spec = LENSES[name]
    if mount == "universal":
        # Interchangeable lenses and virtual optics only. The phone check
        # above already excludes phone_dual_zoom.
        if spec.mount == "RX100":
            raise ValueError("The RX100 VII lens is integrated into its camera body")
    elif spec.mount != "universal":
        if mount == "G" and spec.mount is None:
            raise ValueError(f"{name} does not cover the GFX sensor. Choose a G-mount lens")
        if spec.mount is not None and spec.mount != mount:
            raise ValueError(f"{name} requires {spec.mount} mount, but {sensor} uses {mount}")
    if name == "oracle":
        psf = dict(model=_lens_psf.IDEAL_MODEL, scatter=0.)
    elif name in _lens_psf.CALIBRATIONS:
        psf = dict(model=_lens_psf.MODEL, scatter=spec.scatter)
    else:
        psf = dict(model="gaussian_mixture_v1", wide_open_sigma_um=spec.sigma_um,
                   scatter=spec.scatter)
    return dict(profile=name, focal_length_mm=list(spec.focal_mm),
                aperture_range=list(spec.f_numbers), aperture_blades=spec.blades,
                min_focus_m=spec.min_focus_m, corner_ev=CALIBRATIONS[name].wide_open_endpoints,
                psf=psf, **({"tele_focus_m": spec.tele_focus_m} if spec.tele_focus_m else {}))


def filter_names(value):
    if value is None:
        return []
    if value == "all":
        return list(FILTERS)
    if not isinstance(value, (list, tuple)) or any(k not in FILTERS for k in value):
        raise ValueError(f"Expected a list of {FILTERS}, 'all' or None")
    if len(set(value)) != len(value):
        raise ValueError("Duplicate optical filter")
    return list(value)


def filter_options(names):
    return {k: list(range(1, 11)) if k == "nd" else list(STRENGTHS) for k in names}


def filter_state(state):
    stops = state.get("nd_stops", 0)
    mist = state.get("diffusion_filter")
    if type(stops) is not int or not 0 <= stops <= 10:
        raise ValueError("ND must be 0–10 whole stops")
    if mist is not None and (
        not isinstance(mist, dict) or set(mist) != {"kind", "strength"}
        or mist["kind"] not in MIST or mist["strength"] not in STRENGTHS
    ):
        raise ValueError("Invalid diffusion filter")
    return dict(nd_stops=stops, diffusion_filter=deepcopy(mist))


def check_filters(state, names):
    active = filter_state(state)
    mist = active["diffusion_filter"]
    if (active["nd_stops"] and "nd" not in names) or (mist and mist["kind"] not in names):
        raise ValueError("Optical filter is not in the equipment inventory")
    return active
