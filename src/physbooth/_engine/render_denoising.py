"""Temporary host denoising device policy, independent of camera controls."""
from contextlib import contextmanager
import os


@contextmanager
def denoising_device(scene, policy=None):
    policy = policy or os.environ.get('PHYSBOOTH_DENOISING_DEVICE', 'cpu')
    if policy not in {'cpu', 'gpu', 'auto'}:
        raise ValueError('PHYSBOOTH_DENOISING_DEVICE must be cpu, gpu or auto')
    cycles = scene.cycles
    # A CPU overflow worker cannot acquire GPU memory through the denoiser.
    use_gpu = (policy != 'cpu' and getattr(cycles, 'device', 'CPU') == 'GPU'
               and os.environ.get('PHYSBOOTH_BLENDER_DEVICE') != 'cpu')
    fields = ['denoising_use_gpu', 'preview_denoising_use_gpu']
    if not use_gpu:
        fields += ['denoiser', 'preview_denoiser']
    old = {key: getattr(cycles, key) for key in fields if hasattr(cycles, key)}
    render = getattr(scene, 'render', None)
    compositor_device = getattr(render, 'compositor_denoise_device', None)
    try:
        if compositor_device is not None:
            render.compositor_denoise_device = 'GPU' if use_gpu else 'CPU'
        for key in old:
            # OptiX is GPU-only; its device is not controlled by the OIDN flag.
            desired = 'OPENIMAGEDENOISE' if key in {'denoiser', 'preview_denoiser'} else use_gpu
            if getattr(cycles, key) != desired:
                setattr(cycles, key, desired)
        yield dict(policy=policy, device='gpu' if use_gpu else 'cpu')
    finally:
        if compositor_device is not None:
            render.compositor_denoise_device = compositor_device
        for key, value in old.items():
            if getattr(cycles, key) != value:
                setattr(cycles, key, value)
