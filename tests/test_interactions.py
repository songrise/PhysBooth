"""Host-only checks for the extended release QA, without Blender or network."""

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from scripts.release_qa.interaction_checks import inspect, matrix, steps, check_frames
from scripts.release_qa.interaction_report import totals
from scripts.release_qa.interactions import jobs
from scripts.release_qa.release50 import G9, OFFICIAL, combinations
from scripts.release_qa.runner import write


class Schedule(unittest.TestCase):
    def test_roster(self):
        self.assertEqual((len(OFFICIAL), len(set(OFFICIAL))), (50, 50))
        self.assertTrue(set(G9) <= set(OFFICIAL))
        self.assertTrue(
            {"cloud_gate", "clay_tennis_club", "vintage_natatorium"} <= set(OFFICIAL)
        )
        self.assertFalse(
            {"cyclorama_studio", "vienna_carousel", "rustic_kitchen"} & set(OFFICIAL)
        )

        def fake(name):
            i = OFFICIAL.index(name)
            return SimpleNamespace(
                cameras_indexed=True,
                initial_viewports=["default", "second"] if i < 16 else ["default"],
                lighting_conditions=["day", "night"] if i < 4 or 16 <= i < 24 else [],
                default_initial_viewport="default",
                default_lighting="day" if i < 4 or 16 <= i < 24 else None,
            )

        with (
            patch("scripts.release_qa.release50.SceneCatalog") as sc,
            patch("scripts.release_qa.interactions.SceneCatalog") as catalog,
        ):
            sc.return_value.validate.side_effect = fake
            catalog.return_value.get.side_effect = fake
            tasks = list(jobs())
            self.assertEqual(len(set(t["name"] for t in tasks)), 90)
            self.assertEqual(sum(len(steps(t)) for t in tasks), 766)
            self.assertEqual(sum(t["kind"] == "view" for t in tasks), 32)
            sc.return_value.validate.side_effect = None
            sc.return_value.validate.return_value = fake(OFFICIAL[-1])
            with self.assertRaises(ValueError):
                combinations()

    def test_incomplete_evidence(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            d = root / "example"
            job = dict(name=d.name, kind="view")
            self.assertEqual(inspect(job, root)["status"], "pending")
            d.mkdir()
            record = dict(frames={}, seconds=1, operation="reset", status="running")
            write(d / "result.json", record)
            self.assertEqual(inspect(job, root)["status"], "running")
            for status in ("ok", "error"):
                write(
                    d / "result.json",
                    dict(record, status=status, code="DEFAULT_SUPPORT_FAILED"),
                )
                row = inspect(job, root)
                self.assertEqual(totals([row])["fail"], 1)
                self.assertTrue(row["issues"])

    def test_scaled_transform(self):
        a = np.diag([0.025, 0.025, 0.025, 1.0])
        a[0, 3] = 8
        self.assertEqual(matrix(a)[0, 3], 8)
        np.testing.assert_allclose(matrix(a)[:3, :3], np.eye(3))
        for scale in (0, np.nan):
            a[2, 2] = scale
            with self.assertRaises(ValueError):
                matrix(a)


class Capture(unittest.TestCase):
    @patch("scripts.release_qa.interaction_checks.SceneCatalog")
    def test_independent_frame_checks(self, catalog):
        catalog.return_value._resolve.return_value.camera = "MainCamera"
        job = dict(scene="test", kind="view", light=None, view="default")
        actor = dict(uv=[0.5, 0.5, 3], surface="actor")
        frame = dict(
            camera=dict(focal_length_mm=35, focus_distance=3, focus_mode="AF-C"),
            white=0,
            black=0,
            std=10,
            magenta=0,
        )
        probe = dict(
            device="GPU",
            visible=1,
            placed=True,
            camera="MainCamera",
            devices={},
            authored_lights=[],
            override=False,
            frame=1,
            depth="8",
            matrix=np.eye(4).tolist(),
            wrapper=np.eye(4).tolist(),
            lens=35.0,
            focus=3.0,
            focus_depth=3.0,
            mount=[0, 0, 0],
            yaw=0.0,
            pose={},
            projections=dict(head=actor, chest=actor),
            crossings={},
            feet=[[dict(gap_mm=0)], [dict(gap_mm=1)]],
        )
        rec = dict(
            signature=dict(device="gpu"),
            frames=dict(reset=frame, shoot=frame),
            receipts={},
        )

        def check(**changes):
            issues = []
            check_frames(
                job,
                rec,
                dict(
                    reset=dict(probe, final=False),
                    shoot=dict(probe, final=True, **changes),
                ),
                lambda *a: issues.append(a),
            )
            return issues

        self.assertFalse(check())
        self.assertFalse(
            check(authored_lights=[["_PhysBoothFlash_0123456789ab", 0, False]])
        )
        for changes in (
            dict(lens=36),
            dict(visible=0),
            dict(override=True),
            dict(depth="16"),
            dict(focus=4),
            dict(yaw=0.5),
            dict(authored_lights=[["lamp", 0, False]]),
            dict(authored_lights=[["_PhysBoothFlash_0123456789ab", 1, False]]),
        ):
            self.assertTrue(check(**changes), changes)
        self.assertEqual(check(feet=[[], []])[0][0], "P2")
        frame["black"] = 0.945
        self.assertEqual(check()[0][0], "P2")
