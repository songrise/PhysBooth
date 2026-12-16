import json
import os
from pathlib import Path
import tempfile
import unittest
from physbooth import PhysBooth, Profiler, Recorder, SimulationError
from physbooth.profiling import profile_request, span, StageTrace


class TestProfiler(unittest.TestCase):
    def test_service_metadata(self):
        trace = StageTrace(1, True)
        bundle = dict(
            exp_name="job",
            profile=dict(
                ms={"inference": 2.0, "detection": -1},
                cuda={
                    "peak_allocated_mib": 3100,
                    "start_reserved_mib": float("nan"),
                    "secret": 10,
                },
                mean_ray_error_m=0.03,
            ),
        )
        trace.read_service(bundle, "other")
        self.assertFalse(trace.service)
        trace.read_service(bundle, "job")
        self.assertEqual(trace.service["cuda"], {"peak_allocated_mib": 3100})
        self.assertEqual(trace.service["ms"], {"inference": 2.0})
        trace.spans["lifting.request"] = dict(
            inclusive_ms=10.0, exclusive_ms=10.0, calls=1
        )
        profile = trace.profile()
        self.assertEqual(profile["spans"]["lifting.request"]["exclusive_ms"], 8.0)
        profiler = Profiler()
        profiler.on_event(
            dict(event="staging.completed", profile=profile, duration_ms=10)
        )
        self.assertEqual(profiler.summary["lifting_cuda"], {"peak_allocated_mib": 3100})
        disabled = StageTrace(2, False)
        disabled.read_service(bundle, "job")
        self.assertFalse(disabled.service)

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
            self.assertNotIn("state.save", counts)
            self.assertNotIn("state.load", counts)
            for k in (
                "state.camera_snapshot",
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
