"""Lens specifications and filter inventory, shared by the SDK and Blender.

Generic optics, not measurements of a particular manufacturer's product.
"""
from copy import deepcopy

PHONE_LENS = "phone_dual_zoom"
MIST = ("black_mist", "white_mist")
STRENGTHS = ("1/8", "1/4", "1/2", "1")
FILTERS = ("nd", *MIST)
# Focal range (mm), f-number range, blades, wide-open sigma (µm),
# fraction of incident light scattered into the broad PSF before any filter.
LENSES = {
    # Preserve the broad focal range of the original simulator by default.
    "generic_zoom": ([10., 200.], [1.4, 22.], 9, 5., 0.015),
    "standard_24_70_f28": ([24., 70.], [2.8, 22.], 9, 4., 0.010),
    "prime_35_f18": ([35., 35.], [1.8, 22.], 9, 3., 0.007),
    "prime_50_f14": ([50., 50.], [1.4, 16.], 9, 4., 0.009),
    PHONE_LENS: ([2.125, 4.25], [1.8, 2.4], 0, 0.9, 0.008),
}


def phone_ratio(focal_mm):
    """Relative to the main camera, even when the kit restricts zoom."""
    return focal_mm / LENSES[PHONE_LENS][0][1]


def phone_equivalent_mm(focal_mm):
    return 26.0 * phone_ratio(focal_mm)


def linked_aperture(lens, focal_mm):
    """Interpolate on the native lens range, never on a restricted kit range."""
    if lens["profile"] != PHONE_LENS:
        return None
    (short, long), (fast, slow), *_ = LENSES[PHONE_LENS]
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
    focal, aperture, blades, aberration, scatter = LENSES[name]
    return dict(profile=name, focal_length_mm=list(focal), aperture_range=list(aperture),
                aperture_blades=blades, psf=dict(model="gaussian_mixture_v1",
                wide_open_sigma_um=aberration, scatter=scatter))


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
