"""Offline runtime discovery and Blender bootstrap tests."""

import hashlib
from io import BytesIO
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from physbooth import _runtime as runtime, _setup_blender as installer
from physbooth import PhysBooth


class BlenderSetupTests(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        env = patch.dict(os.environ, {"HOME": td.name, "PATH": td.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.dest = runtime.managed_blender()
        for key, val in (("system", "Linux"), ("machine", "x86_64")):
            mock = patch.object(installer.platform, key, return_value=val)
            mock.start()
            self.addCleanup(mock.stop)

    def executable(self, path):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b"binary")
        path.chmod(0o700)
        return str(path)

    def test_offline_upgrade_keeps_previous_runtime_available(self):
        previous = self.executable(self.dest.parent.parent / "blender-4.5.8/blender")
        self.assertEqual(runtime.blender_executable(), previous)
        with self.assertRaises(FileNotFoundError):
            runtime.blender_executable(allow_previous=False)
        self.assertEqual(self.dest.parent.name, "blender-4.5.18")
        current = self.executable(self.dest)
        self.assertEqual(runtime.blender_executable(), current)
        self.assertEqual(runtime.blender_executable(previous), previous)

    def test_resolution_order(self):
        path = self.executable(self.base / "blender")
        self.assertEqual(runtime.blender_executable(), path)
        managed = self.executable(self.dest)
        self.assertEqual(runtime.blender_executable(), managed)
        os.environ["PHYSBOOTH_BLENDER"] = self.executable(self.base / "custom")
        self.assertEqual(runtime.blender_executable(), os.environ["PHYSBOOTH_BLENDER"])
        self.assertEqual(runtime.blender_executable(path), path)
        with self.assertRaises(FileNotFoundError):
            runtime.blender_executable("missing")

    def test_assets(self):
        with patch.object(Path, "cwd", return_value=self.base):
            self.assertEqual(
                runtime.asset_root(), self.base / ".local/share/physbooth/assets"
            )
            os.environ["XDG_DATA_HOME"] = str(self.base / "xdg")
            self.assertEqual(runtime.asset_root(), self.base / "xdg/physbooth/assets")
            (self.base / "assets-local").mkdir()
            self.assertEqual(runtime.asset_root(), self.base / "assets-local")
            os.environ["PHYSBOOTH_ASSETS"] = str(self.base / "custom")
            self.assertEqual(runtime.asset_root(), self.base / "custom")
            self.assertEqual(runtime.asset_root(self.base), self.base)

    @patch.object(
        installer, "_download", side_effect=AssertionError("unexpected download")
    )
    def test_check_and_sdk_are_offline(self, download):
        with self.assertRaisesRegex(FileNotFoundError, "physbooth setup blender"):
            installer.prepare_blender()
        with self.assertRaisesRegex(FileNotFoundError, "physbooth setup blender"):
            PhysBooth(actor=None).reset()
        with self.assertRaises(FileNotFoundError):
            installer.prepare_blender("missing", install=True)
        self.assertFalse(self.dest.parent.exists())

    @patch.object(
        installer, "_download", side_effect=AssertionError("unexpected download")
    )
    def test_unsupported_host_and_broken_install(self, download):
        with patch.object(installer.platform, "machine", return_value="arm64"):
            with self.assertRaisesRegex(RuntimeError, "Linux x86_64"):
                installer.prepare_blender(install=True)
        self.dest.parent.mkdir(parents=True)
        with self.assertRaisesRegex(FileNotFoundError, "Incomplete"):
            installer.prepare_blender(install=True)

    @patch.object(installer, "_install")
    @patch.object(installer, "_probe")
    def test_system_fallback_but_never_override_explicit(self, probe, install):
        path = self.executable(self.base / "blender")
        self.assertEqual(installer.prepare_blender(install=True), path)
        install.assert_not_called()
        probe.side_effect = RuntimeError("incompatible")
        with self.assertRaises(RuntimeError):
            installer.prepare_blender(path, install=True)
        install.assert_not_called()
        installer.prepare_blender(install=True)
        install.assert_called_once()

    @patch.object(installer, "_probe")
    @patch.object(installer.urllib.request, "urlopen")
    def test_checksum_before_extraction_and_atomic_publish(self, urlopen, probe):
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz") as tar:
            info = tarfile.TarInfo(installer._FOLDER + "/blender")
            info.mode = 0o755
            info.size = 6
            tar.addfile(info, BytesIO(b"binary"))
        archive = buf.getvalue()
        urlopen.side_effect = [
            BytesIO(b"x" * len(archive)),
            BytesIO(archive),
            BytesIO(archive),
        ]
        with (
            patch.object(installer, "_BYTES", len(archive)),
            patch.object(installer, "_SHA256", hashlib.sha256(archive).hexdigest()),
            patch.object(installer.shutil, "disk_usage") as space,
        ):
            space.return_value.free = 10**10
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                installer.prepare_blender(install=True)
            probe.assert_not_called()
            self.assertFalse(self.dest.parent.exists())
            probe.side_effect = RuntimeError("no Cycles")
            with self.assertRaisesRegex(RuntimeError, "no Cycles"):
                installer.prepare_blender(install=True)
            self.assertFalse(self.dest.parent.exists())
            probe.side_effect = None
            self.assertEqual(installer.prepare_blender(install=True), str(self.dest))
            self.assertEqual(self.dest.read_bytes(), b"binary")
            self.assertEqual(installer.prepare_blender(install=True), str(self.dest))
            self.assertEqual(urlopen.call_count, 3)
            self.assertFalse(list(self.dest.parent.parent.glob(".install-*")))
