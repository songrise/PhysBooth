"""Temporary host denoising device policy, independent of camera controls."""
from contextlib import contextmanager
import os

from .render_state import DENOISING, RenderStateGuard, set_if_changed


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
    with RenderStateGuard(scene, DENOISING):
        render = getattr(scene, 'render', None)
        if hasattr(render, 'compositor_denoise_device'):
            set_if_changed(render, 'compositor_denoise_device', 'GPU' if use_gpu else 'CPU')
        for key in fields:
            if not hasattr(cycles, key):
                continue
            # OptiX is GPU-only; its device is not controlled by the OIDN flag.
            desired = 'OPENIMAGEDENOISE' if key in {'denoiser', 'preview_denoiser'} else use_gpu
            set_if_changed(cycles, key, desired)
        yield dict(policy=policy, device='gpu' if use_gpu else 'cpu')
