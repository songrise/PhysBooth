"""Recover metric pelvis depth from calibrated views in Blender coordinates."""

import numpy as np
from scipy.spatial.transform import Rotation


def depth_scales(cameras, predictions, *, profile=None):
    """Fit the closest point to all viewing rays, then correct each camera's Z."""
    origins, directions, forwards, depths = [], [], [], []
    for name, camera in cameras.items():
        intr, extr = camera["intrinsics"], camera["extrinsics"]
        fx, fy = intr["fx_px"], intr["fy_px"]
        rotation = Rotation.from_euler("xyz", extr["rotation_euler_deg"], degrees=True)
        params, meta = predictions[name]
        x, y, z = params["transl"][0]
        focal = meta["focal"][0]
        if min(fx, fy, z, focal) <= 0:
            raise ValueError("Invalid depth or focal length")
        u, v = np.array(meta["princpt"]) + focal * np.array([x, y]) / z
        ray = rotation.apply([(u - intr["cx_px"]) / fx, (intr["cy_px"] - v) / fy, -1.0])
        directions.append(ray / np.linalg.norm(ray))
        forwards.append(rotation.apply([0.0, 0.0, -1.0]))
        origins.append(extr["location"])
        depths.append(z * fx / focal)
    if len(cameras) == 1:
        return {}
    # Each orthogonal projector removes the unobservable component along its ray.
    rays = np.array(directions)
    proj = np.eye(3) - rays[:, :, None] * rays[:, None, :]
    rhs = np.einsum("nij,nj->i", proj, origins)
    point, _, rank, _ = np.linalg.lstsq(proj.sum(axis=0), rhs, rcond=None)
    if rank < 3:
        raise ValueError("Insufficient parallax for depth recovery")
    scales = np.einsum("ni,ni->n", point - origins, forwards) / depths
    if not np.all(np.isfinite(scales) & (scales > 0)):
        raise ValueError("Pelvis did not triangulate in front of all cameras")
    if profile is not None and profile.enabled:
        residuals = np.einsum("nij,nj->ni", proj, point - origins)
        profile.mean_ray_error_m = float(np.linalg.norm(residuals, axis=1).mean())
    return dict(zip(cameras, scales.tolist()))
