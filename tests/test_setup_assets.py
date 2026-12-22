"""Dataset setup contract without Hub credentials or a network."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from physbooth import SceneCatalog, _setup_assets as assets
from physbooth.__main__ import main


class DatasetTests(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name) / "library"
        self.lock = json.loads(
            (Path(__file__).parent / "fixtures/assets-0.3.0.json").read_text()
        )

        self.lock["versions"] = {
            Path(k).stem: "1.0.0" for k in self.lock["files"] if k.endswith(".blend")
        }
        self.lock["sizes"] = dict.fromkeys(self.lock["files"], 5)
        resolver = patch.object(assets, "resolve", return_value=self.lock)
        self.resolve = resolver.start()
        self.addCleanup(resolver.stop)

    def test_installed_catalog_and_public_boundary(self):
        selected = assets._select(self.lock, ())
        self.assertEqual(
            {Path(k).stem for k in selected if k.endswith(".blend")},
            {"subway_platform", "imaging_lab"},
        )
        for key in (
            "poses/subway_platform.json",
            "props/rolling_suitcase.json.gz",
            "anchors/subway_platform.json",
            "props/rolling_suitcase.json",
        ):
            self.assertIn(key, selected)
        self.assertEqual(len(assets._select(self.lock, (), presets=True)), 71)
        all_files = assets._select(self.lock, (), all_scenes=True)
        blends = [k for k in all_files if k.endswith(".blend")]
        self.assertEqual(len(blends), 51)
        for k in blends:
            p = self.root / k
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"test")
        catalog = SceneCatalog(self.root)
        self.assertEqual(catalog.validate("imaging_lab").id, "imaging_lab")
        self.assertEqual(sum(k.startswith("scenes/") for k in blends), 50)
        expected = sorted(Path(k).stem for k in blends)
        self.assertEqual([s.id for s in catalog.list()], expected)
        self.assertEqual(
            [s.id for s in SceneCatalog(self.root / "internal").list()], ["imaging_lab"]
        )
        self.write(self.root, "internal/scenes/unrelated.blend", b"other")
        self.write(self.root, "scenes/imaging_lab.blend", b"duplicate")
        self.assertEqual(
            [s.id for s in catalog.list(include_studio=True)], ["studio", *expected]
        )
        self.assertEqual(
            set(all_files),
            set(assets._select(self.lock, [Path(k).stem for k in blends])),
        )

    @patch.object(
        assets, "_download", side_effect=AssertionError("unexpected download")
    )
    def test_check_and_bad_ids_are_offline(self, fetch):
        with self.assertRaises(FileNotFoundError):
            assets.setup_assets(self.root, check=True)
        for value in ("../bad", "studio", "*"):
            with self.assertRaises(ValueError):
                assets.setup_assets(self.root, scenes=[value])
        self.assertFalse(self.root.exists())

    def test_cli_standalone(self):
        for args, key, value in (
            (["scenes", "--all"], "all_scenes", True),
            (
                ["scenes", "hong_kong", "subway_platform"],
                "scenes",
                ["hong_kong", "subway_platform"],
            ),
            (["presets"], "presets", True),
        ):
            with (
                patch("sys.argv", ["physbooth", "setup", *args]),
                patch.object(assets, "setup_assets") as run,
                patch("physbooth._bot_setup.setup") as bots,
            ):
                main()
                bots.assert_not_called()
                self.assertEqual(run.call_args.kwargs[key], value)

    @staticmethod
    def write(stage, key, data):
        path = stage / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def test_resume_check_reuse_and_conflict(self):
        files = {
            "scenes/a.blend": b"model",
            "scenes/manifests/a.json": b'{"id":"a","scene_version":"1.0.0"}',
        }
        expected = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}

        def interrupt(stage, revision, keys):
            self.write(stage, keys[0], files[keys[0]])
            raise RuntimeError("interrupted")

        def resume(stage, revision, keys):
            self.assertEqual(keys, ["scenes/manifests/a.json"])
            self.write(stage, keys[0], files[keys[0]])

        with (
            patch.dict(
                self.lock,
                {
                    "files": expected,
                    "versions": {"a": "1.0.0"},
                    "sizes": dict.fromkeys(files, 5),
                },
            ),
            patch.object(assets, "_DEFAULT", ("a",)),
            patch.object(assets, "_download", side_effect=interrupt) as fetch,
        ):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                assets.setup_assets(self.root)
            self.assertFalse((self.root / "scenes").exists())
            fetch.side_effect = resume
            assets.setup_assets(self.root)
            assets.setup_assets(self.root, check=True)
            assets.setup_assets(self.root)
            path = self.root / "scenes/a.blend"
            path.write_bytes(b"my edit")
            with self.assertRaisesRegex(ValueError, "Nothing overwritten"):
                assets.setup_assets(self.root)
            self.assertEqual(path.read_bytes(), b"my edit")
            self.assertEqual(fetch.call_count, 2)

    def test_bad_digest_is_never_installed(self):
        def corrupt(stage, revision, keys):
            self.write(stage, keys[0], b"damaged")

        with (
            patch.object(assets, "_download", side_effect=corrupt),
            self.assertRaisesRegex(RuntimeError, "SHA-256"),
        ):
            assets.setup_assets(self.root)
        self.assertFalse((self.root / "scenes").exists())
