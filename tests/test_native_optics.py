"""Compare the installed native wheel with the NumPy reference in the same process."""
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ImportError:
    np = None
else:
    from physbooth import Equipment
    from physbooth._engine import _native_optics as native, camera_optics as optics


@unittest.skipIf(np is None, "requires NumPy")
class NativeOpticsTests(unittest.TestCase):
    def test_missing_library_or_symbol(self):
        with patch.object(native.Path, "is_file", return_value=True):
            with patch.object(native.ct, "CDLL", side_effect=OSError):
                self.assertIsNone(native._load())
            with patch.object(native.ct, "CDLL", return_value=object()):
                self.assertIsNone(native._load())

    def test_reference_dispatch(self):
        for dtype, channels in [(np.float64, 3), (np.float32, 1), (np.float32, 4)]:
            src = np.ones((7, 9, channels), dtype=dtype)
            self.assertFalse(native.available(src))
            np.testing.assert_array_equal(optics._blur(src, 2.), src)

    def test_native_parity(self):
        if native._lib is None:
            self.skipTest("requires a platform wheel")
        kit = Equipment(lens="standard_24_70_f28").resolve("sony_a7")["settings"]
        rng = np.random.default_rng(318)
        for h, w, origin, bottom_up, focal in (
            (1, 1, (0, 0), False, 24.),
            (7, 9, (5, 9), True, 35.),
            (64, 32, (20, 3), False, 50.),
            (95, 109, (527, 302), True, 70.),
            (131, 257, (0, 0), False, 24.),
        ):
            with self.subTest(shape=(h, w), focal=focal):
                state = dict(focal_length_mm=focal, optical_center_uv=(.35, .45),
                             pixel_aspect_yx=1.2, f_stop=4.)
                params = optics.parameters(kit, state, 640)
                pixels = rng.random((h, w, 4), dtype=np.float32)
                pixels[:h//4] = 0.
                pixels[-1, 0] = (256., 4., 0., 1.)
                original = pixels.copy()
                pixels.setflags(write=False)
                src = pixels[::-1, :, :3] if bottom_up else pixels[:, :, :3].copy()
                self.assertTrue(native.available(src))

                def evaluate():
                    return (optics._lateral_color(src, params, origin, 427, bottom_up),
                            optics._lens_scatter(src, 640, .02),
                            optics._blur(src, .4),
                            optics._blur(src, 1.),
                            optics._blur(src, 1.01),
                            optics.apply(src, params, origin=origin, frame_height=427,
                                         bottom_up=bottom_up))

                with patch.object(native, "_lib", None):
                    expected = evaluate()
                lib = native._lib
                with (patch.object(lib, "pb_boxes_v1", wraps=lib.pb_boxes_v1) as boxes,
                      patch.object(lib, "pb_fractional_v1", wraps=lib.pb_fractional_v1) as narrow,
                      patch.object(lib, "pb_tca_v1", wraps=lib.pb_tca_v1) as tca):
                    results = evaluate()
                    self.assertTrue(boxes.called and narrow.called and tca.called)
                for out, ref in zip(results, expected):
                    np.testing.assert_array_equal(out, ref)
                np.testing.assert_array_equal(pixels, original)


if __name__ == "__main__":
    unittest.main()
