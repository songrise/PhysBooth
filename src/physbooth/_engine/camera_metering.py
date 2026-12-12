"""Deterministic full-frame multi-zone metering of scene-linear RGB.

This is a matrix-meter approximation, without proprietary scene recognition.
Each of up to 5x5 zones measures mean luminance. Area-weighted averaging in
log space reduces domination by a few bright zones. No face targeting, HDR,
local tone mapping or exposure adjustment happens in this pure calculation.
"""
import math
import numpy as np


def evaluate_spot(rgb, uv_point=(.5, .5)):
    """Existing 1.5%-diagonal square footprint, on bottom-up render pixels."""
    values = np.asarray(rgb)
    if (values.ndim != 3 or not values.shape[0] or not values.shape[1]
            or values.shape[2] not in (3, 4)):
        raise ValueError("Spot meter requires a nonempty HxWx3/4 RGB image")
    if len(uv_point) != 2 or any(isinstance(v, bool) or not math.isfinite(v) or not 0 <= v <= 1 for v in uv_point):
        raise ValueError("Spot meter requires bottom-left UV in [0,1]")
    height, width = values.shape[:2]
    radius = max(.015 * math.hypot(width, height) / 2, 4.)
    cx, cy = uv_point[0]*width, uv_point[1]*height
    x0, x1 = max(0, int(cx-radius)), min(width, math.ceil(cx+radius))
    y0, y1 = max(0, int(cy-radius)), min(height, math.ceil(cy+radius))
    spot = values[y0:y1, x0:x1, :3]
    if not np.isfinite(spot).all():
        raise ValueError("Spot meter RGB values must be finite")
    luminance = max(float(np.mean(spot @ np.array([.2126, .7152, .0722]))), 1e-10)
    from physbooth._engine.camera_exposure import METER_CALIBRATION
    return dict(luminance=luminance, ev100=math.log2(luminance)+METER_CALIBRATION)


def evaluate_center(rgb):
    """Compatibility name for the unchanged centered spot footprint."""
    return evaluate_spot(rgb, (.5, .5))


def evaluate_matrix(rgb):
    values = np.asarray(rgb, dtype=np.float64)
    if (values.ndim != 3 or not values.shape[0] or not values.shape[1]
            or values.shape[2] not in (3, 4)):
        raise ValueError("Matrix meter requires a nonempty HxWx3/4 RGB image")
    if not np.isfinite(values[..., :3]).all():
        raise ValueError("Matrix meter RGB values must be finite")
    luminance = np.maximum(values[..., :3], 0.) @ np.array([.2126, .7152, .0722])
    height, width = luminance.shape
    rows, columns = min(5, height), min(5, width)
    ys = np.linspace(0, height, rows + 1, dtype=int)
    xs = np.linspace(0, width, columns + 1, dtype=int)
    zones, weights = [], []
    for row in range(rows):
        for col in range(columns):
            zone = luminance[ys[row]:ys[row+1], xs[col]:xs[col+1]]
            zones.append(math.log2(max(float(zone.mean()), 1e-10)))
            weights.append(zone.size)
    effective = 2. ** float(np.average(zones, weights=weights))
    return dict(luminance=effective, metering_algorithm="matrix_5x5_log_mean_v1",
                zone_count=len(zones), zone_luminance_min=2.**min(zones),
                zone_luminance_max=2.**max(zones))


def evaluate_auto_exposure(rgb, method="center", uv_point=None):
    """Read the configured automatic meter from the existing raw capture."""
    if method in {"center", "spot"}:
        return dict(evaluate_spot(rgb, uv_point if method == "spot" and uv_point is not None else (.5, .5)),
                    metering_algorithm="capture_center_v1" if method == "center" else "spot_patch_v1")
    if method == "matrix":
        reading = evaluate_matrix(rgb)
        from physbooth._engine.camera_exposure import METER_CALIBRATION
        reading["ev100"] = math.log2(reading["luminance"]) + METER_CALIBRATION
        return reading
    raise ValueError("Automatic exposure metering must be center, spot or matrix")
