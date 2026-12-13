"""Small calibrated HTTP fixture. Run in the service environment."""

from io import BytesIO
import json
import tarfile
import unittest
from unittest.mock import Mock
from PIL import Image
from .server import create_app


class ServiceTests(unittest.TestCase):
    def test_calibrated_batch(self):
        def frame():
            b = BytesIO()
            Image.new("RGB", (30, 20)).save(b, "PNG")
            b.seek(0)
            return b

        def camera(x):
            return dict(
                intrinsics=dict(
                    image_width=30,
                    image_height=20,
                    fx_px=20,
                    fy_px=20,
                    cx_px=15,
                    cy_px=10,
                ),
                extrinsics=dict(location=[x, 0, 0], rotation_euler_deg=[0, 0, 0]),
            )

        def post(cameras, profile="0"):
            data = {name: (frame(), name + ".png") for name in cameras}
            data.update(
                exp_name="test",
                profile=profile,
                calibration=(
                    BytesIO(json.dumps(dict(cameras=cameras)).encode()),
                    "camera_config.json",
                ),
            )
            return client.post("/process_batch", data=data)

        engine = Mock()
        client = create_app(engine).test_client()
        self.assertTrue(client.get("/health").json["models_loaded"])
        self.assertEqual(post({"../invalid": camera(0)}).status_code, 400)
        engine.predict.assert_not_called()

        # Projections converge at (0,0,-4). The monocular estimate is 2 m.
        def prediction(x):
            return dict(transl=[[x, 0, 2]]), dict(focal=[20, 20], princpt=[15, 10])

        engine.predict.side_effect = [prediction(0.5), prediction(-0.5)]
        result = post({"a": camera(-1), "b": camera(1)}, profile="1")
        self.assertEqual(result.status_code, 200)
        meta = json.loads(result.headers["X-Metadata"])
        self.assertAlmostEqual(meta["profile"]["mean_ray_error_m"], 0)
        self.assertIn("multiview", meta["profile"]["ms"])
        self.assertEqual(meta["profile"]["cuda"], {})
        self.assertAlmostEqual(meta["world_transform"]["scales"]["a"], 2.0)
        with tarfile.open(fileobj=BytesIO(result.data)) as archive:
            self.assertEqual(
                set(archive.getnames()),
                {"meta/a_0.json", "meta/b_0.json", "smplx/a_0.json", "smplx/b_0.json"},
            )
        result.close()
        engine.predict.side_effect = [prediction(0)] * 3
        one = post({"a": camera(0)})
        self.assertEqual(
            json.loads(one.headers["X-Metadata"])["world_transform"]["scales"], {}
        )
        self.assertNotIn("profile", json.loads(one.headers["X-Metadata"]))
        one.close()
        err = post({"a": camera(0), "b": camera(1)}, profile="1")
        self.assertEqual(err.status_code, 400)
        self.assertEqual(
            json.loads(err.headers["X-Metadata"])["failed_phase"], "multiview"
        )
