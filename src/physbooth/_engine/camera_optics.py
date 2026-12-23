"""Photographic vignetting, lens PSF and ND, in linear light, before photosite sampling.

The core PSF varies with field position on calibrated lenses and is achromatic. Cycles already integrates
defocus. We approximate the central diffraction lobe by a Gaussian with the same
FWHM, with a separate wide-open aberration term and broad scattering wings.
"""
import math
import numpy as np

from physbooth import _lens_psf, _lens_tca
from physbooth._lens_shading import CALIBRATIONS, MODEL
from physbooth.optics import LENSES, check_filters
from physbooth.profiling import span
from . import _native_optics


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
    # Use image height in millimetres relative to the lens's design format.
    # APS-C samples the middle of the same image circle as full frame.
    design = sensor
    mount = LENSES[lens["profile"]].mount
    if mount == "RF":
        design = PROFILES["canon_r5"]
    elif mount in ("E", None):
        design = PROFILES["sony_a7"]
    elif mount == "G":
        design = PROFILES["fuji_gfx100s_ii"]
    # Integrated and ideal lenses cover the selected sensor.
    radius_mm = .5 * math.hypot(design.sensor_width_mm, design.sensor_height_mm)
    focal = float(state.get("focal_length_mm") or lens["focal_length_mm"][0])
    name = lens["profile"]
    if psf["model"] == _lens_psf.IDEAL_MODEL:
        radii, sigmas, source = (0.,), [0.], "ideal"
    elif name in _lens_psf.CALIBRATIONS:
        radii = _lens_psf.CALIBRATIONS[name].radii
        variances = _lens_psf.field_variances(name, focal, aperture)
        sigmas = [math.sqrt(v) * px_mm / 1000 for v in variances]
        source = "measured_mtf50_fit"
    else:
        # Use the native maximum aperture even when the kit restricts it.
        native = LENSES[name].f_numbers[0]
        aberration_um = psf["wide_open_sigma_um"] * (native / aperture) ** 2
        core_um = math.hypot(aberration_um, _lens_psf.DIFFRACTION_UM * aperture)
        radii, sigmas, source = (0.,), [core_um * px_mm / 1000], "estimated"
    diagonal = _lens_tca.FULL_DIAGONAL if mount in ("RF", "E", None) else 2 * radius_mm
    tca = _lens_tca.parameters(name, focal, diagonal, px_mm)
    shading = CALIBRATIONS[name]
    corner_ev = shading.loss_ev(focal, aperture)
    return dict(lens_profile=lens["profile"], model=psf["model"], **active,
                shading_model=MODEL, shading_source=shading.source,
                shading_focal_mm=focal, shading_f_number=aperture,
                corner_loss_ev=corner_ev, image_radius_px=radius_mm * px_mm,
                optical_center_uv=state.get("optical_center_uv", [.5, .5]),
                pixel_aspect_yx=state.get("pixel_aspect_yx", 1.),
                frame_width=width, transmission=2. ** -active["nd_stops"], pixel_pitch_um=1000 / px_mm,
                psf_source=source, field_radii=list(radii), field_sigma_px=sigmas,
                core_sigma_px=sigmas[0], scatter_fraction=psf["scatter"], **tca)


NEAR = .003
FAR = .025


def support_radius(optics):
    if optics["model"] == _lens_psf.IDEAL_MODEL and not optics["diffusion_filter"]:
        return 0
    # Three finite box passes per Gaussian, plus a subpixel guard.
    count = 2 if optics["diffusion_filter"] else 1
    core = (_diffusion_steps(optics) if optics["model"] == _lens_psf.MODEL
            else 3 * math.ceil(optics["core_sigma_px"]))
    # Bound radial displacement plus the two outer cubic taps. The same
    # sensor-space distance can span more rows with non-square pixels.
    color = 0
    if optics["tca_model"]:
        radius = optics["tca_radius_px"] * _lens_tca.CORNER
        color = 2 + math.ceil(.001 * radius / min(1., optics["pixel_aspect_yx"]))
    return core + color + 3 * count * math.ceil(FAR * optics["frame_width"]) + 2


