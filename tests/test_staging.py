"""Host-only checks plus a small opt-in Blender fixture. No paid model calls."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from physbooth import SimulationError, Profiler, PhysBooth, PoseCorrection, Recorder, SMPLXPose, replay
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

    def test_support_contract(self):
        pose = SMPLXPose()
        for mode in ("auto", "standing", "seated", "none"):
            validate(
                [
                    dict(
                        action="set_pose",
                        params=dict(pose=dict(smplx=pose.to_dict(), support=mode)),
                    )
                ]
            )
        for payload in (
            dict(support="seated"),
            dict(support="seated", yaw_deg=4),
            dict(smplx=pose.to_dict(), support="unknown"),
        ):
            with self.assertRaises(ValueError):
                validate([dict(action="set_pose", params=dict(pose=payload))])
        legacy = Mock()
        with PhysBooth(stage_provider=legacy) as env:
            with self.assertRaises(ValueError):
                env.actor.stage("sit", support="seated")
            with self.assertRaises(ValueError):
                env.actor.set_pose({"yaw_deg": 20}, support="standing")
        legacy.assert_not_called()

    @unittest.skipUnless(
        os.getenv("PHYSBOOTH_TEST_BLENDER") == "1"
        and os.getenv("PHYSBOOTH_SMPLX_DATA"),
        "requires Blender and SMPL-X",
    )
    def test_support_action_and_restore(self):
        provider = Mock(spec=["generate", "lift", "preflight"])
        provider.generate.side_effect = lambda **kw: kw["image"]
        pose = SMPLXPose(translation=(0, 0, 1.25))
        provider.lift.return_value = pose
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with PhysBooth(
                actor="smplx",
                width=96,
                preview_preset="draft",
                samples=1,
                staging=Staging(provider, provider),
                task="staging_only",
            ) as env:
                rec = env.attach(Recorder(root / "source", images="all"))
                before = env.reset()
                with self.assertRaises(ValueError):
                    env.actor.stage("sit", support="unknown")
                provider.preflight.assert_not_called()
                self.assertEqual(
                    env.actor.stage("sit", support="seated"), StageResult(True, 2)
                )
                frame = env.observe().image.tobytes()
                self.assertNotEqual(before.image.tobytes(), frame)
                cp = env.save_state()
                env.actor.set_pose(pose, support="standing")
                self.assertNotEqual(frame, env.observe().image.tobytes())
                env.restore_state(cp)
                self.assertEqual(frame, env.observe().image.tobytes())
                receipt = env.actor.set_pose(pose, support="seated")
                self.assertNotIn("contacts", receipt)
                self.assertEqual(frame, env.observe().image.tobytes())
                usage = env.usage
                with self.assertRaises(SimulationError) as error:
                    env.apply(
                        [
                            dict(action="set_pose", params=dict(pose=p))
                            for p in (
                                dict(smplx=pose.to_dict(), support="standing"),
                                dict(smplx=pose.to_dict(), target_uv=[0.5, 1]),
                            )
                        ]
                    )
                self.assertTrue(error.exception.rolled_back)
                self.assertEqual(env.usage, usage)
                self.assertEqual(frame, env.observe().image.tobytes())
            events = list(
                map(json.loads, (rec.path / "events.jsonl").read_text().splitlines())
            )
            applied = [e for e in events if e["event"] == "apply.completed"]
            self.assertEqual(applied[0]["contacts"], applied[-1]["contacts"])
            self.assertEqual(applied[0]["contacts"][0]["status"], "support_not_found")
            self.assertEqual(
                applied[0]["actions"][0]["params"]["pose"]["support"], "seated"
            )
            self.assertEqual(
                json.loads((rec.path / "manifest.json").read_text())["support_version"],
                2,
            )
            self.assertTrue(replay(rec.path, root / "replay")["pixel_exact"])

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
    def test_bad_provider_results_and_timeout(self):
        provider = Mock(spec=["generate", "lift", "preflight"])
        with PhysBooth(
            actor="smplx", width=96, preview_preset="draft", samples=1,
            staging=Staging(provider, provider), task="staging_only",
        ) as env:
            before = env.reset()
            for text, target in (
                (" ", None), ("stand", (0, 1.1)), ("stand", (True, 0)),
                ("stand", (0, float("nan"))),
            ):
                with self.subTest(text=text, target=target), self.assertRaises(ValueError):
                    env.actor.stage(text, target_uv=target)
            provider.preflight.assert_not_called()
            provider.generate.assert_not_called()

            def check_unchanged(error, message):
                usage = env.usage
                with self.assertRaisesRegex(error, message):
                    env.actor.stage("stand")
                self.assertEqual(env.usage, usage)
                self.assertEqual(env.observe().image.tobytes(), before.image.tobytes())

            provider.generate.side_effect = lambda **kw: (
                kw["image"] if kw["reference"] is None else kw["image"].crop((0, 0, 1, 1))
            )
            check_unchanged(ValueError, "dimensions")
            self.assertEqual(provider.generate.call_count, 2)
            provider.lift.assert_not_called()
            provider.generate.side_effect = lambda **kw: kw["image"]
            provider.lift.return_value = {}
            check_unchanged(TypeError, "SMPLXPose")
            provider.lift.side_effect = TimeoutError("lifting timeout")
            check_unchanged(TimeoutError, "lifting timeout")
            self.assertEqual(provider.lift.call_count, 2)

    @unittest.skipUnless(
        os.getenv("PHYSBOOTH_TEST_BLENDER") == "1"
        and os.getenv("PHYSBOOTH_SMPLX_DATA"),
        "requires Blender and SMPL-X",
    )
    def test_transaction_and_replay(self):
        provider = Mock(spec=["generate", "lift", "preflight"])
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
                profiler = env.attach(Profiler())
                rec = env.attach(
                    Recorder(
                        root / "source", images="all", diagnostics=True, profiling=True
                    )
                )
                env.reset()
                with self.assertRaises(ValueError):
                    env.actor.stage("standing")
                provider.generate.assert_not_called()
                env.set_task("staging_only")
                provider.preflight.side_effect = RuntimeError("private details")
                with self.assertRaisesRegex(RuntimeError, "private details"):
                    env.actor.stage("sensitive instruction")
                provider.generate.assert_not_called()
                provider.preflight.side_effect = None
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
            self.assertEqual(len(list(folder.glob("*/failure.json"))), 2)
            self.assertIsNone(rec.error)
            summary = json.loads((rec.path / "summary.json").read_text())
            self.assertEqual(summary["staging"]["attempts"], 3)
            self.assertEqual(summary["staging"]["failed"], 2)
            self.assertEqual(summary["errors"], 2)
            self.assertEqual(summary["profiling"], profiler.summary)
            totals = profiler.summary
            self.assertAlmostEqual(
                sum(totals["exclusive_ms"].values()), totals["request_ms"], delta=0.01
            )
            self.assertEqual(totals["calls"]["proposal.generate"], 4)
            self.assertEqual(totals["calls"]["actor.realize"], 1)
            self.assertEqual(totals["calls"]["staging.render_views"], 2)
            events = (rec.path / "events.jsonl").read_text()
            self.assertNotIn("private details", events)
            self.assertNotIn("sensitive instruction", events)
            self.assertEqual(
                [
                    e["phase"]
                    for e in map(json.loads, events.splitlines())
                    if e["event"] == "staging.failed"
                ],
                ["lifting.preflight", "lifting.request"],
            )
            rows = list(
                map(json.loads, (rec.path / "profiling.jsonl").read_text().splitlines())
            )
            self.assertEqual(
                len([r for r in rows if "actor.stage" in r.get("spans", {})]), 3
            )
            self.assertTrue(
                any("actor.anatomical_correction" in r.get("spans", {}) for r in rows)
            )
            self.assertEqual(len(list(folder.glob("*/proposal_*.png"))), 4)
            manifest = json.loads((root / "source/manifest.json").read_text())
            self.assertNotIn("staging", manifest["config"])
            report = replay(root / "source", root / "replay")
            self.assertTrue(report["metadata_match"], report)
            self.assertTrue(report["pixel_exact"], report)
