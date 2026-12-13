"""Opt-in measurements, scoped to one serialized lifting request."""

from contextlib import contextmanager
import logging
from time import perf_counter


class BatchProfile:
    def __init__(self, enabled):
        self.enabled = enabled
        self.ms = {}
        self.gpu = {}
        self.cuda = None
        self.failed = None
        self.mean_ray_error_m = None

    @contextmanager
    def memory(self, device):
        """Only call while holding the worker inference lock."""
        if self.enabled and isinstance(device, str) and device.startswith("cuda"):
            try:
                from torch import cuda

                cuda.synchronize(device)
                cuda.reset_peak_memory_stats(device)
                self.gpu = dict(
                    start_allocated_mib=cuda.memory_allocated(device) / 2**20,
                    start_reserved_mib=cuda.memory_reserved(device) / 2**20,
                )
                self.cuda = cuda
            except Exception:
                logging.warning("CUDA profiling unavailable", exc_info=True)
        try:
            yield
        finally:
            if self.cuda is not None:
                try:
                    self.gpu.update(
                        peak_allocated_mib=self.cuda.max_memory_allocated(device)
                        / 2**20,
                        peak_reserved_mib=self.cuda.max_memory_reserved(device) / 2**20,
                    )
                except Exception:
                    logging.warning("CUDA peak unavailable", exc_info=True)
                self.cuda = None

    @contextmanager
    def measure(self, name):
        start = perf_counter()
        try:
            yield
            if self.cuda is not None:
                self.cuda.synchronize()
        except Exception:
            self.failed = name
            raise
        finally:
            if self.enabled:
                self.ms[name] = self.ms.get(name, 0) + (perf_counter() - start) * 1000

    def export(self):
        return dict(ms=self.ms, cuda=self.gpu, mean_ray_error_m=self.mean_ray_error_m)
