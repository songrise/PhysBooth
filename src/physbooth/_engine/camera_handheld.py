"""Empirically calibrated, deterministic image-plane handheld softening.

The angular RMS fit is from Xiao, Silverstein and Farrell, ICIS 2006, Figure 2.
The curved trajectory is synthetic, not a recorded tremor or stabilization model.
Filter integrated scene-linear RGB before CFA sampling and sensor noise.
"""
import math
import time

import numpy as np

VERSION = 3
EMPIRICAL_EXPONENT = .5632
EMPIRICAL_LONG_SIGMA_DEG = .1157
EMPIRICAL_SHORT_SIGMA_DEG = .0472
EMPIRICAL_FIT_SECONDS = (.01, 1.)
EMPIRICAL_SOURCE = 'https://web.stanford.edu/~jefarrel/Publications/2000s/2006_CameraShake.pdf'


def optical_state(camera_data, scene, width):
    """Use the actual horizontal projection, including sensor fit and aspect."""
    if camera_data.type != 'PERSP':
        return dict(projection=camera_data.type)
    frame = camera_data.view_frame(scene=scene)
    span = max(v.x for v in frame) - min(v.x for v in frame)
    focal_pixels = width * abs(frame[0].z) / span
    vertical = max(v.y for v in frame) - min(v.y for v in frame)
    # Position of the optical axis in the uncropped frame, bottom-left UV.
    centre = [-min(v.x for v in frame) / span, -min(v.y for v in frame) / vertical]
    return dict(projection='PERSP', focal_length_mm=float(camera_data.lens),
                focal_length_pixels=float(focal_pixels), optical_center_uv=centre,
                pixel_aspect_yx=scene.render.pixel_aspect_y / scene.render.pixel_aspect_x)


def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError('Handheld blur '+name+' must be positive and finite')
    return float(value)


def _kernel(length, seed, time_window=None):
    # Version-2 kernel retained for archived analysis helpers; new captures use
    # _empirical_kernel below. A separate stream leaves the sensor's shot/read-noise draws unchanged.
    angle = np.random.default_rng(np.random.SeedSequence([seed, 0xA3C4])).uniform(0, 2*math.pi)
    samples = max(17, int(math.ceil(length*4))+1)
    u = np.linspace(-.5, .5, samples)
    reference_mean = np.mean(4*u*u)
    if time_window is not None:
        lo,hi = time_window
        samples = max(17, int(math.ceil(length*(hi-lo)*4))+1)
        u = np.linspace(lo, hi, samples)
    curve = .12*(4*u*u-reference_mean)
    dx = length*(u*math.cos(angle)-curve*math.sin(angle))
    dy = length*(u*math.sin(angle)+curve*math.cos(angle))
    taps = {}
    for x, y in zip(dx, dy):
        ix, iy = math.floor(x), math.floor(y)
        fx, fy = x-ix, y-iy
        for oy, wy in ((0, 1-fy), (1, fy)):
            for ox, wx in ((0, 1-fx), (1, fx)):
                weight = wx*wy/samples
                if weight:
                    key = (iy+oy, ix+ox)
                    taps[key] = taps.get(key, 0.)+weight
    total = sum(taps.values())
    return [(y, x, weight/total) for (y, x), weight in sorted(taps.items())]


def _splat(dx, dy):
    """Normalized bilinear sampling, without changing total radiance."""
    taps = {}
    for x, y in zip(dx, dy):
        ix, iy = math.floor(x), math.floor(y)
        fx, fy = x-ix, y-iy
        for oy, wy in ((0, 1-fy), (1, fy)):
            for ox, wx in ((0, 1-fx), (1, fx)):
                weight = wx*wy/len(dx)
                if weight:
                    key = (iy+oy, ix+ox)
                    taps[key] = taps.get(key, 0.)+weight
    total = sum(taps.values())
    return [(y, x, weight/total) for (y, x), weight in sorted(taps.items())]


