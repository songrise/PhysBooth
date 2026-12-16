import unittest

from physbooth import PhysBooth, action_schemas
from physbooth.action_registry import ACTION_REGISTRY, ActionSpec
from physbooth.protocol import validate
from physbooth.tasks import FIELDS
from physbooth._engine.camera_transaction import CAMERA_ACTIONS, SETTING_ACTIONS
from physbooth._engine.execution_contract import CAMERA_GEOMETRY_ACTIONS, camera_action_segments


class ActionRegistryTests(unittest.TestCase):
    def test_declarations(self):
        schemas = action_schemas()
        self.assertEqual([spec.name for spec in ACTION_REGISTRY], list(schemas))
        for spec in ACTION_REGISTRY:
            with self.subTest(action=spec.name):
                self.assertTrue(spec.name.isidentifier() and not spec.name.startswith("_"))
                keys = [field.removesuffix("?") for field in spec.fields.split()]
                self.assertEqual(keys, list(schemas[spec.name]["properties"]))
                self.assertTrue(all(k.isidentifier() for k in keys))
                self.assertLessEqual(set(spec.requires.split()), set(FIELDS))
                self.assertLessEqual(set(spec.modes), {"A", "M", "S"})
                self.assertIn(spec.transaction, ("full", "camera", "camera_settings"))
                if spec.batchable:
                    self.assertEqual(spec.transaction, "camera")
                if spec.check_light_placement:
                    self.assertEqual(spec.transaction, "full")

    def test_undo_and_metering_boundaries(self):
        self.assertEqual(ActionSpec("new_action").transaction, "full")
        self.assertLess(SETTING_ACTIONS, CAMERA_ACTIONS)
        self.assertLess(CAMERA_GEOMETRY_ACTIONS, CAMERA_ACTIONS)
        self.assertIn("set_exposure_motion", SETTING_ACTIONS)
        self.assertNotIn("set_subject_gaze_to_camera", CAMERA_ACTIONS)
        self.assertIn("rule_of_thirds", CAMERA_ACTIONS)
        actions = [{"action": name} for name in (
            "pan", "zoom", "rule_of_thirds", "dolly", "camera_meter_spot", "pan", "roll"
        )]
        self.assertEqual(list(camera_action_segments(actions)), [
            (True, actions[:2]), (False, actions[2:3]), (False, actions[3:4]),
            (False, actions[4:5]), (True, actions[5:]),
        ])


class ProtocolTests(unittest.TestCase):
    def test_actor(self):
        body = [[0, 0, 0] for _ in range(21)]
        validate(
            [
                dict(
                    action="set_pose",
                    params=dict(pose=dict(body_pose=body, target_uv=[0.2, 0.6])),
                )
            ]
        )
        for pose in [
            {},
            {"target_uv": [-0.1, 0.2]},
            {"joints": {"head": [0, 0, True]}},
            {"body_pose": body[:-1]},
            {"joints": {}, "body_pose": body},
            {"collision": "true"},
            {"object_name": "Cube"},
        ]:
            with self.subTest(pose=pose), self.assertRaises(ValueError):
                validate([dict(action="set_pose", params={"pose": pose})])

    def test_closed_actions(self):
        specs = action_schemas()
        specs["zoom"]["properties"].clear()
        validate([dict(action="zoom", params={"focal_length": 50})])
        for name, args in [
            ("exec", {}),
            ("zoom", {"focal_length": float("nan")}),
            ("zoom", {"focal_length": 50, "collection_name": "foo"}),
            ("set_light", {"energy": 30}),
        ]:
            with self.subTest(action=name), self.assertRaises(ValueError):
                PhysBooth().apply([dict(action=name, params=args)])
