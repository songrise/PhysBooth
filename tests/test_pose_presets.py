"""Host-only catalog checks and optional integration with the installed gallery."""

from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile
import unittest

from physbooth import (
    Equipment, ObservationPolicy, PhysBooth, Recorder, RequestError,
    SceneCatalog, SceneError, ShotPreset, SimulationError, Task, replay,
)
from physbooth.permissions import prepare_action, schemas
from physbooth.protocol import validate


SCENE = "neon_convenience_store"
POSE = "catching_rain"
PROPS = ["red_umbrella"]
PORTABLE = (
    "beach_ball", "binoculars", "copper_mug", "dumbbell", "folding_fan", "graduation_cap",
    "open_book", "paper_airplane", "pinwheel", "red_scarf", "red_umbrella", "school_backpack",
)
ACTION = "apply_pose_preset"
ASSETS = Path(__file__).resolve().parents[1] / "assets"


def action(preset=POSE, props=()):
    return dict(action=ACTION, params=dict(preset=preset, props=props))


class PoseLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("scenes/manifests", "poses", "props", "anchors"):
            (self.root / name).mkdir(parents=True)
        self.catalog = SceneCatalog(self.root)
        for path in (ASSETS / "poses").glob("*.json"):
            (self.root / "scenes" / f"{path.stem}.blend").write_bytes(b"fixture")
            manifest = Path("scenes/manifests") / path.name
            (self.root / manifest).write_bytes((ASSETS / manifest).read_bytes())
            (self.root / "poses" / path.name).write_bytes(path.read_bytes())
        for folder in ("props", "anchors"):
            for path in (ASSETS / folder).iterdir():
                (self.root / folder / path.name).write_bytes(path.read_bytes())

    def test_installed_examples(self):
        import gzip
        from physbooth._engine.rig_profiles import MIXAMO_BONES
        poses = {s.id: self.catalog.options(s.id) for s in self.catalog.list()}
        self.assertEqual(poses[SCENE].initial_poses, (POSE,))
        self.assertEqual(poses[SCENE].props, PORTABLE)
        self.assertFalse(self.catalog.options(SCENE, actor="YBot").initial_poses)
        for scene, opts in poses.items():
            self.assertNotIn("location", json.dumps(asdict(opts)))
            data = json.loads((self.root / "poses" / f"{scene}.json").read_text())
            self.assertNotIn("props", data)
            self.assertEqual("paper_boat" in opts.props, scene == "moroccan_riad")
            self.assertTrue(set(PORTABLE) <= set(opts.props))
            for pose in data["poses"].values():
                self.assertNotIn("viewport", pose)
                self.assertNotIn("props", pose)
                self.assertLessEqual(pose["joints"].keys(), MIXAMO_BONES.keys())
            for prop in opts.props:
                meta = json.loads((self.root / "props" / f"{prop}.json").read_text())
                binding = meta.get("bindings", {}).get("XBot", {})
                if "joint" in binding:
                    self.assertIn(binding["joint"], MIXAMO_BONES)
                self.assertLessEqual(binding.get("joints", {}).keys(), MIXAMO_BONES.keys())
                with gzip.open(self.root / "props" / f"{prop}.json.gz") as stream:
                    self.assertTrue(json.load(stream)["parts"])
            for name, shot in self.catalog.shot_presets(scene).items():
                self.assertIn(shot.initial_viewport, opts.initial_viewports)
                self.assertNotIn(name, repr(opts))
                env = PhysBooth.from_preset(shot, assets=self.root)
                self.assertEqual(env.initial_viewport, shot.initial_viewport)
                self.assertNotIn("shots", asdict(env.planner.scene_options))

    def test_portable_props_without_pose_library(self):
        (self.root / "poses").rename(self.root / "no_poses")
        for scene in ("studio", SCENE, "record_shop"):
            env = PhysBooth(scene, actor="XBot", props=["red_scarf", "red_umbrella"], assets=self.root)
            self.assertEqual(env.scene_options.initial_poses, ())
            self.assertEqual(env.scene_options.props, PORTABLE)
            self.assertEqual(self.catalog.options(scene, actor="YBot").props, ())
            self.assertNotIn("right_wrist", repr(env.planner.scene_options))
        (self.root / "props/red_umbrella.json.gz").unlink()
        self.assertEqual(self.catalog.options(SCENE).props, tuple(p for p in PORTABLE if p != "red_umbrella"))

    def test_scene_grips(self):
        for scene, name, prop in (
            ("afterhours_bar", "copper_toast", "copper_mug"),
            ("alpine_village", "mountain_watch", "binoculars"),
            ("american_classroom", "first_flight", "paper_airplane"),
            ("amusement_park", "fairground_breeze", "pinwheel"),
            ("chinese_street", "summer_stroll", "folding_fan"),
            ("corner_bookstore", "window_reading", "open_book"),
            ("mediterranean_beach", "beach_day", "beach_ball"),
            ("modern_gym", "strength_training", "dumbbell"),
        ):
            with self.subTest(scene=scene):
                shot = self.catalog.shot_presets(scene)[name]
                self.assertEqual(shot.props, (prop,))
                self.assertIn(shot.initial_pose, self.catalog.options(scene, actor="XBot").initial_poses)
                with self.assertRaises(SceneError) as error:
                    _ = PhysBooth.from_preset(shot, props=[prop, "red_umbrella"], assets=self.root).scene_options
                self.assertEqual(error.exception.code, "PROP_CONFLICT")

    def test_scene_variants(self):
        for scene, names in (
            ("chinese_street", {"summer_stroll", "after_school"}),
            ("subway_platform", {"farewell", "last_train"}),
        ):
            self.assertTrue(names <= self.catalog.shot_presets(scene).keys())

    def test_environment_shots_without_actor(self):
        for scene, name, prop in (
            ("attic_art_studio", "color_study", "paint_box"),
            ("lakeside_cabin", "quiet_cast", "fishing_kit"),
            ("victorian_parlor", "next_move", "chess_table"),
            ("violet_car", "road_trip", "leather_suitcase"),
            ("school_corridor", "hallway_dribble", "soccer_ball"),
            ("subway_platform", "last_train", "rolling_suitcase"),
            ("vintage_natatorium", "pool_break", "swim_ring"),
        ):
            with self.subTest(scene=scene):
                shot = self.catalog.shot_presets(scene)[name]
                self.assertEqual(shot.props, (prop,))
                env = PhysBooth.from_preset(shot, actor=None, initial_pose=None, assets=self.root)
                self.assertEqual(env.scene_options.props, (prop,))
                self.assertEqual(env.scene_options.initial_poses, ())

    def test_graduation_cap_leaves_hands_free(self):
        shot = self.catalog.shot_presets("yearbook_studio")["graduation_day"]
        self.assertEqual(shot.props, ("graduation_cap",))
        env = PhysBooth.from_preset(shot, props=[*shot.props, "red_umbrella"], assets=self.root)
        self.assertIn("graduation_cap", env.scene_options.props)

    def test_environment_anchor_is_independent_of_pose_and_actor(self):
        scene = "moroccan_riad"
        (self.root / "poses" / f"{scene}.json").unlink()
        env = PhysBooth(scene, actor=None, props=["paper_boat"], assets=self.root)
        self.assertEqual(env.scene_options.props, ("paper_boat",))
        self.assertEqual(self.catalog.options(scene, actor="YBot").props, ("paper_boat",))
        self.assertNotIn("pool_surface", repr(env.planner.scene_options))
        path = self.root / "anchors" / f"{scene}.json"
        data = json.loads(path.read_text())
        path.write_text(json.dumps(dict(data, scene_version="99.0.0")))
        with self.assertRaises(SceneError) as error:
            _ = env.scene_options
        self.assertEqual(error.exception.code, "INVALID_SCENE_ANCHORS")
        path.unlink()
        with self.assertRaises(SceneError) as error:
            _ = env.scene_options
        self.assertEqual(error.exception.code, "PROP_UNAVAILABLE")

    def test_conflicts_are_checked_only_on_selection(self):
        path = self.root / "props/red_scarf.json"
        data = json.loads(path.read_text())
        data["bindings"]["XBot"]["joint"] = "right_elbow"
        path.write_text(json.dumps(data))
        env = PhysBooth(SCENE, actor="XBot", props=PROPS, assets=self.root)
        self.assertEqual(env.scene_options.props, PORTABLE)
        both = ["red_scarf", "red_umbrella"]
        with self.assertRaises(SceneError) as error:
            _ = PhysBooth(SCENE, actor="XBot", props=both, assets=self.root).scene_options
        self.assertEqual(error.exception.code, "PROP_CONFLICT")
        with self.assertRaises(RequestError) as denied:
            prepare_action(dict(action="set_props", params=dict(props=both)),
                           Task.parse("staging_only"), ObservationPolicy.PHOTOGRAPHIC,
                           Equipment.parse("portrait").resolve("full_frame"), "mixamo", [], {},
                           props=env._resolve_scene().props)
        self.assertEqual(denied.exception.code, "PROP_CONFLICT")
        data["bindings"]["XBot"]["offset_m"] = [0, 0, float("nan")]
        path.write_text(json.dumps(data))
        with self.assertRaises(SceneError) as error:
            self.catalog.options(SCENE)
        self.assertEqual(error.exception.code, "INVALID_PROP_LIBRARY")

    def test_independent_choices(self):
        piano = self.catalog.shot_presets("record_shop")["piano_recital"]
        self.assertEqual(piano.initial_viewport, "piano_corner")
        plain = PhysBooth("record_shop", actor="XBot", initial_pose="playing_piano", assets=self.root)
        self.assertEqual(plain.initial_viewport, "default")
        changed = PhysBooth.from_preset(piano, initial_viewport="default", assets=self.root)
        self.assertEqual(changed.initial_viewport, "default")
        self.assertEqual(changed._description(), plain._description())
        shot = self.catalog.shot_presets(SCENE)["rain_portrait"]
        self.assertEqual(shot, ShotPreset(SCENE, "XBot", initial_pose=POSE, props=PROPS))
        without = PhysBooth.from_preset(shot, props=[], assets=self.root)
        self.assertEqual(without._description()["initial_state"], [action(props=[])])
        prop_only = PhysBooth.from_preset(shot, initial_pose=None, assets=self.root)
        self.assertEqual(prop_only._description()["initial_state"],
                         [{"action": "set_props", "params": {"props": PROPS}}])
        self.assertEqual(shot.props, tuple(PROPS))
        self.assertEqual(self.catalog.shot_presets("studio"), {})

    def test_bad_shot_cannot_create_a_viewport(self):
        path = self.root / "poses" / f"{SCENE}.json"
        data = json.loads(path.read_text())
        data["shots"]["rain_portrait"]["initial_viewport"] = "ghost"
        path.write_text(json.dumps(data))
        self.assertEqual(self.catalog.options(SCENE).initial_viewports, ("default",))
        with self.assertRaises(SceneError) as error:
            self.catalog.shot_presets(SCENE)
        self.assertEqual(error.exception.code, "INVALID_SHOT_PRESET")

    def test_config_and_optional_library(self):
        cfg = dict(scene=SCENE, actor="XBot", initial_pose=POSE, props=PROPS,
                   task="composition_only", initial_state=[dict(action="zoom", params={"focal_length": 42})])
        env = PhysBooth.from_config(cfg, assets=self.root)
        self.assertEqual(env._description()["initial_state"], [action(props=PROPS), *cfg["initial_state"]])
        self.assertEqual(env.scene_options, self.catalog.options(SCENE))
        (self.root / "props").rename(self.root / "unmounted")
        self.assertEqual(self.catalog.options(SCENE).props, ())
        self.assertEqual(self.catalog.options(SCENE).initial_poses, (POSE,))
        with self.assertRaises(SceneError) as error:
            _ = env.scene_options
        self.assertEqual(error.exception.code, "PROP_UNAVAILABLE")
        other = PhysBooth(SCENE, actor="YBot", initial_pose=POSE, assets=self.root)
        with self.assertRaises(SceneError) as error:
            _ = other.scene_options
        self.assertEqual(error.exception.code, "POSE_UNAVAILABLE")

    def test_invalid_requests(self):
        with self.assertRaises(ValueError):
            PhysBooth(initial_pose=POSE, initial_placement="standing")
        with self.assertRaises(SceneError) as error:
            _ = PhysBooth(actor=None, props=PROPS, assets=self.root).scene_options
        self.assertEqual(error.exception.code, "PROP_UNAVAILABLE")
        for value in (PROPS * 2, "umbrella", [[0]], None):
            with self.assertRaises(RequestError):
                validate([action(props=value)])
        path = self.root / "poses" / f"{SCENE}.json"
        data = json.loads(path.read_text())
        for bad in (dict(data, scene="record_shop"), dict(data, scene_version="2.0.0"),
                    dict(data, poses={"../path": data["poses"][POSE]})):
            path.write_text(json.dumps(bad))
            with self.assertRaises(SceneError):
                self.catalog.options(SCENE)

    def test_live_schema_and_permissions(self):
        available = {POSE: {}, "other": {}}

        def context(task):
            return (Task.parse(task), ObservationPolicy.PHOTOGRAPHIC,
                    Equipment.parse("portrait").resolve("full_frame"), "mixamo", ["pelvis"], {})
        ctx = context("staging_only")
        self.assertNotIn(ACTION, schemas(*ctx))
        live = schemas(*ctx, presets=available, props=PROPS, placed=False)
        self.assertEqual(live[ACTION]["properties"]["preset"]["enum"], [POSE, "other"])
        for task in ("pose_only", "composition_only", "lighting_only"):
            fixed = schemas(*context(task), presets=available, props=PROPS)
            self.assertNotIn(ACTION, fixed)
            self.assertNotIn("set_props", fixed)
        prepare_action(action(props=PROPS), *ctx, presets=available, props=PROPS, placed=False)
        with self.assertRaises(RequestError) as error:
            prepare_action(action("other", ["paper_boat"]), *ctx, presets=available, props=PROPS)
        self.assertEqual(error.exception.code, "PROP_UNAVAILABLE")


@unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_PRESETS") == "1", "requires Blender and gallery assets")
class LivePresetTests(unittest.TestCase):
    def test_branch_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = dict(width=256, samples=3, preview_preset="draft",
                            simulation=dict(handheld_blur=False, noise=False),
                            device=os.getenv("PHYSBOOTH_TEST_DEVICE", "cpu"))
            with PhysBooth(SCENE, actor="XBot", **settings) as env:
                rec = env.attach(Recorder(Path(tmp) / "record", images="all"))
                env.reset()
                self.assertIn(ACTION, env.available_actions())
                self.assertNotIn("orbit", env.available_actions())
                result = env.planner.actor.preset(POSE, props=PROPS)
                self.assertEqual(result["props"], PROPS)
                self.assertIn("orbit", env.available_actions())
                env.camera.zoom(40)
                before = env.observe()
                checkpoint = env.save_state()
                self.assertEqual(env.actor.preset(POSE)["props"], PROPS)
                self.assertEqual(env.actor.set_props([])["props"], [])
                without = env.observe()
                self.assertNotEqual(before.image.tobytes(), without.image.tobytes())
                with self.assertRaises(SimulationError) as rejected:
                    env.actor.preset(POSE, props=["paper_boat"])
                self.assertEqual(rejected.exception.code, "PROP_UNAVAILABLE")
                with self.assertRaises(SimulationError) as invalid_zoom:
                    env.apply([action(props=PROPS), dict(action="zoom", params={"focal_length": 999})])
                self.assertEqual(invalid_zoom.exception.action_index, 1)
                self.assertEqual(invalid_zoom.exception.code, "OUT_OF_RANGE")
                self.assertEqual(env.observe().camera["focal_length_mm"], 40)
                env.restore_state(checkpoint)
                restored = env.observe()
                self.assertEqual(restored.camera["focal_length_mm"], 40)
                self.assertNotEqual(restored.image.tobytes(), without.image.tobytes())
            self.assertTrue(replay(rec.path, Path(tmp) / "replay")["metadata_match"])
