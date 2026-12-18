"""Lens specifications and filter inventory, shared by the SDK and Blender.

See physbooth._lens_shading for falloff and physbooth._lens_psf for the
measured MTF50 tables, test-body assumptions and sources.
"""
from copy import deepcopy
from typing import NamedTuple

from . import _lens_psf
from ._lens_shading import CALIBRATIONS

PHONE_LENS = "phone_dual_zoom"
MIST = ("black_mist", "white_mist")
STRENGTHS = ("1/8", "1/4", "1/2", "1")
FILTERS = ("nd", *MIST)


class _Lens(NamedTuple):
    """Illustrative optical parameters, not measurements of commercial lenses."""
    focal_mm: tuple[float, float]
    f_numbers: tuple[float, float]
    blades: int
    sigma_um: float
    scatter: float
    min_focus_m: float


LENSES = {
    "generic_zoom": _Lens((10., 200.), (1.4, 22.), 9, 5., .015, .30),
    "ultrawide_16_35_f28": _Lens((16., 35.), (2.8, 22.), 9, 4.5, .012, .28),
    "standard_24_70_f28": _Lens((24., 70.), (2.8, 22.), 9, 4., .010, .30),
    "telephoto_70_200_f28": _Lens((70., 200.), (2.8, 22.), 11, 4., .010, 1.),
    "prime_24_f14": _Lens((24., 24.), (1.4, 16.), 9, 4.5, .010, .25),
    "prime_35_f18": _Lens((35., 35.), (1.8, 22.), 9, 3., .007, .22),
    "prime_50_f14": _Lens((50., 50.), (1.4, 16.), 9, 4., .009, .45),
    "prime_85_f14": _Lens((85., 85.), (1.4, 16.), 11, 4., .009, .80),
    "prime_135_f18": _Lens((135., 135.), (1.8, 22.), 11, 3.5, .008, .90),
    "macro_100_f28": _Lens((100., 100.), (2.8, 32.), 9, 2.5, .006, .30),
    PHONE_LENS: _Lens((2.125, 4.25), (1.8, 2.4), 0, .9, .008, .10),
}


def phone_ratio(focal_mm):
    """Relative to the main camera, even when the kit restricts zoom."""
    return focal_mm / LENSES[PHONE_LENS].focal_mm[1]


def phone_equivalent_mm(focal_mm):
    return 26.0 * phone_ratio(focal_mm)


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
    phone = sensor == "smartphone"
    if name is None:
        name = PHONE_LENS if phone else "generic_zoom"
    if not isinstance(name, str) or name not in LENSES:
        raise ValueError(f"Unknown lens profile {name!r}")
    if (name == PHONE_LENS) != phone:
        raise ValueError("The smartphone has integrated phone_dual_zoom optics")
    spec = LENSES[name]
    if name in _lens_psf.CALIBRATIONS:
        psf = dict(model=_lens_psf.MODEL, scatter=spec.scatter)
    else:
        psf = dict(model="gaussian_mixture_v1", wide_open_sigma_um=spec.sigma_um,
                   scatter=spec.scatter)
    return dict(profile=name, focal_length_mm=list(spec.focal_mm),
                aperture_range=list(spec.f_numbers), aperture_blades=spec.blades,
                min_focus_m=spec.min_focus_m, corner_ev=CALIBRATIONS[name].wide_open_endpoints,
                psf=psf)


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
