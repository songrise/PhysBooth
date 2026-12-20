"""Host-only release checks. No Blender process or scene assets."""

import csv
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import asdict, replace
from io import StringIO
from pathlib import Path

from PIL import Image

from scripts.release_qa.cases import batches, cases, expected_profiles
from scripts.release_qa.checks import inspect_case, matches, placement
from scripts.release_qa.report import profile_errors, report
from scripts.release_qa.runner import ready, write


class Schedule(unittest.TestCase):
    def test_base_scene_inventory(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "docs/scene-inventory.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        scene_ids = [row["scene_id"] for row in rows]
        self.assertCountEqual(scene_ids, [job.scene for job in cases("baseline")])
        self.assertTrue(all(job.scene in scene_ids for job in cases()))
        for row in rows:
            scene = row["scene_id"]
            with self.subTest(scene=scene):
                self.assertRegex(scene, r"^[a-z0-9]+(?:_[a-z0-9]+){1,2}$")
                self.assertEqual(row["display_name"].lower().replace(" ", "_"), scene)
                self.assertEqual(row["blend_filename"], scene + ".blend")
                self.assertIn(row["same_name_collision_json"], ("", scene + ".json"))
                manifest = root / "assets/scenes/manifests" / (scene + ".json")
                self.assertEqual(json.loads(manifest.read_text())["id"], scene)

    def test_coverage(self):
        self.assertEqual(len({j.scene for j in cases("baseline")}), 50)
        legal = {pair for pair, valid in expected_profiles().items() if valid}
        self.assertEqual({(j.body, j.lens) for j in cases("matrix")}, legal)
        self.assertEqual(len({j.name for j in cases()}), 125)
        self.assertEqual(len(cases("actions")), 6)

    def test_profile_matrix(self):
        from scripts.release_qa.cases import profiles
        grid = profiles()
        self.assertEqual(len(grid), 184)
        for row in grid:
            self.assertTrue(row["valid"], row)
            self.assertEqual(row["expected"], row["accepted"], row)

    def test_seeded_and_fixed_lens(self):
        def sequence(seed):
            return list(
                batches(
                    dict(
                        seed=seed,
                        body="sony_a6000",
                        cap=dict(
                            adjustable_aperture=True, adjustable_focal_length=False
                        ),
                    )
                )
            )

        self.assertEqual(sequence(617), sequence(617))
        self.assertNotEqual(sequence(617), sequence(618))
        self.assertFalse(
            any(
                a["action"] == "zoom" or "zoom_delta_mm" in a["params"]
                for step in sequence(617)
                for a in step
            )
        )

    def test_state_comparison(self):
        a = {"state": [False, 1.0]}
        self.assertTrue(matches(a, {"state": [False, 1.000003]}))
        self.assertFalse(matches(a, {"state": [False, 1.01]}))
        self.assertFalse(matches(a, {"state": [0, 1.0]}))
        self.assertFalse(matches(a, dict(a, extra=True)))

    def test_sightline_and_support(self):
        head = dict(uv=[0.5, 0.6, 2], surface="actor")
        self.assertEqual(
            placement(dict(head=head, chest=head), [dict(gap_mm=20)] * 2), []
        )
        warnings = placement(
            dict(head=dict(uv=[2, 0.5, 2]), chest=dict(surface="wall")),
            [{}, dict(gap_mm=-30, surface="grass")],
        )
        self.assertEqual(len(warnings), 4)


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.job = cases("baseline")[0]
        self.d = self.out / self.job.name
        self.d.mkdir()
        grid = [
            dict(body=b, lens=lens, expected=v, accepted=v, valid=True)
            for (b, lens), v in expected_profiles().items()
        ]
        write(self.out / "profiles.json", grid)

    def fixture(self):
        j = self.job
        anchor = dict(uv=[0.5, 0.6, 2], surface="actor")
        probe = dict(
            head=anchor,
            chest=anchor,
            waist=anchor,
            left_foot=anchor,
            right_foot=anchor,
            actual_focus=2,
            device="GPU",
            pos=[1, 0, 0],
            axis=[0, 1, 0],
            actor=[1, 2, 0],
            rot=[0, 0, 0],
        )
        self.probes = [dict(probe, final=x) for x in (False, True)]
        self.save_probes()
        write(self.d / "support.json", dict(feet=[dict(gap_mm=1, surface="floor")] * 2))
        self.sig = dict(case=asdict(j), options=dict(width=64, device="gpu"))
        cap = dict(
            body=j.body,
            lens_profile=j.lens,
            focal_length_mm=[10, 200],
            aperture_range=[1.4, 22],
        )
        cam = dict(
            profile=j.body,
            lens_profile=j.lens,
            focus_distance=2,
            focus_mode="AF-C",
            camera_mode="A",
            iso=100,
            f_stop=4,
            focal_length_mm=35,
            shutter_seconds=0.01,
        )
        frames = {}
        for name in ["reset", "shoot"]:
            Image.new("RGB", (64, 32)).save(self.d / (name + ".jpg"))
            frames[name] = dict(
                width=64, height=32, camera=cam, std=25, white=0, black=0, magenta=0
            )
        write(
            self.d / "result.json",
            dict(
                **asdict(j),
                status="ok",
                signature=self.sig,
                seconds=1,
                frames=frames,
                cap=cap,
                device="GPU",
                usage=dict(steps=0, captures=2, checkpoints=0),
            ),
        )

    def save_probes(self):
        (self.d / "probes.jsonl").write_text(
            "".join(json.dumps(p) + "\n" for p in self.probes)
        )

    def gate(self):
        with redirect_stdout(StringIO()):
            return report(self.out, [self.job])

    def test_incomplete_and_error(self):
        self.assertEqual(self.gate(), 1)
        write(
            self.d / "result.json",
            dict(
                **asdict(self.job),
                status="error",
                seconds=1,
                frames={},
                error="failed",
                code="DEFAULT_SUPPORT_FAILED",
            ),
        )
        self.assertEqual(
            inspect_case(self.d, self.job)["errors"], ["DEFAULT_SUPPORT_FAILED"]
        )
        self.assertEqual(self.gate(), 1)

    def test_restore_drift_and_cache(self):
        self.fixture()
        self.assertTrue(ready(self.d, self.sig))
        self.assertFalse(ready(self.d, dict(self.sig, options={})))
        self.assertEqual(
            inspect_case(self.d, replace(self.job, seed=0))["status"], "fail"
        )
        self.probes[1]["pos"] = [1.05, 0, 0]
        self.save_probes()
        self.assertFalse(ready(self.d, self.sig))
        self.assertEqual(self.gate(), 1)

    def test_gates_and_scoped_reports(self):
        self.fixture()
        self.assertEqual(self.gate(), 0)
        self.assertFalse((self.out / "REPORT.md").exists())
        self.assertTrue((self.out / "selection-baseline.jpg").exists())
        self.probes[0]["head"] = dict(uv=[0.2, 0.7, 2], surface="stairs")
        self.save_probes()
        self.assertEqual(self.gate(), 2)
        (self.d / "shoot.jpg").write_bytes(b"invalid")
        self.assertEqual(self.gate(), 1)

    def test_incomplete_profiles(self):
        write(self.out / "profiles.json", [])
        self.assertTrue(profile_errors(self.out))
