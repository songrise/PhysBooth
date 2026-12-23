# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional single-threaded kernels for Blender's float32 RGB buffers."""
import ctypes as ct
from pathlib import Path
import sys

import numpy as np


def _load():
    suffix = ".dll" if sys.platform == "win32" else ".so"
    path = Path(__file__).resolve().with_name("_optics" + suffix)
    if not path.is_file():
        return None
    rgb = np.ctypeslib.ndpointer(np.float32, ndim=3, flags=("C_CONTIGUOUS", "ALIGNED"))
    doubles = np.ctypeslib.ndpointer(np.float64, flags=("C_CONTIGUOUS", "ALIGNED"))
    i, d = ct.c_int, ct.c_double
    try:
        lib = ct.CDLL(str(path))
        lib.pb_tca_v1.argtypes = [rgb, rgb, i, i, doubles, doubles, d, d, d, doubles]
        lib.pb_tca_v1.restype = None
        lib.pb_boxes_v1.argtypes = [rgb, i, i, i, i, doubles]
        lib.pb_boxes_v1.restype = None
        lib.pb_fractional_v1.argtypes = [rgb, rgb, i, i, i, ct.c_float]
        lib.pb_fractional_v1.restype = None
    except (OSError, AttributeError):
        # The worker may run under a different architecture from the host.
        return None
    return lib


_lib = _load()


def available(image):
    # Reserve room in signed C ints for RGB strides and reflected borders.
    return (_lib is not None and image.dtype == np.float32 and image.ndim == 3
            and image.shape[2] == 3 and 0 < min(image.shape) and max(image.shape) < 2**28)


def lateral_color(image, dx, dy, aspect, radius, corner, coefficients):
    if not available(image):
        return None
    h, w, _ = image.shape
    coeff = np.require(coefficients, dtype=np.float64, requirements=["C", "A"])
    if coeff.shape != (2, 3) or dx.shape != (w,) or dy.shape != (h,):
        raise ValueError("Invalid TCA coefficients or sensor offsets")
    # Blender's metering input can be a strided RGB view into RGBA pixels.
    src = np.require(image, requirements=["C", "A"])
    dst = np.empty_like(src)
    _lib.pb_tca_v1(src, dst, h, w, dx, dy, aspect, radius, corner, coeff)
    return dst


def fractional(image, passes, weight):
    # NumPy scalars can promote the intermediate differences to float64.
    if not available(image) or type(weight) is not float:
        return None
    h, w, _ = image.shape
    dst = image.copy(order="C")
    _lib.pb_fractional_v1(dst, np.empty_like(dst), h, w, passes, weight)
    return dst


def boxes(image, radius, larger):
    if not available(image) or not 0 <= radius < 2**28:
        return None
    h, w, _ = image.shape
    dst = image.copy(order="C")
    # 32 interleaved RGB columns, with one extra sample for prefix differences.
    sums = np.empty((max(h, w) + 2*radius + 3, 96), dtype=np.float64)
    _lib.pb_boxes_v1(dst, h, w, radius, larger, sums)
    return dst
