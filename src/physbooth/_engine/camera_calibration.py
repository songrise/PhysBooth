"""Effective perspective intrinsics in native image pixels, preserving scene optics."""
import math


def effective_intrinsics(camera_data, scene):
    if camera_data.type != "PERSP":
        raise ValueError("Lifting requires a perspective camera; got " + camera_data.type)
    width, height = scene.render.resolution_x, scene.render.resolution_y
    frame = camera_data.view_frame(scene=scene)
    xmin, xmax = min(v.x for v in frame), max(v.x for v in frame)
    ymin, ymax = min(v.y for v in frame), max(v.y for v in frame)
    depth = abs(frame[0].z)
    fx = width * depth / (xmax - xmin)
    fy = height * depth / (ymax - ymin)
    cx = -xmin * width / (xmax - xmin)
    cy = ymax * height / (ymax - ymin)  # image rows increase downward
    if not all(math.isfinite(v) for v in (fx, fy, cx, cy)) or min(fx, fy) <= 0:
        raise ValueError("Invalid perspective camera calibration")
    return dict(calibration_version=2, fx_px=fx, fy_px=fy, cx_px=cx, cy_px=cy)
