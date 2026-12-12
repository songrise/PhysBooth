"""Select real GPU devices without silently enabling CPU hybrid rendering."""
import os


def configure_cycles_devices(preferences, mode=None):
    mode = mode or os.environ.get("PHYSBOOTH_BLENDER_DEVICE", "gpu")
    if mode not in {"gpu", "hybrid", "cpu"}:
        raise ValueError("PHYSBOOTH_BLENDER_DEVICE must be gpu, hybrid, or cpu")
    if mode != "cpu":
        for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                preferences.compute_device_type = backend
                preferences.get_devices()
            except (TypeError, ValueError, RuntimeError):
                continue
            if not any(device.type == backend for device in preferences.devices):
                continue
            for device in preferences.devices:
                device.use = device.type == backend or (mode == "hybrid" and device.type == "CPU")
            return "GPU"
    # No usable accelerator: retain bounded CPU execution rather than a false GPU selection.
    for device in preferences.devices:
        device.use = device.type == "CPU"
    return "CPU"
