"""Offline checks for display-only overlays and replay verification."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from physbooth import (
    Observation,
    PhysBooth,
    Recorder,
    SimulationError,
    replay,
    visualize,
)
from physbooth.archive import read_recording
from physbooth.playback import _check_config
from physbooth.recording import file_hash
from physbooth.viewer import _frames
from physbooth.viewfinder import readout_labels


class ReplayConfigTests(unittest.TestCase):
    def test_current_configuration_is_required(self):
        cfg = PhysBooth(samples=24, final_samples=72)._description()
        manifest = dict(config=cfg, hashes={"scene_selection": "a" * 64})
        self.assertEqual(_check_config(manifest), cfg)
        for key in ("preview_preset", "final_preset", "correction", "retargeter",
                    "initial_viewport", "lighting_condition"):
            with self.subTest(missing=key), self.assertRaises(ValueError):
                _check_config(dict(manifest, config={k: v for k, v in cfg.items() if k != key}))
        for key in ("preview_preset", "final_preset"):
            with self.subTest(preset=key), self.assertRaisesRegex(ValueError, "preset"):
                _check_config(dict(manifest, config={**cfg, key: "fast"}))

    def test_incompatible_recording_is_rejected_before_launch(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "manifest.json").write_text(json.dumps({"sdk": "0.2.4", "schema": 1}))
            (root / "summary.json").write_text("{}")
            with patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "Unsupported recording format"):
                    replay(root, root.parent / (root.name + "-replay"))


class ViewfinderTests(unittest.TestCase):
    def test_display_copy(self):
        photo = Image.new("RGB", (896, 504), "#324759")
        raw = photo.tobytes()
        camera = dict(
            camera_mode="M",
            shutter_seconds=1 / 60,
            f_stop=2.8,
            iso=400,
            focus_mode="AF-C",
            focal_length_mm=38,
            focal_length_exposure_mm=[35, 38],
            metering_method="matrix",
            exposure_compensation_ev=0,
            ael_enabled=False,
            flash=dict(enabled=True, sync="rear"),
            flash_metering=dict(
                available=True, ambient_deviation_ev=-2, total_deviation_ev=-0.3
            ),
        )
        labels = readout_labels(camera)
        self.assertEqual(
            (
                labels["ael"],
                labels["ev"],
                labels["lens"],
                labels["focus"],
                labels["meter"],
            ),
            ("", "", "35→38 mm", "AF-C", "METER MULTI"),
        )
        obs = Observation(photo, camera, [])
        preview = obs.viewfinder
        self.assertGreater(preview.height, photo.height)
        self.assertEqual(
            preview.crop(
                (0, preview.height - photo.height, photo.width, preview.height)
            ).tobytes(),
            raw,
        )
        self.assertEqual(Observation(photo, {}, []).viewfinder.tobytes(), raw)
        camera.update(
            camera_mode="A",
            metering_method="spot",
            ael_enabled=True,
            ael_active=True,
            meter_overlay=dict(visible=True, uv_point=[0.25, 0.75]),
        )
        spot = obs.viewfinder
        x, y, r, b = ImageChops.difference(
            spot.crop((0, spot.height - photo.height, photo.width, spot.height)), photo
        ).getbbox()
        self.assertTrue(x < 224 < r and y < 126 < b)
        self.assertEqual(obs.image.tobytes(), raw)

    def test_output_restrictions(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                replay(d, Path(d) / "rewritten")


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class ReplayTests(unittest.TestCase):
    def test_branch(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / "source"
            with PhysBooth(
                width=128, samples=1, final_samples=1, equipment="portrait"
            ) as env:
                rec = env.attach(Recorder(source, images="all"))
                env.reset()
                cp = env.save_state()
                with self.assertRaisesRegex(ValueError, "checkpoint handle"):
                    env.release_state([])
                with self.assertRaises(ValueError):
                    env.apply([{"action": "oops", "params": {}}])
                with self.assertRaises(SimulationError) as failure:
                    env.camera.zoom(150)
                self.assertTrue(failure.exception.rolled_back)
                env.camera.zoom(45)
                env.observe()
                env.restore_state(cp)
                env.release_state(cp)
                env.set_task("composition_only")
                env.shoot()
            self.assertIsNone(rec.error)
            report = replay(source, root / "replay")
            self.assertEqual(len(report["skipped_requests"]), 3)
            self.assertEqual(len(report["captures"]), 3)
            self.assertTrue(report["metadata_match"], report)
            _, ops, _ = read_recording(source)
            self.assertEqual([f["parent"] for f in _frames(source, ops)], [None, 0, 0])
            html = visualize(source, root / "offline.html", comparison=root / "replay")
            self.assertIn("data:image/jpeg;base64,", html.read_text())
            with self.assertRaises(FileExistsError):
                replay(source, root / "replay")
            # Damage only the disposable recording, then restore it for the event checks.
            image = next(source.glob("captures/*/image.png"))
            original = image.read_bytes()
            image.write_bytes(original[:16])
            with patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "Capture checksum mismatch"):
                    replay(source, root / "corrupt")
            self.assertFalse((root / "corrupt").exists())
            image.write_bytes(original)
            events = source / "events.jsonl"
            events.write_text(
                events.read_text().replace("apply.failed", "apply.unknown")
            )
            with self.assertRaisesRegex(ValueError, "Checksum"):
                read_recording(source)
            summary = source / "summary.json"
            summary.write_text(
                json.dumps(
                    dict(
                        json.loads(summary.read_text()), events_sha256=file_hash(events)
                    )
                )
            )
            with patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "Unconfirmed"):
                    replay(source, root / "unexpected")