def _blur(image, sigma):
    """Unit mass, reflective edges. Fractional subpixel blur or three box passes."""
    if sigma < 1e-5:
        return image
    if sigma <= 1.:
        # Match the desired variance even below a single rendered pixel.
        passes = 1 if sigma <= .65 else 2
        weight = sigma ** 2 / (2 * passes)
        blurred = _native_optics.fractional(image, passes, weight)
        if blurred is not None:
            return blurred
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
    blurred = _native_optics.boxes(image, radius, larger)
    if blurred is not None:
        return blurred
    # A strip contains complete scanlines along the filtering axis. Copy
    # them before writing back so all six passes can share one output image.
    length = max(image.shape[:2])
    strip = min(64, length)
    result = np.empty_like(image, order="C")
    # The largest box has radius + 1 on either side, plus one prefix sample.
    sums = np.empty((length + 2*radius + 3, strip, image.shape[2]), dtype=np.float64)
    means = np.empty((length, strip, image.shape[2]), dtype=np.float64)
    for i in range(3):
        r = radius + int(i < larger)
        if not r:
            continue
        size = 2*r + 1
        for axis in (0, 1):
            src = image.swapaxes(axis, 0)
            dst = result.swapaxes(axis, 0)
            n = len(src)
            for x in range(0, src.shape[1], strip):
                block = src[:, x:x+strip]
                width = block.shape[1]
                prefix = sums[:n+size, :width]
                if n > r:
                    prefix[:r+1] = block[r::-1]
                    prefix[r+1:r+1+n] = block
                    prefix[-r:] = block[-r:][::-1]
                else:
                    # Tiny metering crops may need multiple reflections.
                    prefix[:] = np.pad(block, ((r+1, r), (0, 0), (0, 0)), mode="symmetric")
                np.cumsum(prefix, axis=0, out=prefix)
                mean = means[:n, :width]
                np.subtract(prefix[size:], prefix[:-size], out=mean)
                mean /= size
                dst[:, x:x+strip] = mean
            image = result
    return result


def _scatter(image, scale, near, far):
    # Radii are fractions of the image width. No highlight threshold or clipping.
    out = image * (1. - near - far)
    if near:
        out += near * _blur(image, scale * NEAR)
    if far:
        out += far * _blur(image, scale * FAR)
    return out


def _offsets(shape, optics, origin, frame_height, bottom_up):
    h, w = shape[:2]
    frame_height = frame_height or h
    x, y = origin
    u, v = optics["optical_center_uv"]
    cx = u * optics["frame_width"]
    cy = (v if bottom_up else 1. - v) * frame_height
    return np.arange(w) + x + .5 - cx, np.arange(h) + y + .5 - cy


def _field_axes(shape, optics, origin, frame_height, bottom_up):
    """Squared distances along each sensor axis in design-radius units."""
    dx, dy = _offsets(shape, optics, origin, frame_height, bottom_up)
    radius = optics["image_radius_px"]
    return (dx / radius)**2, (dy * optics["pixel_aspect_yx"] / radius)**2


def _cubic_taps(position, size):
    """Catmull-Rom at subpixel positions with replicated border samples."""
    p = np.clip(position, 0., size - 1)
    i = np.floor(p).astype(np.intp)
    q = p - i
    return ((np.maximum(i-1, 0), -.5*q*(1-q)**2),
            (i, 1 + q*q*(1.5*q - 2.5)),
            (np.minimum(i+1, size-1), q*(.5 + q*(2-1.5*q))),
            (np.minimum(i+2, size-1), -.5*q*q*(1-q)))


def _lateral_color(image, optics, origin, frame_height, bottom_up):
    """Sample red and blue through the inverse of the radial magnification.

    Work in strips and absolute sensor coordinates. Beyond the design circle
    (e.g. a shifted lens), hold displacement at the last supported radius.
    """
    h, w = image.shape[:2]
    aspect = optics["pixel_aspect_yx"]
    radius = optics["tca_radius_px"]
    dx, dy = _offsets(image.shape, optics, origin, frame_height, bottom_up)
    warped = _native_optics.lateral_color(image, dx, dy, aspect, radius, _lens_tca.CORNER,
                                          optics["tca_coefficients"])
    if warped is not None:
        return warped
    out = image.copy()
    for top in range(0, h, 64):
        rows = slice(top, top + 64)
        y = dy[rows, None]
        r = np.sqrt(dx**2 + (y * aspect)**2) / radius
        bounded = np.minimum(r, _lens_tca.CORNER)
        attenuation = _lens_tca.CORNER / np.maximum(r, _lens_tca.CORNER)
        for ch, (a, b, c) in zip((0, 2), optics["tca_coefficients"]):
            # Invert r_out = r_in * (1 + a + b*r_in + c*r_in²).
            # Fractional shifts are < 0.001, so fixed-point iteration is fast.
            u = bounded
            for _ in range(3):
                scale = 1 / (1 + a + u*(b + c*u))
                u = bounded * scale
            delta = (scale - 1) * attenuation
            xs = _cubic_taps(np.arange(w) + dx*delta, w)
            ys = _cubic_taps(np.arange(top, top+len(y))[:, None] + y*delta, h)
            channel = out[rows, :, ch]
            channel.fill(0.)
            for iy, wy in ys:
                for ix, wx in xs:
                    channel += image[iy, ix, ch] * (wy*wx)
            # Avoid cubic undershoot at saturated edges.
            np.maximum(channel, 0., out=channel)
    return out