def _moments(taps):
    weights = np.asarray([w for y,x,w in taps])
    positions = np.asarray([(x,y) for y,x,w in taps], dtype=float)
    center = np.sum(positions*weights[:,None], axis=0)
    centered = positions-center
    covariance = (centered*weights[:,None]).T @ centered
    principal = np.sqrt(np.maximum(np.linalg.eigvalsh(covariance), 0.))[::-1]
    return dict(kernel_rms_pixels=float(np.sqrt(np.trace(covariance))),
                kernel_centroid_pixels=center.tolist(),
                realized_principal_sigma_pixels=principal.tolist())


def _empirical_kernel(focal_pixels, seconds, seed, time_window=None):
    """Match the realized discrete 2D RMS to the published angular RMS fit.

    The full synthetic path has the published major/minor ratio before splatting.
    Bilinear interpolation adds variance, especially below one pixel: solve its
    final second moment rather than equating path length with blur radius. At
    subpixel sizes the realized principal-axis ratio is grid limited; report it.
    Pulse windows sample this same calibrated full-exposure trajectory.
    """
    factor = seconds**EMPIRICAL_EXPONENT
    angular = np.array([EMPIRICAL_LONG_SIGMA_DEG, EMPIRICAL_SHORT_SIGMA_DEG])*factor
    sigmas = focal_pixels*np.deg2rad(angular)
    target_variance = float(sigmas @ sigmas)
    target_rms = math.sqrt(target_variance)
    samples = max(33, int(math.ceil(12*target_rms))+1)
    samples += (samples+1) % 2  # Symmetric, odd-sized full-exposure samples.
    full_u = np.linspace(-.5, .5, samples)
    mean_square = float(np.mean(full_u**2))
    long_norm = math.sqrt(mean_square)
    short_norm = float(np.std(full_u**2))
    angle = float(np.random.default_rng(np.random.SeedSequence([seed, 0xA3C4])).uniform(0, 2*math.pi))
    c, s = math.cos(angle), math.sin(angle)
    def trajectory(u):
        major = sigmas[0]*u/long_norm
        minor = sigmas[1]*(u*u-mean_square)/short_norm
        return c*major-s*minor, s*major+c*minor
    full_dx, full_dy = trajectory(full_u)
    def discrete_variance(scale):
        x, y = scale*full_dx, scale*full_dy
        fx, fy = x-np.floor(x), y-np.floor(y)
        return float(np.mean(x*x+y*y+fx*(1-fx)+fy*(1-fy))
                     - np.mean(x)**2-np.mean(y)**2)
    lo, hi = 0., 1.
    for _ in range(44):
        mid = (lo+hi)/2
        if discrete_variance(mid) < target_variance:
            lo = mid
        else:
            hi = mid
    scale = (lo+hi)/2
    full_dx *= scale
    full_dy *= scale
    full_taps = _splat(full_dx, full_dy)
    full_moments = _moments(full_taps)
    full_path = float(np.hypot(np.diff(full_dx), np.diff(full_dy)).sum())
    meta = dict(shutter_seconds=seconds, focal_length_pixels=float(focal_pixels),
                empirical_exponent=EMPIRICAL_EXPONENT,
                angular_principal_sigma_degrees=angular.tolist(),
                target_principal_sigma_pixels=sigmas.tolist(),
                target_rms_pixels=target_rms,
                full_exposure_rms_pixels=full_moments['kernel_rms_pixels'],
                path_length_pixels=full_path, discretization_scale=scale,
                orientation_radians=angle, trajectory_samples=samples,
                fit_exposure_range_seconds=list(EMPIRICAL_FIT_SECONDS),
                extrapolated=not EMPIRICAL_FIT_SECONDS[0] <= seconds <= EMPIRICAL_FIT_SECONDS[1])
    if time_window is None:
        return full_taps, dict(meta, **full_moments)
    lo, hi = time_window
    pulse_samples = max(3, int(math.ceil((hi-lo)*(samples-1)))+1)
    dx, dy = trajectory(np.linspace(lo, hi, pulse_samples))
    dx *= scale
    dy *= scale
    pulse_taps = _splat(dx, dy)
    meta.update(time_window=list(time_window),
                pulse_path_length_pixels=float(np.hypot(np.diff(dx), np.diff(dy)).sum()),
                pulse_trajectory_samples=pulse_samples)
    return pulse_taps, dict(meta, **_moments(pulse_taps))


