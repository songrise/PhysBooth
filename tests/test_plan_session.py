"""Opt-in tiny studio test for policies, branches, redaction and replay integrity."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from physbooth import PhysBooth, Recorder, RequestError, SimulationError, replay
from physbooth.archive import read_recording


@unittest.skipUnless(os.environ.get("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class PlanSession(unittest.TestCase):
    def test_cross_task_restore_is_skipped_on_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            with PhysBooth(initial_placement="standing", width=96, samples=1, preview_preset="draft",
                           task="composition_only") as env:
                rec = env.attach(Recorder(Path(directory) / "session"))
                env.reset()
                checkpoint = env.save_state()
                env.set_task("lighting_exposure")
                before = env.usage
                with self.assertRaises(SimulationError) as failure:
                    env.restore_state(checkpoint)
                self.assertEqual(failure.exception.code, "CHECKPOINT_TASK_MISMATCH")
                self.assertEqual(before, env.usage)
                env.release_state(checkpoint)
                before = env.usage
                skipped = [failure.exception.seq]
                for fn, exc_type, code in (
                    (lambda: env.restore_state(checkpoint), SimulationError, "CHECKPOINT_EXPIRED"),
                    (lambda: env.release_state(checkpoint), SimulationError, "CHECKPOINT_EXPIRED"),
                    (lambda: env.restore_state("0" * 32), SimulationError, "CHECKPOINT_UNKNOWN"),
                    (lambda: env.camera.focus_uv([1.2, 0]), RequestError, "OUT_OF_RANGE"),
                    (lambda: env.camera.set_iso(123), SimulationError, "UNSUPPORTED_VALUE"),
                ):
                    with self.assertRaises(exc_type) as error:
                        fn()
                    self.assertEqual(error.exception.code, code)
                    self.assertNotIn(checkpoint, json.dumps(error.exception.to_dict()))
                    skipped.append(error.exception.seq)
                self.assertEqual(before, env.usage)
                env.lighting.set_light("key", distance=1.5, azimuth=30, elevation=20, energy=15, size=.6)
                env.observe()
            report = replay(rec.path, Path(directory) / "replay")
            self.assertEqual(report["skipped_requests"], skipped)
            self.assertTrue(report["metadata_match"], report["differences"])
            self.assertEqual(len(report["captures"]), 2)

            # Neither a mismatched branch nor a fabricated release can be skipped.
            from physbooth.recording import file_hash
            stream = rec.path / "events.jsonl"
            original = stream.read_text()
            self.assertNotIn(checkpoint, original)
            for event, why in (("restore.requested", "Unconfirmed outcome"),
                               ("restore.rejected", "Unclear rejection")):
                events = list(map(json.loads, original.splitlines()))
                request = next(e for e in events if e["event"] == event)
                request["target_state"] = "unrelated"
                stream.write_text("".join(json.dumps(e) + "\n" for e in events))
                summary = rec.path / "summary.json"
                summary.write_text(json.dumps(dict(json.loads(summary.read_text()),
                                                   events_sha256=file_hash(stream))))
                with self.assertRaisesRegex(ValueError, why):
                    read_recording(rec.path)

    def test_stage_boundaries_and_private_feedback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with PhysBooth(initial_placement="standing", task="staging_only", width=128, samples=1,
                           preview_preset="draft", device="cpu") as env:
                rec = env.attach(Recorder(root / "session", images="all", profiling=True))
                env.reset()
                planner = env.planner
                self.assertIn("set_pose", planner.available_actions())
                self.assertNotIn("zoom", planner.available_actions())
                env.set_task("composition_only")
                checkpoint = planner.save_state()
                planner.camera.zoom(50)
                first = planner.save_state()
                planner.restore_state(checkpoint)
                planner.camera.zoom(65)
                second = planner.save_state()
                for handle, focal in ((first, 50), (second, 65)):
                    planner.restore_state(handle)
                    self.assertEqual(planner.observe().camera["focal_length_mm"], focal)
                    planner.release_state(handle)
                env.set_task("lighting_exposure")
                planner.release_state(checkpoint)
                self.assertEqual(planner.usage["checkpoints"], 0)
                self.assertNotIn("camera_travel_m", planner.usage)
                self.assertIn("camera_travel_m", env.usage)
                self.assertNotIn("zoom", planner.available_actions())
                self.assertIn("set_camera_flash", planner.available_actions())
                limited = planner.lighting.set_light(
                    "key", distance=4, azimuth=180, elevation=0, energy=30, size=.6)
                self.assertEqual(limited, {"action": "set_light", "placement_limited": True})
                planner.lighting.set_black_flag("flag", position=[1.2, 0, 1], width=.5, height=.6)
                planner.lighting.set_reflector("card", azimuth=-75, elevation=0,
                                              distance=1, width=.5, height=.6)
                self.assertEqual(set(planner.deployed_devices), {"key", "flag", "card"})
                planner.lighting.adjust_group(brightness_delta_ev=-1)
                planner.lighting.remove("flag")
                self.assertEqual(set(planner.deployed_devices), {"key", "card"})
                usage = planner.usage
                with self.assertRaises(SimulationError):
                    planner.apply([dict(action="remove_lighting_device", params=dict(device_id="key")),
                                   dict(action="zoom", params=dict(focal_length=44))])
                self.assertEqual(planner.usage, usage)
                self.assertIn("key", planner.deployed_devices)
            self.assertIsNone(rec.error)
            _, _, skipped = read_recording(rec.path)
            self.assertEqual(len(skipped), 1)
            events = list(map(json.loads, (rec.path / "events.jsonl").read_text().splitlines()))
            placements = [item for event in events for item in event.get("light_placements", [])]
            self.assertEqual({item["device_id"] for item in placements}, {"key", "flag", "card"})
            key = next(item for item in placements if item["device_id"] == "key")
            self.assertLess(key["actual_distance_m"], key["requested_distance_m"])
            self.assertTrue(key["obstacle"])
            # Tamper only with this ephemeral fixture. Replay must reject before launch.
            with (rec.path / "events.jsonl").open("ab") as stream:
                stream.write(b"\n")
            with patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                    replay(rec.path, root / "replay")


if __name__ == "__main__":
    unittest.main()
