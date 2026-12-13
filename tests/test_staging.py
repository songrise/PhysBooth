"""Host-only checks plus a small opt-in Blender fixture. No paid model calls."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from physbooth import PhysBooth, PoseCorrection, Recorder, SMPLXPose, replay
from physbooth.protocol import validate
from physbooth.staging import Staging, OpenAIProposal, StageResult


class StagingTests(unittest.TestCase):
    def test_canonical_pose(self):
        pose = SMPLXPose(body_pose=[[0, 0, 0]] * 21)
        command = dict(action="set_pose", params=dict(pose=dict(smplx=pose.to_dict())))
        validate([command])
        del command["params"]["pose"]["smplx"]["jaw_pose"]
        with self.assertRaises(ValueError):
            validate([command])
        for kwargs in (
            dict(body_pose=[]),
            dict(betas=[0] * 9),
            dict(translation=(0, 0, float("nan"))),
        ):
            with self.assertRaises(ValueError):
                SMPLXPose(**kwargs)
        with self.assertRaises(ValueError):
            PoseCorrection(contact=1)

    def test_explicit_dependencies(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with self.assertRaises(RuntimeError):
                OpenAIProposal().preflight()
            with self.assertRaises(RuntimeError):
                PhysBooth().actor.stage("standing")
            staging = Staging(proposal=Mock(), lifting=Mock())
            with self.assertRaises(ValueError):
                PhysBooth(actor="mannequin", staging=staging)
            self.assertNotIn(
                "staging", PhysBooth(actor="smplx", staging=staging)._description()
            )

    @unittest.skipUnless(
        os.getenv("PHYSBOOTH_TEST_BLENDER") == "1"
        and os.getenv("PHYSBOOTH_SMPLX_DATA"),
        "requires Blender and SMPL-X",
    )
    def test_transaction_and_replay(self):
        provider = Mock(spec=["generate", "lift"])
        provider.generate.side_effect = lambda **kw: kw["image"]
        provider.lift.side_effect = RuntimeError("injected")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with PhysBooth(
                actor="smplx",
                width=96,
                preview_preset="draft",
                samples=1,
                staging=Staging(provider, provider),
                task="composition_only",
            ) as env:
                env.attach(Recorder(root / "source", images="all", diagnostics=True))
                env.reset()
                with self.assertRaises(ValueError):
                    env.actor.stage("standing")
                provider.generate.assert_not_called()
                env.set_task("staging_only")
                before = env.observe()
                with self.assertRaisesRegex(RuntimeError, "injected"):
                    env.actor.stage("standing", target_uv=(0.5, 0.12))
                self.assertEqual(env.usage["steps"], 0)
                self.assertEqual(before.image.tobytes(), env.observe().image.tobytes())
                provider.lift.side_effect = None
                provider.lift.return_value = SMPLXPose(
                    body_pose=[(0, 0, 0)] * 15 + [(0, 0, -0.9)] + [(0, 0, 0)] * 5
                )
                self.assertEqual(env.actor.stage("raise arm"), StageResult(True, 2))
                cams = provider.lift.call_args.kwargs["cameras"]
                self.assertNotEqual(
                    cams["view_0"]["extrinsics"], cams["view_1"]["extrinsics"]
                )
                self.assertEqual(env.usage["steps"], 1)
                after = env.observe()
                self.assertNotEqual(before.image.tobytes(), after.image.tobytes())
            self.assertEqual(provider.generate.call_count, 4)
            folder = root / "source/diagnostics/staging"
            self.assertEqual(len(list(folder.glob("*/failure.json"))), 1)
            self.assertEqual(len(list(folder.glob("*/proposal_*.png"))), 4)
            manifest = json.loads((root / "source/manifest.json").read_text())
            self.assertNotIn("staging", manifest["config"])
            report = replay(root / "source", root / "replay")
            self.assertTrue(report["metadata_match"], report)
            self.assertTrue(report["pixel_exact"], report)
