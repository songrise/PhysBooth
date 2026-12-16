"""Photographic lens PSF and ND, in linear light, before photosite sampling.

Phenomenological, spatially invariant and achromatic. Cycles already integrates
defocus. We approximate the central diffraction lobe by a Gaussian with the same
FWHM, with a separate wide-open aberration term and broad scattering wings.
"""
import math
import numpy as np

from physbooth.optics import check_filters, lens_profile
from physbooth.profiling import span


def parameters(settings, state, width):
    from .camera_sensor import PROFILES
    lens = settings["lens"]
    active = check_filters(state, settings["filters"])
    sensor = PROFILES[settings["profile"]]
    px_mm = width / sensor.sensor_width_mm
    # Respect projection fit, including portrait and vertical sensor fits.
    if state.get("focal_length_pixels") and state.get("focal_length_mm"):
        px_mm = state["focal_length_pixels"] / state["focal_length_mm"]
    aperture = float(state.get("f_stop", 4.))
    psf = lens["psf"]
    # A kit restriction must not redefine the physical maximum aperture.
    native = lens_profile(lens["profile"], settings["profile"])["aperture_range"][0]
    aberration_um = psf["wide_open_sigma_um"] * (native / aperture) ** 2
    diffraction_um = 1.028 * .55 * aperture / 2.355
    core = math.hypot(aberration_um, diffraction_um) * px_mm / 1000
    return dict(lens_profile=lens["profile"], model=psf["model"], **active,
                frame_width=width, transmission=2. ** -active["nd_stops"], pixel_pitch_um=1000 / px_mm,
                core_sigma_px=core, scatter_fraction=psf["scatter"])


NEAR = .003
FAR = .025


def support_radius(optics):
    # Three finite box passes per Gaussian, plus a subpixel guard.
    count = 2 if optics["diffusion_filter"] else 1
    return 3 * (math.ceil(optics["core_sigma_px"]) +
                count * math.ceil(FAR * optics["frame_width"])) + 2


def _blur(image, sigma):
    """Unit mass, reflective edges. Fractional subpixel blur or three box passes."""
    if sigma < 1e-5:
        return image
    if sigma <= 1.:
        # Match the desired variance even below a single rendered pixel.
        passes = 1 if sigma <= .65 else 2
        weight = sigma ** 2 / (2 * passes)
        for _ in range(passes):
            for axis in (0, 1):
                a = image.swapaxes(axis, 0)
                delta = weight * (a[1:] - a[:-1])
                b = a.copy()
                b[:-1] += delta
                b[1:] -= delta
                image = b.swapaxes(0, axis)
        return image

    # Match the sum of three box variances r(r+1)/3, in O(pixels).
    radius = int(math.sqrt(sigma*sigma + .25) - .5)
    larger = round(3 * (sigma*sigma - radius*(radius+1)) / (2*radius+2))
    for i in range(3):
        r = radius + int(i < larger)
        if not r:
            continue
        for axis in (0, 1):
            a = image.swapaxes(axis, 0)
            out = np.empty_like(a)
            # Bounded scratch space, even for large final images.
            for x in range(0, a.shape[1], 128):
                block = np.pad(a[:, x:x+128], ((r+1, r), (0, 0), (0, 0)), mode="symmetric")
                sums = np.cumsum(block, axis=0, dtype=np.float64)
                size = 2*r + 1
                out[:, x:x+128] = (sums[size:] - sums[:-size]) / size
            image = out.swapaxes(0, axis)
    return image


def _scatter(image, scale, near, far):
    # Radii are fractions of the image width. No highlight threshold or clipping.
    out = image * (1. - near - far)
    if near:
        out += near * _blur(image, scale * NEAR)
    if far:
        out += far * _blur(image, scale * FAR)
    return out


@span("optics.psf")
def apply(rgb, optics):
    """Return fresh linear pixels. ND attenuates both ambient and flash exactly once."""
    rgb = np.asarray(rgb)
    if rgb.dtype not in (np.float32, np.float64):
        rgb = rgb.astype(np.float32)
    out = _blur(rgb, optics["core_sigma_px"])
    out = _scatter(out, optics["frame_width"], 0., optics["scatter_fraction"])
    mist = optics["diffusion_filter"]
    if mist:
        # Artistic strengths, not measured transfer curves of commercial filters.
        strength = 1 / int(mist["strength"].split("/")[-1])
        far = .08 if mist["kind"] == "black_mist" else .30
        out = _scatter(out, optics["frame_width"], .20 * strength, far * strength)
    out *= optics["transmission"]
    return out


def scene_parameters(scene, width):
    from .camera_sensor import scene_capture_settings
    from .camera_exposure import read_state
    from .camera_handheld import optical_state
    state = dict(read_state(scene), **optical_state(scene.camera.data, scene, width))
    return parameters(scene_capture_settings(scene), state, width)


def meter_rgb(scene, pixels):
    """Apply the same lens response to a full, bottom-up metering frame."""
    return apply(pixels[..., :3], scene_parameters(scene, pixels.shape[1]))