def _lens_scatter(image, width, fraction):
    """Redistribute the existing lens budget over three normalized wings."""
    if not fraction:
        return image
    out = image * (1. - fraction)
    for radius, weight in _lens_psf.SCATTER_WINGS:
        out += (fraction * weight) * _blur(image, width * radius)
    return out


def _diffusion_steps(optics):
    # Each pass has variance <= 1/3 px² on either axis. The remaining
    # center weight is always positive, even as the field changes.
    largest = max(optics["field_sigma_px"]) / min(1., optics["pixel_aspect_yx"])
    return max(1, math.ceil(3 * largest**2))


def _exchange(image, weights, axis):
    """Exchange flux through shared pixel edges, with no flux out of frame."""
    a = image.swapaxes(axis, 0)
    delta = (a[1:] - a[:-1]) * weights[..., None]
    out = a.copy()
    out[:-1] += delta
    out[1:] -= delta
    return out.swapaxes(axis, 0)


def _field_core(rgb, optics, origin, frame_height, bottom_up):
    """Finite spatial diffusion with local second moments from measured MTF.

    Adjacent pixels share a weight equal to their average variance / (2N).
    Each directional pass is symmetric and preserves both constants and flux.
    Average XY and YX to keep the combined step self-adjoint. Repeating N
    steps approaches a Gaussian without rounding subpixel blur to zero.
    The N-row halo makes strip boundaries equivalent to a single full frame.
    """
    n = _diffusion_steps(optics)
    var = np.square(optics["field_sigma_px"])
    aspect = optics["pixel_aspect_yx"]
    dx2, dy2 = _field_axes(rgb.shape, optics, origin, frame_height, bottom_up)
    out = np.empty_like(rgb)
    for top in range(0, len(rgb), 128):
        end = min(top + 128, len(rgb))
        lo, hi = max(0, top - n), min(len(rgb), end + n)
        radius = np.sqrt(dy2[lo:hi, None] + dx2)
        v = np.interp(radius, optics["field_radii"], var).astype(rgb.dtype, copy=False)
        wx = (v[:, 1:] + v[:, :-1]).T / (4 * n)
        wy = (v[1:] + v[:-1]) / (4 * n * aspect**2)
        tile = rgb[lo:hi]
        for _ in range(n):
            xy = _exchange(_exchange(tile, wx, 1), wy, 0)
            yx = _exchange(_exchange(tile, wy, 0), wx, 1)
            tile = (xy + yx) * .5
        out[top:end] = tile[top-lo:end-lo]
    return out


def shading_strips(shape, optics, *, origin=(0, 0), frame_height=None, bottom_up=False):
    """Yield sensor-space loss in EV for optics, metering and CFA correction.

    The radial polynomial is a PhysBooth approximation with unit value at
    the design corner. Only the amplitude comes from the lens manifest.
    Keep the same absolute pixel centers for strips, shifted lenses and crops.
    """
    h = shape[0]
    dx2, dy2 = _field_axes(shape, optics, origin, frame_height, bottom_up)
    # Keep temporary arrays small for high-resolution captures.
    for top in range(0, h, 128):
        rows = slice(top, top + 128)
        r2 = np.minimum(1., dy2[rows, None] + dx2)
        yield rows, optics["corner_loss_ev"] * r2 * (.4 + .6 * r2)


@span("optics.psf")
def apply(rgb, optics, *, origin=(0, 0), frame_height=None, bottom_up=False):
    """Sensor frames are top-down. Blender meters use bottom-up full-frame offsets."""
    rgb = np.asarray(rgb)
    if rgb.dtype not in (np.float32, np.float64):
        rgb = rgb.astype(np.float32)
    # Register incoming light first. Falloff is measured at the receiving
    # photosite and must stay aligned with the ISP's shading correction.
    if optics["tca_model"]:
        rgb = _lateral_color(rgb, optics, origin, frame_height, bottom_up)
    if optics["corner_loss_ev"]:
        shaded = np.empty_like(rgb)
        for rows, ev in shading_strips(rgb.shape, optics, origin=origin,
                                       frame_height=frame_height, bottom_up=bottom_up):
            np.multiply(rgb[rows], np.exp2(-ev)[..., None], out=shaded[rows])
        rgb = shaded
    if optics["model"] == _lens_psf.IDEAL_MODEL:
        # Never let in-place filter transmission change the input radiance.
        out = rgb.copy()
    else:
        if optics["model"] == _lens_psf.MODEL:
            out = _field_core(rgb, optics, origin, frame_height, bottom_up)
        else:
            out = _blur(rgb, optics["core_sigma_px"])
        out = _lens_scatter(out, optics["frame_width"], optics["scatter_fraction"])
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
    return apply(pixels[..., :3], scene_parameters(scene, pixels.shape[1]), bottom_up=True)
