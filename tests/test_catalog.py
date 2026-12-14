"""Scene catalog, host-only preflight and opt-in Blender integration checks."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from physbooth import (
    PhysBooth,
    Recorder,
    SceneCatalog,
    SceneError,
    SimulationError,
    replay,
)
from physbooth.playback import _check_config


class TestCatalog(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scenes = self.root / "scenes"
        (self.scenes / "manifests").mkdir(parents=True)
        self.scene = self.scenes / "shop.blend"
        self.scene.write_bytes(b"metadata-only test")
        self.sidecar = self.scenes / "manifests/shop.json"
        self.catalog = SceneCatalog(self.root)

    def declare(self, **kwargs):
        self.sidecar.write_text(json.dumps({"id": "shop", **kwargs}))

    def test_discovery_and_legacy(self):
        (self.scenes / "zz.blend1").touch()
        self.assertEqual([s.id for s in self.catalog.list()], ["shop"])
        self.assertEqual(self.catalog.list(include_studio=True)[0].id, "studio")
        self.assertEqual(
            SceneCatalog(self.root / "empty").get("studio").default_camera, "MainCamera"
        )
        info = self.catalog.validate("shop", camera_name="Custom")
        self.assertFalse(info.cameras_indexed)
        self.assertEqual(info.lighting_conditions, ())
        self.assertIsNone(info.default_lighting)
        for key, code in (
            ("../shop", "INVALID_SCENE_ID"),
            ("absent", "SCENE_NOT_FOUND"),
        ):
            with self.assertRaises(SceneError) as failure:
                self.catalog.get(key)
            self.assertEqual(failure.exception.code, code)

    def test_declarative_host_selection(self):
        for condition in ("day", "night"):
            self.declare(
                default_camera="Front",
                cameras=["Front", "Rear"],
                lighting={"default": condition, "conditions": [condition]},
            )
            with PhysBooth.from_config(
                dict(scene="shop", lighting_condition=condition), assets=self.root
            ) as env:
                self.assertEqual(env.validate().default_camera, "Front")
                self.assertEqual(env.lighting_condition, condition)
                self.assertFalse(hasattr(env.planner, "scene_info"))
                self.assertFalse(hasattr(env.planner, "lighting_condition"))
                self.assertFalse(hasattr(env.planner, "validate"))
            self.assertEqual(
                PhysBooth("shop", assets=self.root).lighting_condition, condition
            )
            self.assertEqual(
                self.catalog.validate("shop", camera_name="Rear").cameras,
                ("Front", "Rear"),
            )

    @patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError)
    def test_fail_before_launch(self, launch):
        def rejected(code, **args):
            with self.assertRaises(SceneError) as failure:
                PhysBooth("shop", assets=self.root, **args).reset()
            self.assertEqual(code, failure.exception.code)

        rejected("UNSUPPORTED_LIGHTING", lighting_condition="night")
        self.declare(
            cameras=["MainCamera"],
            lighting={"default": "night", "conditions": ["night"]},
        )
        rejected("CAMERA_NOT_FOUND", camera_name="Aux")
        for bad in ("day", "dusk", "", False, ["night"]):
            rejected("UNSUPPORTED_LIGHTING", lighting_condition=bad)
        self.declare(lighting={"default": "day", "conditions": ["day", "night"]})
        rejected("LIGHTING_SWITCH_UNAVAILABLE")
        for invalid in (
            dict(cameras=[]),
            dict(id="wrong"),
            dict(version=True),
            dict(lighting={"default": "night", "conditions": ["day"]}),
            dict(script="x"),
        ):
            self.declare(**invalid)
            rejected("INVALID_SCENE_MANIFEST")
        self.sidecar.write_text("{")
        rejected("INVALID_SCENE_MANIFEST")
        launch.assert_not_called()

    def test_collision_sidecar(self):
        path = self.scenes / "collision/shop.json"
        path.parent.mkdir()
        for name in ("shop", "shop.json", "wrong"):
            path.write_text(json.dumps(dict(scene_name=name, collision_rules=[])))
            if name == "wrong":
                with self.assertRaises(SceneError) as failure:
                    self.catalog.validate("shop")
                self.assertEqual(failure.exception.code, "INVALID_COLLISION_RULES")
            else:
                self.catalog.validate("shop")

    def test_legacy_recording(self):
        config = PhysBooth()._description()
        del config["lighting_condition"]
        self.assertEqual(
            _check_config(dict(config=config, sdk="0.2.4", hashes={})), config
        )


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender")
class TestBinding(unittest.TestCase):
    def test_inspection_diagnostics_and_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            scenes = root / "scenes"
            (scenes / "manifests").mkdir(parents=True)
            # Use only a new factory scene in this disposable library.
            script = (
                """
import bpy
s=bpy.context.scene
s.camera.name='Front'
aux=s.camera.copy()
aux.name='Blocked'
aux['pb_default_support_xyz']=[50.,50.,0.]
s.collection.objects.link(aux)
bpy.ops.wm.save_as_mainfile(filepath="""
                + repr(str(scenes / "shop.blend"))
                + """)
"""
            )
            subprocess.run(
                [
                    os.getenv("PHYSBOOTH_BLENDER", "blender"),
                    "-b",
                    "--factory-startup",
                    "-Y",
                    "--python-exit-code",
                    "1",
                    "--python-expr",
                    script,
                ],
                check=True,
                cwd=root,
                stdout=subprocess.PIPE,
                timeout=60,
            )
            options = dict(
                scene="shop", assets=root, width=96, samples=1, preview_preset="draft"
            )
            for camera, code in (
                ("Missing", "CAMERA_NOT_FOUND"),
                ("Blocked", "DEFAULT_SUPPORT_FAILED"),
            ):
                with PhysBooth(**options, camera_name=camera) as env:
                    with self.assertRaises(SimulationError) as failure:
                        env.validate(blender=True)
                    self.assertEqual(failure.exception.code, code)
                    self.assertIsNone(env._process)
            meta = scenes / "manifests/shop.json"

            def set_light(value):
                meta.write_text(
                    json.dumps(
                        dict(
                            id="shop",
                            default_camera="Front",
                            lighting=dict(default=value, conditions=[value]),
                        )
                    )
                )

            set_light("night")
            with PhysBooth(**options, actor=None) as env:
                rec = env.attach(Recorder(root / "source"))
                self.assertEqual(
                    env.validate(blender=True).cameras, ("Blocked", "Front")
                )
                self.assertFalse((root / "source").exists())
                env.reset()
                self.assertNotIn("lighting_condition", env.capabilities)
                self.assertEqual(env.usage["captures"], 1)
                with self.assertRaises(RuntimeError):
                    env.validate(blender=True)
            manifest = json.loads((rec.path / "manifest.json").read_text())
            self.assertEqual(manifest["config"]["lighting_condition"], "night")
            self.assertEqual(manifest["config"]["camera_name"], "Front")
            self.assertTrue(
                replay(rec.path, root / "repeated", assets=root)["metadata_match"]
            )
            # Changing metadata alone must invalidate even a still-selectable camera.
            changed = json.loads(meta.read_text())
            changed["cameras"] = ["Front", "Blocked"]
            meta.write_text(json.dumps(changed))
            with patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    replay(rec.path, root / "metadata-change", assets=root)
            set_light("day")
            with self.assertRaises(SceneError):
                replay(rec.path, root / "mismatch", assets=root)
