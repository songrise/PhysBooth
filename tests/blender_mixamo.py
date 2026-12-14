"""No-render checks. Run in Blender with PHYSBOOTH_ASSETS pointing at the Bot library."""

import os
from pathlib import Path
import sys
import unittest

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.manager import Manager
from physbooth.pose import BODY, FINGERS, SMPLXPose


class MixamoTests(unittest.TestCase):
    def test_bots(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        library = Path(os.environ["PHYSBOOTH_ASSETS"]) / "human"
        for name in ("XBot", "YBot"):
            with self.subTest(actor=name):
                config = dict(
                    actor=name,
                    actor_file=str(library / (name + ".blend")),
                    camera_name="MainCamera",
                    equipment={"settings": {}},
                    seed=0,
                    width=128,
                    device="cpu",
                    support_version=3,
                    correction=dict(anatomical=False, collision=False, contact=True),
                )
                actor = Manager(config, fresh=True).actor
                self.assertEqual(actor.kind, "mixamo")
                self.assertIsNone(actor.rig.animation_data)
                expected = {"pelvis", *BODY}
                expected.update(s + f for s in ("left_", "right_") for f in FINGERS)
                self.assertEqual(set(actor.joints), expected)
                self.assertAlmostEqual(actor._lowest_z(), 0, places=4)
                if name == "YBot":
                    mat = next(
                        o for o in actor.owner.objects if o.name == "Alpha_Surface"
                    ).active_material
                    rgb = (
                        mat.node_tree.nodes["Principled BSDF"]
                        .inputs["Base Color"]
                        .default_value
                    )
                    self.assertGreater(rgb[2], max(rgb[:2]))
                actor.set_pose(
                    {"joints": {"left_elbow": [30, 0, 0], "right_index1": [10, 0, 0]}}
                )
                actor.scene.frame_set(12)
                self.assertAlmostEqual(
                    actor.joints["left_elbow"].rotation_quaternion.angle,
                    0.523599,
                    places=5,
                )
                if not os.getenv("PHYSBOOTH_SMPLX_DATA") or not os.getenv(
                    "PHYSBOOTH_ROKOKO_ADDON"
                ):
                    continue
                angles = [(0, 0, 0)] * len(BODY)
                angles[BODY.index("left_shoulder")] = (0, 0, 0.8)
                pose = SMPLXPose(body_pose=angles, translation=(0, 0, 1.35))
                actor.set_pose({"smplx": pose.to_dict(), "support": "standing"})
                self.assertAlmostEqual(actor._lowest_z(), 0, places=4)

                def joint(key):
                    return actor.rig.matrix_world @ actor.joints[key].head

                self.assertGreater(
                    joint("left_wrist").z, joint("left_shoulder").z + 0.2
                )
                self.assertEqual(actor.scene.frame_current, 12)
                actor.set_pose({"smplx": pose.to_dict(), "support": "none"})
                self.assertAlmostEqual(joint("pelvis").z, 1.35, places=4)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(MixamoTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Bot compatibility failed")
