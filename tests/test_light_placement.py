"""Tiny end-to-end placement tests with the built-in studio."""

import json
import os
from pathlib import Path
import tempfile
import unittest

from physbooth import PhysBooth, Recorder, SimulationError, replay


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class LightingSessionTest(unittest.TestCase):
    def test_rollback_and_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with PhysBooth(initial_placement="standing", width=96, samples=1, preview_preset="draft") as env:
                recorder = env.attach(Recorder(root / "session"))
                env.reset()
                receipt = env.lighting.set_light(
                    "key", distance=4, azimuth=180, elevation=0, energy=30, size=0.6
                )
                self.assertEqual(receipt, dict(action="set_light", placement_limited=True))
                checkpoint = env.save_state()
                env.lighting.set_light("key", distance=1.5)
                env.restore_state(checkpoint)
                before = env.usage
                with self.assertRaises(SimulationError) as failure:
                    env.apply(
                        [
                            dict(action="set_light", params=dict(device_id="key", distance=1)),
                            dict(action="set_light", params=dict(device_id="key", distance=0.05)),
                        ]
                    )
                self.assertEqual(failure.exception.code, "LIGHT_PLACEMENT_BLOCKED")
                self.assertTrue(failure.exception.rolled_back)
                self.assertEqual(before, env.usage)
                self.assertEqual(env.lighting.set_light("key", energy=40), {"action": "set_light"})
                self.assertEqual(
                    env.lighting.adjust_group(distance_delta=0.5),
                    dict(action="control_light_group", placement_limited=True),
                )
            events = [
                json.loads(line)
                for line in (recorder.path / "events.jsonl").read_text().splitlines()
            ]
            first, moved, group = [
                e["light_placements"][0]
                for e in events
                if e["event"] == "apply.completed" and "light_placements" in e
            ]
            self.assertEqual(first["obstacle"], "Slate")
            self.assertEqual(moved["method"], "direct")
            self.assertAlmostEqual(
                group["requested_distance_m"], first["actual_distance_m"] + 0.5, places=4
            )
            self.assertEqual(
                next(
                    e["light_placements"][-1]["method"]
                    for e in events
                    if e["event"] == "apply.failed"
                ),
                "blocked",
            )
            report = replay(recorder.path, root / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])
