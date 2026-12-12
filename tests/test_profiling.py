import json
import os
from pathlib import Path
import tempfile
import unittest
from physbooth import PhysBooth, Profiler, Recorder, SimulationError
from physbooth.profiling import profile_request, span


class TestProfiler(unittest.TestCase):
    def test_nested_exception(self):
        response = {}
        with (
            self.assertRaises(ValueError),
            profile_request(response, True),
            span("capture"),
        ):
            with span("render"):
                raise ValueError()
        parts = response["profile"]["spans"]
        self.assertAlmostEqual(
            sum(x["exclusive_ms"] for x in parts.values()),
            parts["worker"]["inclusive_ms"],
        )
        other = {}
        with profile_request(other, False), span("capture"):
            pass
        self.assertFalse(other)

    @unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
    def test_live(self):
        with tempfile.TemporaryDirectory() as d:
            with PhysBooth(width=96, samples=1, final_samples=1) as env:
                profile = env.attach(Profiler())
                rec = env.attach(Recorder(Path(d) / "run", profiling=True))
                env.reset()
                env.camera.set_flash(enabled=True)
                env.shoot()
                with self.assertRaises(SimulationError):
                    env.camera.zoom(999)
            self.assertIsNone(rec.error)
            self.assertEqual(
                json.loads((rec.path / "summary.json").read_text())["profiling"],
                profile.summary,
            )
            counts = profile.summary["calls"]
            for k in (
                "state.load",
                "meter.preflash",
                "render.flash",
                "render.cycles",
                "sensor.readout",
                "sensor.isp",
                "sdk.image",
                "scene.load",
            ):
                self.assertGreaterEqual(counts[k], 1, k)
            self.assertAlmostEqual(
                sum(profile.summary["exclusive_ms"].values()),
                profile.summary["request_ms"],
                delta=0.01,
            )
            self.assertTrue((rec.path / "profiling.jsonl").read_text())