def apply_handheld_blur(linear_rgb, *, settings, capture_state, sensor_width_mm, time_window=None):
    """Filter one frame using empirical RMS and a seeded synthetic trajectory.

    Rendered captures supply the actual pixel focal length. Standalone callers
    may supply focal_length_mm and physical sensor width. Missing optics remain
    explicit; no lens, stabilization or camera-specific skill profile is guessed.
    """
    started = time.perf_counter()
    if time_window is not None:
        if (not isinstance(time_window,(list,tuple)) or len(time_window)!=2
                or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in time_window)
                or not -.5 <= time_window[0] <= time_window[1] <= .5):
            raise ValueError('Flash time window must be within [-0.5, 0.5]')
    source = np.asarray(linear_rgb)
    meta = dict(version=VERSION, enabled=settings['handheld_blur'], applied=False,
                model='empirical RMS, synthetic curved drift in scene-linear RGB',
                calibration='Xiao et al., ICIS 2006, Figure 2 pooled angular standard deviations',
                calibration_source=EMPIRICAL_SOURCE, stabilization='not modeled')
    def unchanged(reason):
        meta.update(reason=reason, preparation_seconds=time.perf_counter()-started)
        return source, meta
    if not settings['handheld_blur']:
        return unchanged('disabled')
    if source.ndim != 3 or source.shape[-1] != 3:
        return unchanged('not_an_image')
    state = capture_state or {}
    if state.get('projection', 'PERSP') != 'PERSP':
        return unchanged('unsupported_projection')
    focal = state.get('focal_length_pixels')
    if focal is None:
        mm = state.get('focal_length_mm')
        if mm is None:
            return unchanged('missing_optical_state')
        focal = source.shape[1]*_positive(mm, 'focal length')/_positive(sensor_width_mm, 'sensor width')
    focal = _positive(focal, 'pixel focal length')
    from physbooth._engine.camera_exposure import REFERENCE_SECONDS
    seconds = _positive(state.get('shutter_seconds', REFERENCE_SECONDS), 'shutter duration')
    if not all(source.shape[:2]):
        raise ValueError('Handheld blur requires a nonempty image')
    taps, diagnostics = _empirical_kernel(focal, seconds, settings['seed'], time_window)
    meta.update(diagnostics, focal_length_mm=state.get('focal_length_mm'), seed=settings['seed'])
    if diagnostics['target_rms_pixels'] < .001:
        return unchanged('subpixel_negligible')
    radius = max(max(abs(y), abs(x)) for y,x,_ in taps)
    padded = np.pad(source, ((radius,radius),(radius,radius),(0,0)), mode='edge')
    output = np.zeros_like(source, dtype=np.result_type(source.dtype,np.float32))
    height, width = source.shape[:2]
    for top in range(0,height,128):
        rows = min(128,height-top)
        if not np.isfinite(source[top:top+rows]).all():
            raise ValueError('Sensor input must be finite scene-linear RGB')
        for y,x,weight in taps:
            output[top:top+rows] += weight*padded[radius+top+y:radius+top+y+rows,
                                                radius+x:radius+x+width]
    meta.update(applied=True, kernel_taps=len(taps), edge_handling='replicated border',
                kernel_weight_sum=sum(t[2] for t in taps),
                preparation_seconds=time.perf_counter()-started)
    return output, meta
