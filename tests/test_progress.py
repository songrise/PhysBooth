"""Host-only installation diagnostics and slow Blender request logging."""

import json
import logging
from pathlib import Path
import shlex
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from physbooth import PhysBooth, Recorder, _progress


class ProgressTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.path = self.root / "worker.log"

    def test_bot_error_before_scene_copy(self):
        assets = self.root / "my assets"
        (assets / "scenes").mkdir(parents=True)
        (assets / "scenes" / "sample.blend").write_bytes(b"unused")
        for bot in ("XBot", "YBot"):
            with self.subTest(bot=bot), PhysBooth(
                "sample", assets=assets, actor=bot, blender=sys.executable
            ) as env:
                rec = env.attach(Recorder(self.root / bot))
                with self.assertRaises(FileNotFoundError) as problem:
                    env.validate()
                command = f"python -m physbooth setup {bot.lower()}"
                self.assertIn(command, str(problem.exception))
                with (
                    self.assertLogs("physbooth.session", logging.ERROR) as log,
                    patch("physbooth.sdk._snapshot_asset") as snapshot,
                    self.assertRaises(FileNotFoundError) as error,
                ):
                    env.reset()
                snapshot.assert_not_called()
                self.assertIn(f"{command} --assets {shlex.quote(str(assets))}", str(error.exception))
                self.assertIn(command, log.output[0])
                diag = (rec.path / "diagnostics/errors.jsonl").read_text()
                self.assertNotIn(str(assets), diag)
                self.assertEqual(json.loads(diag)["code"], "ACTOR_NOT_INSTALLED")
                self.assertIn(command, json.loads(diag)["diagnostic"])
        with PhysBooth(actor="custom", assets=assets) as env:
            with self.assertRaises(FileNotFoundError) as error:
                env.validate()
            self.assertNotIn("setup", str(error.exception))

    def test_phases_are_bounded_and_do_not_expose_geometry(self):
        self.path.write_bytes(b"Fra:1 | Sample 2/32\n")
        offset = self.path.stat().st_size
        self.assertIsNone(_progress._phase(self.path, offset))
        self.assertEqual(_progress._phase(self.path, 0), "rendering sample 2/32")
        self.path.write_bytes(b"Fra:1 | Loading render kernels (may take minutes)\n")
        self.assertIn("loading render kernels", _progress._phase(self.path, 0))
        self.path.write_bytes(b"Fra:1 | Updating Geometry BVH secret_asset.004\n")
        self.assertEqual(_progress._phase(self.path, 0), "building geometry BVH")
        self.path.write_bytes(b"Fra:1 | Sample 4/32\n" + b"x" * 17000)
        self.assertIsNone(_progress._phase(self.path, 0))

    def test_progress_during_wait_and_cleanup_on_timeout(self):
        seen = threading.Event()
        log_info = _progress._LOG.info

        def notify(*args):
            log_info(*args)
            seen.set()

        with (
            patch.object(_progress, "_INTERVAL", 0.01),
            self.assertLogs("physbooth.blender", logging.INFO) as log,
            patch.object(_progress._LOG, "info", side_effect=notify),
            self.assertRaises(TimeoutError),
        ):
            with _progress.blender_progress(self.root, "studio", "cpu", "observe", 3):
                self.assertTrue(seen.wait(2))
                self.assertTrue(any(t.name == "physbooth-progress" for t in threading.enumerate()))
                raise TimeoutError()
        self.assertIn("studio · CPU · observe #3 · preparing preview", log.output[0])
        self.assertFalse(any(t.name == "physbooth-progress" for t in threading.enumerate()))

    def test_disabled_and_fast_requests(self):
        with patch.object(_progress.threading, "Thread") as thread:
            with self.assertNoLogs("physbooth.blender", logging.WARNING):
                with _progress.blender_progress(self.root, "studio", "gpu", "shoot", 3):
                    pass
            thread.assert_not_called()
        with self.assertNoLogs("physbooth.blender", logging.INFO):
            with _progress.blender_progress(self.root, "studio", "gpu", "observe", 4):
                pass
