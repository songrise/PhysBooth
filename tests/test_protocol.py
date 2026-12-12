import unittest

from physbooth import PhysBooth, action_schemas
from physbooth.protocol import validate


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
