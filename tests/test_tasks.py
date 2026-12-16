import os
from pathlib import Path
import unittest

from physbooth import (
    PhysBooth,
    Task,
    Equipment,
    ObservationPolicy,
    SimulationError,
)
from physbooth.permissions import schemas, prepare_action, REQUIRES
from physbooth.protocol import ACTIONS
from physbooth.tasks import PRESETS

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "single_light.yaml"


def context(task, kit="portrait", obs="photographic", deployed=None):
    return (
        Task.parse(task),
        ObservationPolicy(obs),
        Equipment.parse(kit).resolve("full_frame"),
        "genesis9",
        ["right_elbow", "right_thumb1", "pelvis"],
        deployed or {},
    )


class PolicyTests(unittest.TestCase):
    def test_every_action_has_a_policy(self):
        self.assertEqual(set(REQUIRES), ACTIONS)
        for name in PRESETS:
            t = Task.parse(name)
            self.assertEqual(t.to_dict(), Task.parse(t.to_dict()).to_dict())
            self.assertTrue(schemas(*context(name)))

    def test_support_permission(self):
        for name, retarget, expected in (
            ("staging_only", True, True),
            ("staging_only", False, False),
            (Task(controllable=["actor.hands"]), True, False),
        ):
            spec = schemas(*context(name), retarget=retarget)["set_pose"]["properties"][
                "pose"
            ]
            self.assertEqual("support" in spec["properties"], expected)
            self.assertEqual("smplx" in spec["properties"], expected)

    def test_mixed_controls(self):
        t = Task(
            controllable=["camera.position", "actor.hands", "flash.sync", "motion.roll"]
        )
        ctx = context(t)
        tools = schemas(*ctx)
        self.assertIn("truck", tools)
        for name in (
            "orbit",
            "zoom",
            "dolly_zoom",
            "set_camera_mode",
            "set_subject_gaze_to_camera",
        ):
            self.assertNotIn(name, tools)
        self.assertEqual(set(tools["set_camera_flash"]["properties"]), {"sync"})
        self.assertEqual(
            set(tools["set_exposure_motion"]["properties"]),
            {"enabled", "roll_delta_deg"},
        )
        for pose in (
            {"joints": {"right_elbow": [0, 0, 0]}},
            {"yaw_deg": 20},
            {"target_uv": [0.1, 0.1]},
        ):
            with self.assertRaises(ValueError):
                prepare_action(dict(action="set_pose", params={"pose": pose}), *ctx)
        prepare_action(
            dict(
                action="set_pose",
                params={"pose": {"joints": {"right_thumb1": [0, 10, 0]}}},
            ),
            *ctx,
        )

    def test_equipment_boundaries(self):
        tools = schemas(*context("joint", "smartphone"))
        for name in ("zoom", "dolly_zoom"):
            self.assertIn(name, tools)
        for name in ("set_aperture", "set_light"):
            self.assertNotIn(name, tools)
        self.assertNotIn("zoom_delta_mm", tools["set_exposure_motion"]["properties"])
        ctx = context("lighting_only")
        self.assertNotIn(
            "three_point",
            schemas(*ctx)["apply_lighting_preset"]["properties"]["preset"]["enum"],
        )
        with self.assertRaises(ValueError):
            prepare_action(
                dict(action="set_light", params=dict(device_id="fill", energy=90)), *ctx
            )
        with self.assertRaises(ValueError):
            Equipment(lights=[dict(id="key", type="area")] * 2)

    def test_read_only_meter_and_rgb(self):
        ctx = context("composition_only")
        prepare_action(
            dict(action="camera_meter_uv", params=dict(uv_point=[0.5, 0.5])), *ctx
        )
        with self.assertRaises(ValueError):
            prepare_action(
                dict(
                    action="camera_meter_uv",
                    params=dict(uv_point=[0.5, 0.5], adjust_exposure=True),
                ),
                *ctx,
            )
        self.assertFalse(
            any(
                n.startswith("camera_meter")
                for n in schemas(*context("joint", obs="rgb_only"))
            )
        )
        self.assertFalse(hasattr(PhysBooth().planner, "set_task"))

    def test_fail_closed(self):
        for config in (
            dict(automatic=["camera.position"]),
            dict(controllable=["lighting.invalid"]),
            dict(camera="fixed", controllable=["camera.position"]),
        ):
            with self.assertRaises(ValueError):
                Task(**config)

    def test_planning_limits_are_external(self):
        self.assertNotIn("budget", Task().to_dict())
        legacy = {"budget": {"max_steps": 1}}
        with self.assertRaisesRegex(TypeError, "budget"):
            PhysBooth(**legacy)
        with self.assertRaisesRegex(ValueError, "budget"):
            Task(**legacy)
        with self.assertRaisesRegex(ValueError, "budget"):
            PhysBooth.from_config(legacy)


