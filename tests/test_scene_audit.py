"""Host-only audit tests. No assets, Blender or GPU required."""

import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.release_qa.cases import cases
from scripts.release_qa.report import report
from scripts.release_qa.scene_audit.checks import check_object, rule_inventory, status
from scripts.release_qa.scene_audit.report import summary
from scripts.release_qa.scene_audit.runner import read, signature


class AuthoringChecks(TestCase):
    def test_prefix_does_not_give_an_object_a_role(self):
        findings = []

        def add(*args):
            findings.append(args)

        check_object("PB_Collider_Box.002", "solid", False, add)
        check_object("PB_BlockSupport_Lake", "nonphysical", False, add)
        check_object("PB_NoCollide_Curve", "nonphysical", False, add)
        check_object("Loose pinned reference sketch paper", "solid", False, add)
        self.assertEqual([f[0] for f in findings], ["collision.prefix"] * 2)
        self.assertTrue(all(f[2] == "error" for f in findings))

    def test_matching(self):
        results = []
        rules = [
            {"exclude_pattern": "*herb*"},
            {"pattern": "PB_Collider_*"},
            {"enabled": False, "pattern": "missing"},
        ]
        rows = rule_inventory(
            rules,
            ["weatherboard", "herb", "pb_collider_box"],
            lambda code, msg: results.append(code),
        )
        self.assertEqual([r["count"] for r in rows], [2, 0])
        self.assertEqual(results, ["collision.substring", "collision.unmatched"])

    def test_severity(self):
        findings = {}
        for label, expected in [
            ("info", "pass"),
            ("review", "review"),
            ("error", "fail"),
        ]:
            findings[label] = {"severity": label}
            self.assertEqual(status(findings), expected)


class SceneEvidence(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.dst = self.out / "scene_audit"
        self.dst.mkdir()

    def test_missing_and_wrong_scene(self):
        with redirect_stdout(StringIO()):
            stats = summary(self.out, ["attic_art_studio"])
        self.assertEqual(stats["gate"], "FAIL")
        p = self.dst / "attic_art_studio.json"
        p.write_text(json.dumps(dict(scene="studio", status="pass", issues={})))
        with self.assertRaises(ValueError):
            read(p, "attic_art_studio")
        self.assertTrue((self.dst / "selection-REPORT.md").exists())
        self.assertFalse((self.dst / "REPORT.md").exists())

    def test_metadata_invalidates_cache(self):
        src = self.out / "scenes" / "manifests"
        src.mkdir(parents=True)
        first = signature(self.out, "attic_art_studio", self.out / "blender")
        (src / "attic_art_studio.json").write_text("{}")
        self.assertNotEqual(first, signature(self.out, "attic_art_studio", self.out / "blender"))

    def test_scene_status_propagates_to_release(self):
        job = cases("baseline")[0]
        row = dict(
            name=job.name,
            body=job.body,
            lens=job.lens,
            kind=job.kind,
            seed=job.seed,
            executed=True,
            status="pass",
            captures=2,
            actions=0,
            errors=[],
            warnings=[],
        )
        with (
            patch("scripts.release_qa.report.inspect_case", return_value=row),
            patch("scripts.release_qa.report.profile_errors", return_value=[]),
            patch("scripts.release_qa.report.sheet"),
            redirect_stdout(StringIO()),
        ):
            for gate, code in [("PASS", 0), ("FAIL", 1), ("REVIEW", 2)]:
                self.assertEqual(
                    report(
                        self.out,
                        [job],
                        dict(gate=gate, path="scene_audit/REPORT.md", scenes=1),
                    ),
                    code,
                )
