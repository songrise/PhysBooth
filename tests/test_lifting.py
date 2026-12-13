"""Lifecycle checks without launching Blender, downloading weights or using a GPU."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from physbooth import PhysBooth
from physbooth.profiling import StageTrace
from physbooth.staging import Staging, SMPLestX, OpenAIProposal


class LiftingTests(unittest.TestCase):
    def test_managed_leases(self):
        with tempfile.TemporaryDirectory() as folder:
            module = Path(folder) / "services/lifting/server.py"
            module.parent.mkdir(parents=True)
            module.write_text("""import os,sys,pathlib
assert os.environ['CUDA_VISIBLE_DEVICES']=='4'
assert 'OPENAI_API_KEY' not in os.environ
pathlib.Path(sys.argv[-1]).write_text('6007')
sys.stdin.buffer.read(1)
""")
            config = Staging(OpenAIProposal(), SMPLestX(device="cuda:1"))
            with patch.dict(
                os.environ,
                dict(
                    PHYSBOOTH_ROOT=folder,
                    PHYSBOOTH_LIFTING_PYTHON=sys.executable,
                    CUDA_VISIBLE_DEVICES="2,4",
                    OPENAI_API_KEY="fake",
                    PHYSBOOTH_WORK_ROOT=folder,
                ),
            ):
                with (
                    PhysBooth(actor="smplx", staging=config) as a,
                    PhysBooth(actor="smplx", staging=config) as b,
                ):
                    x, y = a._staging.lifting, b._staging.lifting
                    self.assertIsNone(x._lease.worker)
                    cold, warm = StageTrace(1, True), StageTrace(2, True)
                    with cold.collect():
                        self.assertEqual(x._url(), "http://127.0.0.1:6007")
                        x._url()  # health and inference request share the lease
                    with warm.collect():
                        self.assertEqual(y._url(), x._url())
                    self.assertTrue(cold.details["cold_start"])
                    self.assertFalse(warm.details["cold_start"])
                    self.assertIn("lifting.startup", cold.spans)
                    self.assertNotIn("lifting.startup", warm.spans)
                    self.assertIs(x._lease.worker, y._lease.worker)
                    proc = x._lease.worker.proc
                    a.close()
                    self.assertIsNone(proc.poll())
                self.assertEqual(proc.returncode, 0)
                module.write_text('raise SystemExit("test startup failure")')
                with (
                    SMPLestX() as client,
                    self.assertRaisesRegex(RuntimeError, "test startup failure"),
                ):
                    client._url()
                self.assertFalse(list(Path(folder).glob("physbooth-lift-*")))

    def test_external(self):
        with patch("physbooth._lifting.subprocess.Popen") as start:
            with SMPLestX("http://localhost:6007/") as client:
                self.assertEqual(client._url(), "http://localhost:6007")
            start.assert_not_called()
        for bad in (
            dict(endpoint=""),
            dict(endpoint="file:///"),
            dict(device="cpu"),
            dict(startup_timeout=0),
            dict(startup_timeout=True),
            dict(timeout=None),
            dict(timeout="5"),
            dict(timeout=float("nan")),
        ):
            with self.assertRaises(ValueError):
                SMPLestX(**bad)