@unittest.skipUnless(
    os.environ.get("PHYSBOOTH_TEST_BLENDER") == "1", "requires Blender"
)
class WorkerTests(unittest.TestCase):
    def test_restricted_lighting(self):
        with PhysBooth.from_config(
            EXAMPLE, width=128, samples=1, final_samples=1
        ) as env:
            start = env.reset()
            self.assertEqual(set(env.deployed_devices), {"key"})
            cp = env.save_state()
            self.assertEqual(
                set(env.action_schemas()["set_light"]["properties"]),
                {"device_id", "energy", "distance", "azimuth", "elevation"},
            )
            for fn in (
                lambda: env.camera.zoom(55),
                lambda: env.lighting.remove("key"),
                lambda: env.lighting.set_light("key", color_temperature=5300),
                lambda: env.lighting.adjust_group(brightness_delta_ev=2),
            ):
                with self.assertRaises(SimulationError):
                    fn()
            self.assertEqual(env.usage["steps"], 0)
            env.lighting.set_light("key", energy=50, azimuth=30)
            after = env.shoot()
            for k in (
                "iso",
                "f_stop",
                "shutter_seconds",
                "focus_distance",
                "focal_length_mm",
            ):
                self.assertEqual(start.camera[k], after.camera[k])
            env.set_task(Task(controllable=["actor.pose"]))
            with self.assertRaises(SimulationError):
                env.restore_state(cp)
            env.release_state(cp)
            env.actor.set_pose({"joints": {"right_elbow": [0, 0, 10]}})
            env.actor.set_pose({"joints": {"right_elbow": [0, 0, 20]}})
            self.assertEqual(env.usage["steps"], 3)
            self.assertEqual(env.task_usage["steps"], 2)

    def test_rgb_and_usage(self):
        with PhysBooth(
            width=128,
            samples=1,
            observation="rgb_only",
            task="viewpoint_only",
            final_samples=1,
        ) as env:
            obs = env.reset()
            self.assertFalse(obs.camera)
            cp = env.save_state()
            cp2 = env.save_state()
            self.assertEqual(env.usage["checkpoints"], 2)
            env.release_state(cp2)
            self.assertIsNone(env.camera.truck(0.1))
            env.restore_state(cp)
            env.camera.truck(0.1)
            self.assertAlmostEqual(env.usage["camera_travel_m"], 0.2)
            preview = env.step(
                [dict(action="pan", params=dict(direction="left", degree=2))]
            )
            self.assertFalse(preview.results)
            self.assertFalse(preview.camera)
            env.shoot()
            counts = env.planner.usage
            self.assertEqual(counts["captures"], 3)
            counts["captures"] = 0
            self.assertEqual(env.usage["captures"], 3)
            env.release_state(cp)
            self.assertEqual(env.usage["checkpoints"], 0)
            self.assertIsNone(env.planner.camera.pedestal(-2))
            self.assertNotIn("camera_travel_m", env.planner.usage)
