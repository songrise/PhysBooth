"""Offline release checks. No Blender, model weights, or external calls."""

import csv
from email.parser import BytesParser
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts.build_release import LICENSE_FILES, ROOT, build, scene_files
from tools.link_assets import plan_links


class TestDistribution(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def test_metadata_and_library_fallback(self):
        repo = self.work / "sdk"
        (repo / "docs").mkdir(parents=True)
        shutil.copy(ROOT / "docs/scene-inventory.csv", repo / "docs")
        shutil.copytree(ROOT / "assets/scenes", repo / "assets/scenes")
        self.assertEqual(len(scene_files(repo)), 96)
        base = self.work / "library"
        (base / "scenes").mkdir(parents=True)
        with (repo / "docs/scene-inventory.csv").open() as stream:
            for row in csv.DictReader(stream):
                (base / "scenes" / row["blend_filename"]).touch()
        links = {dst: src for src, dst in plan_links(base, repo)}
        self.assertEqual(len(links), 146)
        rule = Path("scenes/collision/american_classroom.json")
        self.assertEqual(links[rule], repo / "assets" / rule)
        (repo / "assets" / rule).unlink()
        with self.assertRaises(FileNotFoundError):
            scene_files(repo)
        with self.assertRaises(FileNotFoundError):
            list(plan_links(base, repo))

    def test_release_boundaries(self):
        out = self.work / "artifacts"
        build(out)
        with ZipFile(next(out.glob("*-sdk.zip"))) as kit:
            files = {p.split("/", 1)[1] for p in kit.namelist()}
            self.assertTrue(set(LICENSE_FILES) <= files)
            self.assertIn("setup.py", files)
            self.assertIn("src/physbooth/_engine/optics.c", files)
            self.assertIn("examples/language_staging.py", files)
            self.assertIn("docs/scene-inventory.csv", files)
            self.assertFalse(any(p.startswith(("scripts/", "tests/", "third_party/",
                                               "assets-local/", "docs/templates/"))
                                 or p.endswith((".blend", ".pth")) for p in files))
        with ZipFile(next(out.glob("*-lifting.zip"))) as lifting:
            files = {p.split("/", 1)[1] for p in lifting.namelist()}
            self.assertIn("services/lifting/server.py", files)
            self.assertNotIn("services/lifting/test_service.py", files)
        with ZipFile(next(out.glob("*-scene-metadata.zip"))) as scenes:
            self.assertEqual(set(scenes.namelist()),
                             {p.relative_to("assets").as_posix() for p in scene_files(ROOT)})
        with ZipFile(next(out.glob("*.whl"))) as wheel:
            metadata, = [p for p in wheel.namelist() if p.endswith(".dist-info/METADATA")]
            self.assertIn(b"License-Expression: Apache-2.0 AND GPL-3.0-or-later",
                          wheel.read(metadata).splitlines())
            headers = BytesParser().parsebytes(wheel.read(metadata), headersonly=True)
            requirements = headers.get_all("Requires-Dist", [])
            for package in ("huggingface_hub", "httpx[socks]"):
                self.assertTrue(any(req.startswith(package) and ";" not in req
                                    for req in requirements), requirements)
            extras = headers.get_all("Provides-Extra", [])
            self.assertNotIn("hf", extras)
            self.assertIn("staging", extras)
            self.assertTrue(wheel.filename.endswith("-py3-none-any.whl"))
            self.assertIn("physbooth/_engine/_native_optics.py", wheel.namelist())
            self.assertIn("physbooth/_engine/optics.c", wheel.namelist())
            self.assertIn("physbooth/viewer.html", wheel.namelist())
            self.assertNotIn("physbooth/_asset_lock.json", wheel.namelist())
            for name in ("manifest", "state", "update"):
                self.assertIn(f"physbooth/_asset_{name}.py", wheel.namelist())
            self.assertIn("physbooth/_asset_manifest.py", wheel.namelist())
            self.assertIn("physbooth/_setup_assets.py", wheel.namelist())
            self.assertIn("physbooth/_engine/camera_tools.py", wheel.namelist())
            self.assertTrue(all(p.startswith("physbooth/") or ".dist-info/" in p
                                for p in wheel.namelist()))


            # Try the host without any GPL module present, even for lazy imports.
            shared = {line.strip() for line in (ROOT / "LICENSE").read_text().splitlines()
                      if line.startswith("    _engine/")}
            host = self.work / "host"
            for name in wheel.namelist():
                if not name.startswith("physbooth/") or name == "physbooth/worker.py":
                    continue
                rel = name.removeprefix("physbooth/")
                if rel.startswith("_engine/") and rel not in shared:
                    continue
                wheel.extract(name, host)
            for name in shared:
                self.assertTrue((host / "physbooth" / name).read_bytes().startswith(
                    b"# SPDX-License-Identifier: Apache-2.0"))
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from physbooth import PhysBooth, Recorder, replay, visualize
for camera in ("sony_a7", "sony_a6000", "apple_iphone_11", "canon_r5", "canon_r7", "fuji_gfx100s_ii", "sony_rx100_vii", "oracle"):
    env = PhysBooth(camera=camera)
    env.close()
""", str(host)], check=True, cwd=host,
        )
