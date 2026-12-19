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

    def test_scene_version(self):
        from physbooth.catalog import _check_scene_identity

        self.assertIsNone(self.catalog.get("shop").version)
        _check_scene_identity({}, "shop", None)
        self.declare(version=1, scene_version="1.2.3")
        self.assertEqual(self.catalog.get("shop").version, "1.2.3")
        self.assertFalse(hasattr(self.catalog.options("shop"), "version"))
        scene = dict(pb_scene_id="shop", pb_scene_version="1.2.3", pb_schema_version=1)
        _check_scene_identity(scene, "shop", "1.2.3")
        for props, version in [
            (scene, None), ({}, "1.2.3"), (scene, "1.2.4"),
            (dict(scene, pb_scene_id="other"), "1.2.3"),
            (dict(scene, pb_schema_version=2), "1.2.3"),
            (dict(scene, pb_schema_version=True), "1.2.3"),
        ]:
            with self.subTest(props=props, version=version), self.assertRaises(SceneError) as exc:
                _check_scene_identity(props, "shop", version)
            self.assertEqual(exc.exception.code, "SCENE_VERSION_MISMATCH")
        for bad in [None, True, 1, "1", "01.2.3", "1.0.x", "1.2.3.4", "1.0.0-beta"]:
            self.declare(scene_version=bad)
            with self.subTest(bad=bad), self.assertRaises(SceneError) as exc:
                self.catalog.get("shop")
            self.assertEqual(exc.exception.code, "INVALID_SCENE_MANIFEST")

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

    def test_paired_lighting(self):
        lighting = dict(default="night", conditions=["day", "night"], binding="pb_collections_v1")
        self.declare(lighting=lighting)
        self.assertEqual(self.catalog.options("shop").lighting_conditions, ("day", "night"))
        with PhysBooth("shop", assets=self.root) as env:
            self.assertEqual(env.lighting_condition, "night")
        with PhysBooth("shop", assets=self.root, lighting_condition="day") as env:
            self.assertEqual(env.planner.scene_options.lighting_condition, "day")
        for invalid in (dict(binding="unknown"), dict(conditions=["night"])):
            self.declare(lighting={**lighting, **invalid})
            with self.assertRaises(SceneError):
                self.catalog.get("shop")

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

    def test_initial_viewports_and_lighting(self):
        self.declare(
            initial_viewports={"near_windows": "Camera.004", "default": "Front"},
            default_support_xyz={"Camera.004": [1, 2, 3]},
            lighting={"default": "night", "conditions": ["night"]},
        )
        choices = self.catalog.options("shop")
        self.assertEqual(choices.initial_viewports, ("default", "near_windows"))
        self.assertEqual(choices.lighting_conditions, ("night",))
        self.assertEqual(choices.initial_viewport, "default")
        self.assertEqual(self.catalog.validate("shop", initial_viewport="near_windows").initial_viewports,
                         choices.initial_viewports)
        env = PhysBooth.from_config(
            dict(scene="shop", initial_viewport="near_windows", lighting_condition="night",
                 camera="full_frame"), assets=self.root
        )
        self.assertEqual(env.initial_viewport, "near_windows")
        self.assertEqual(env.planner.scene_options.initial_viewport, "near_windows")
        self.assertEqual(env.planner.scene_options.lighting_condition, "night")
        self.assertNotIn("Camera.004", repr(env.planner.scene_options))
        self.assertFalse(hasattr(env.planner, "camera_name"))
        self.assertEqual(env._description()["camera"], "full_frame")
        self.assertEqual(env._resolve_scene().camera, "Camera.004")
        self.assertEqual(env._resolve_scene().support_xyz, (1, 2, 3))
        self.assertEqual(self.catalog._resolve("shop", None, None).camera, "Front")
        self.assertIsNone(self.catalog._resolve("shop", None, None).support_xyz)
        self.declare(default_camera="Front", cameras=["Front", "Modeling"])
        self.assertEqual(self.catalog.options("shop").initial_viewports, ("default",))
        self.assertIsNone(PhysBooth("shop", assets=self.root, camera_name="Modeling").initial_viewport)

    @patch("physbooth.sdk.subprocess.Popen", side_effect=AssertionError)
    def test_invalid_initial_viewports(self, launch):
        self.declare(initial_viewports={"default": "Front", "side": "Camera.001"})
        for key in ("Camera.001", "MainCamera", "", "Side", [], True):
            with self.assertRaises(SceneError) as failure:
                PhysBooth("shop", assets=self.root, initial_viewport=key).reset()
            self.assertEqual(failure.exception.code, "UNSUPPORTED_INITIAL_VIEWPORT")
        with self.assertRaises(SceneError):
            self.catalog.validate("shop", camera_name="Front", initial_viewport="side")
        with self.assertRaises(SceneError):
            self.catalog.validate("shop", camera_name="Modeling")
        for value in ([], None, {}, {"side": "Rear"}, {"default": " "},
                      {"default": "A", "side": "A"}, {"default": "A", "Cam.1": "B"}):
            self.declare(initial_viewports=value)
            with self.assertRaises(SceneError):
                self.catalog.get("shop")
        self.declare(initial_viewports={"default": "A"}, cameras=["A"])
        with self.assertRaises(SceneError):
            self.catalog.get("shop")
        launch.assert_not_called()

    def test_support_marks_are_private_and_camera_specific(self):
        self.declare(default_support_xyz={"Rear": [1, 2.5, -0.1]})
        selection = self.catalog._resolve("shop", "Rear", None)
        self.assertEqual(selection.support_xyz, (1.0, 2.5, -0.1))
        self.assertIsNone(self.catalog._resolve("shop", None, None).support_xyz)
        self.assertFalse(hasattr(selection.info, "support_xyz"))
        for value in (None, [], [True, 1, 2], [0, 1], [0, float("inf"), 2]):
            self.declare(default_support_xyz={"Front": value})
            with self.assertRaises(SceneError):
                self.catalog.validate("shop")
        self.declare(cameras=["MainCamera"], default_support_xyz={"Rear": [0, 0, 0]})
        with self.assertRaises(SceneError):
            self.catalog.validate("shop")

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

    def test_source_role_override(self):
        path = self.scenes / "collision/shop.json"
        path.parent.mkdir()
        for rule in ({"role": "solid"}, {"pattern": "*", "role": "typo"},
                     {"role": "solid", "pattern": "*", "exclude_pattern": "chair"}):
            path.write_text(json.dumps(dict(collision_rules=[rule])))
            with self.assertRaises(SceneError):
                self.catalog.validate("shop")
        path.write_text(json.dumps(dict(collision_rules=[dict(pattern="wall*", role="solid")])))
        self.catalog.validate("shop")

    def test_support_blocker_requires_an_exclusion(self):
        path = self.scenes / "collision/shop.json"
        path.parent.mkdir()
        for rule in ({"blocks_support": True}, {"exclude_pattern": "Water", "blocks_support": 1}):
            path.write_text(json.dumps(dict(collision_rules=[rule])))
            with self.assertRaises(SceneError):
                self.catalog.validate("shop")

    def test_missing_scene_selection_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing recorded scene selection"):
            _check_config(dict(config=PhysBooth()._description(), hashes={}))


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
            # A blocked standing mark does not prevent an actor-free first view.
            with PhysBooth(**options, camera_name="Blocked") as env:
                self.assertIn("Blocked", env.validate(blender=True).cameras)
                self.assertIsNone(env._process)
            for camera, code in (
                ("Missing", "CAMERA_NOT_FOUND"),
                ("Blocked", "DEFAULT_SUPPORT_FAILED"),
            ):
                with PhysBooth(**options, camera_name=camera, initial_placement="standing") as env:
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
            self.assertEqual(manifest["config"]["initial_viewport"], "default")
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

            # Exercise the real worker, without an actor at the blocked mark.
            mapped = dict(id="shop", initial_viewports={"default": "Front", "side": "Blocked"},
                          lighting=dict(default="night", conditions=["night"]))
            meta.write_text(json.dumps(mapped))
            with PhysBooth(**options, actor=None, initial_viewport="side") as env:
                self.assertEqual(env.validate(blender=True).initial_viewports, ("default", "side"))
                record = env.attach(Recorder(root / "mapped"))
                obs = env.reset()
                self.assertEqual(obs.scene_options, env.planner.scene_options)
                self.assertEqual(obs.scene_options.initial_viewport, "side")
                self.assertEqual(obs.scene_options.lighting_condition, "night")
                self.assertNotIn("Blocked", repr(obs.scene_options))
                self.assertNotIn("initial_viewport", env.available_actions())
            cfg = json.loads((record.path / "manifest.json").read_text())["config"]
            self.assertEqual(cfg["initial_viewport"], "side")
            self.assertNotIn("camera_name", cfg)
            self.assertTrue(replay(record.path, root / "semantic", assets=root)["metadata_match"])
            mapped["initial_viewports"] = {"default": "Blocked", "side": "Front"}
            meta.write_text(json.dumps(mapped))
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                replay(record.path, root / "remapped", assets=root)
