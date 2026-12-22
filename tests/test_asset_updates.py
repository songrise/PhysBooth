"""Small, deterministic Hub and local-library fixtures. No remote access."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from physbooth import _asset_manifest as manifest, _asset_state as state
from physbooth import _asset_update as update, _setup_assets as assets

A, B = "a" * 40, "b" * 40
FILE = "scenes/park.blend"


def digest(data):
    return sha256(data).hexdigest()


def fixture(rev):
    files = {
        FILE: rev.encode(),
        "scenes/manifests/park.json": b'{"id":"park","scene_version":"1.0.0"}',
    }
    if rev == B:
        files["scenes/river.blend"] = b"other"
        files["scenes/manifests/river.json"] = b'{"id":"river","scene_version":"1.0.0"}'
    return files


def snapshot(rev):
    files = fixture(rev)
    return dict(
        revision=rev,
        files={name: digest(data) for name, data in files.items()},
        sizes={name: len(data) for name, data in files.items()},
        props={},
        versions={Path(k).stem: "1.0.0" for k in files if k.endswith(".blend")},
    )


class LibraryTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "assets"
        self.tip = A
        self.fetches = []

        def fetch(stage, rev, names):
            self.fetches.append(list(names))
            for name in names:
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(fixture(rev)[name])

        for key, value in dict(
            resolve=lambda rev: snapshot(rev or self.tip),
            _download=fetch,
            LEGACY=A,
            _DEFAULT=("park",),
        ).items():
            item = patch.object(assets, key, value)
            item.start()
            self.addCleanup(item.stop)

    def setup(self, **kwargs):
        assets.setup_assets(self.root, **kwargs)

    def test_list_and_preview_do_not_create_library(self):
        self.setup(list_scenes=True)
        self.setup(dry_run=True)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.fetches)

    def test_pinned_offline_and_selective_update(self):
        self.setup()
        self.tip = B
        with patch.object(assets, "resolve", side_effect=AssertionError):
            self.setup()
            self.setup(check=True)
            with self.assertRaisesRegex(ValueError, "Unknown scene"):
                self.setup(scenes=["river"])
        self.setup(update=True, dry_run=True)
        self.assertEqual(state.state(self.root)["revision"], A)
        self.setup(update=True)
        self.assertEqual(self.fetches[1:], [[FILE]])
        self.assertEqual(state.state(self.root)["revision"], B)
        self.assertFalse((self.root / "scenes/river.blend").exists())
        self.setup(all_scenes=True)
        self.setup(check=True, all_scenes=True)
        self.assertEqual(set(state.state(self.root)["scenes"]), {"park", "river"})
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.setup(update=True, revision=A)

    def test_explicit_revision_requires_consent_to_switch(self):
        self.tip = B
        self.setup(revision=A)
        with self.assertRaisesRegex(ValueError, "Different revision"):
            self.setup(revision=B)
        self.setup(update=True, revision=B)
        self.setup(update=True, revision=A)
        self.assertEqual((self.root / FILE).read_bytes(), fixture(A)[FILE])

    def test_legacy_adoption_and_local_edit(self):
        for name, data in fixture(A).items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.setup()
        self.assertFalse(self.fetches)
        self.assertEqual(state.state(self.root)["revision"], A)
        (self.root / FILE).write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "Nothing overwritten"):
            self.setup(update=True, revision=B)
        self.assertEqual((self.root / FILE).read_bytes(), b"edited")
        self.assertFalse(self.fetches)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.setup(check=True)

    def test_missing_file_repaired_and_unknown_file_preserved(self):
        self.setup()
        other = self.root / "scenes/local.blend"
        other.write_bytes(b"local")
        (self.root / FILE).unlink()
        self.setup()
        self.assertEqual(self.fetches[1:], [[FILE]])
        self.assertEqual(other.read_bytes(), b"local")

    def test_transaction_rollback(self):
        self.setup()
        before = state.state(self.root)

        def fail(path, data):
            if path == self.root / state.STATE:
                raise OSError("disk error")
            state.store(path, data)

        with (
            patch.object(update, "store", side_effect=fail),
            self.assertRaisesRegex(OSError, "disk error"),
        ):
            self.setup(update=True, revision=B, all_scenes=True)
        self.assertEqual(state.state(self.root), before)
        self.assertFalse((self.root / "scenes/river.blend").exists())
        self.assertFalse((self.root / state.JOURNAL).exists())
        self.setup(check=True)

    def test_restart_after_interruption(self):
        self.setup()

        def stop(path, data):
            if path == self.root / state.STATE:
                raise KeyboardInterrupt
            state.store(path, data)

        with (
            patch.object(update, "store", side_effect=stop),
            patch.object(update, "recover", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.setup(update=True, revision=B)
        with self.assertRaisesRegex(RuntimeError, "Interrupted"):
            self.setup(check=True)
        self.setup()
        self.setup(check=True)
        self.assertEqual(state.state(self.root)["revision"], A)

    def test_serialized_installers(self):
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: self.setup(), range(2)))
        self.assertEqual(len(self.fetches), 1)
        self.setup(check=True)

    def test_redirects_and_bad_names(self):
        for name in (
            "scenes/../file.blend",
            "/tmp/a",
            "human/XBot.blend",
            "scenes/evil.py",
        ):
            with self.assertRaises(ValueError):
                manifest.check_files({name: "a" * 64})
        self.root.mkdir()
        (self.root / "scenes").symlink_to(self.root.parent)
        with self.assertRaises(ValueError):
            self.setup()
        with self.assertRaises(ValueError):
            self.setup(revision="main")

    def test_provenance_requires_matching_content(self):
        self.setup()
        hashes = {"input.blend": digest(fixture(A)[FILE])}
        self.assertEqual(state.provenance(self.root, "park", hashes)["revision"], A)
        (self.root / "scenes/manifests/park.json").write_bytes(b"edited")
        self.assertIsNone(state.provenance(self.root, "park", hashes))


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.payload = fixture(A)
        self.payload.update(
            {
                "internal/scenes/imaging_lab.blend": b"chart",
                "internal/scenes/manifests/imaging_lab.json": b'{"scene_version":"1.0.0"}',
                "poses/park.json": json.dumps(
                    dict(
                        version=1,
                        scene="park",
                        scene_version="1.0.0",
                        shots={"wave": {"props": ["flag"]}},
                    )
                ).encode(),
                "props/flag.json": b"{}",
                "props/flag.json.gz": b"mesh",
                "catalog.json": json.dumps(
                    [dict(id="park", scene_version="1.0.0", files=list(fixture(A)))]
                ).encode(),
            }
        )
        for name, roots, prefix in (
            ("SHA256SUMS.scenes", ("scenes/", "catalog.json"), ""),
            ("SHA256SUMS.presets", ("props/", "poses/"), ""),
            ("internal/SHA256SUMS", ("internal/",), "internal/"),
        ):
            self.payload[name] = "".join(
                f"{digest(buf)}  {k.removeprefix(prefix)}\n"
                for k, buf in self.payload.items()
                if k.startswith(roots)
            ).encode()

    def parse(self):
        return manifest.parse(
            A, self.payload.__getitem__, {k: len(v) for k, v in self.payload.items()}
        )

    def test_hub_catalog_supports_new_roster(self):
        snap = self.parse()
        selected = assets._select(snap, ["park"])
        self.assertEqual(snap["props"], {"park": ["flag"]})
        self.assertIn("props/flag.json.gz", selected)
        self.assertEqual(len(selected), 5)

    def test_bad_remote_metadata_is_rejected(self):
        for name in (
            "catalog.json",
            "poses/park.json",
            "internal/scenes/manifests/imaging_lab.json",
        ):
            with (
                self.subTest(name=name),
                patch.dict(self.payload, {name: b"{}"}),
                self.assertRaisesRegex(ValueError, "SHA-256"),
            ):
                self.parse()
        for suffix in ("../bad.blend", "park.blend"):
            line = ("a" * 64 + "  scenes/" + suffix + "\n").encode()
            with (
                patch.dict(
                    self.payload,
                    {"SHA256SUMS.scenes": self.payload["SHA256SUMS.scenes"] + line},
                ),
                self.assertRaises(ValueError),
            ):
                self.parse()

    def test_no_partial_install_on_invalid_manifest(self):
        snap = snapshot(A)
        snap["versions"]["park"] = "2.0.0"

        def download(stage, rev, names):
            for name in names:
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(fixture(rev)[name])

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(assets, "resolve", return_value=snap),
            patch.object(assets, "_download", side_effect=download),
        ):
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "version mismatch"):
                assets.setup_assets(root, scenes=["park"])
            self.assertFalse((root / FILE).exists())
            self.assertFalse((root / state.STATE).exists())
