"""Checks for host isolation, recording and optional tiny Blender sessions."""

import json
import os
from pathlib import Path
import tempfile
import unittest

from physbooth import PhysBooth, Recorder, SimulationError


class RecordingTests(unittest.TestCase):
    def test_startup_error_and_sink_isolation(self):
        class Broken:
            def on_event(self, event):
                event.clear()
                raise OSError("unwritable")

        with (
            tempfile.TemporaryDirectory() as d,
            PhysBooth(blender="__missing__") as env,
        ):
            self.assertFalse(hasattr(env.planner, "attach"))
            rec = env.attach(Recorder(Path(d) / "run"))
            env.attach(Broken())
            with self.assertLogs("physbooth", level="ERROR"):
                for _ in range(2):
                    with self.assertRaises(FileNotFoundError):
                        env.reset()
            self.assertEqual(len(list(Path(d).glob("*/summary.json"))), 2)
            self.assertIsNone(rec.error)

    @unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
    def test_branches_and_failure(self):
        with tempfile.TemporaryDirectory() as d:
            with PhysBooth(
                observation="rgb_only", width=96, samples=1, final_samples=1
            ) as env:
                rec = env.attach(
                    Recorder(Path(d) / "track", images="all", diagnostics=True)
                )
                env.reset()
                cp = env.save_state()
                env.camera.zoom(48)
                with self.assertRaises(ValueError):
                    env.apply([{"action": "invalid", "params": {}}])
                with self.assertRaises(SimulationError) as error:
                    env.camera.zoom(999)
                self.assertTrue(error.exception.rolled_back)
                env.restore_state(cp)
                env.release_state(cp)
                env.shoot()
            self.assertIsNone(rec.error)
            events = [
                json.loads(x)
                for x in (rec.path / "events.jsonl").read_text().splitlines()
            ]
            by = {e["event"]: e for e in events}
            self.assertEqual(
                by["restore.completed"]["state_after"],
                by["save.completed"]["state_after"],
            )
            self.assertEqual(
                by["shoot.completed"]["state_before"],
                by["save.completed"]["state_after"],
            )
            self.assertEqual(by["observe.completed"]["camera"], {})
            self.assertEqual(by["apply.completed"]["receipts"], [])
            self.assertEqual(by["session.closed"]["usage"]["steps"], 1)
            self.assertEqual(len(list(rec.path.glob("captures/*/image.png"))), 2)
            self.assertTrue((rec.path / "diagnostics" / "worker.log").exists())
            self.assertTrue((rec.path / "diagnostics" / "exposure.jsonl").exists())
            self.assertFalse(list(rec.path.rglob("*.blend")))
