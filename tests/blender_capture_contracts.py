"""No-render regressions. Use Blender --background --factory-startup -Y.

The YBot control requires PHYSBOOTH_ASSETS. All changes are in memory only.
"""

from copy import deepcopy
import inspect
import math
import os
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine import camera_exposure_motion as motion
from physbooth._engine import camera_meter_target as meter
from physbooth._engine.camera_motion import scene_time
from physbooth._engine.camera_tools import CameraWrapper
from physbooth._engine.environment_lighting import bind_lighting
from physbooth._engine.manager import Manager
from physbooth._engine.scene_geometry import SceneGeometry
from physbooth.catalog import SceneError


def collection(parent, name):
    child = bpy.data.collections.new(name)
    parent.children.link(child)
    return child


class ActionBindingTests(unittest.TestCase):
    def test_worker_handlers(self):
        from physbooth._engine.actor import Actor
        from physbooth._engine.photographer_api import PhotographerAPI
        from physbooth._engine.pose_presets import apply_preset
        from physbooth.protocol import action_schemas

        # Mirror Session.action without invoking a render.
        for name, schema in action_schemas().items():
            with self.subTest(action=name):
                if name in ("apply_pose_preset", "set_props"):
                    handler, args = apply_preset, (None, None)
                else:
                    owner = Actor if name == "set_pose" else PhotographerAPI
                    handler, args = getattr(owner, name), (None,)
                for fields in (schema["required"], schema["properties"]):
                    inspect.signature(handler).bind(*args, **dict.fromkeys(fields))


class SceneChecks(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.owner = collection(self.scene.collection, "Actor")
        self.geometry = SceneGeometry(self.scene, self.owner, [])
        data = bpy.data.cameras.new("Optics")
        self.cam = bpy.data.objects.new("Camera", data)
        self.scene.collection.objects.link(self.cam)
        self.scene.camera = self.cam
        self.cam.location.z = 4
        bpy.ops.mesh.primitive_plane_add(size=5)
        self.floor = bpy.context.object
        bpy.context.view_layer.update()

    def test_camera_rotation_binding(self):
        def assert_pose(actual, expected):
            for a, b in zip(actual, expected):
                self.assertLess((a - b).length, 2e-6)

        cam = self.cam
        attitude = Euler((1.4, 0.05, -1.65)).to_quaternion()
        for mode in ("QUATERNION", "AXIS_ANGLE", "ZYX"):
            with self.subTest(mode=mode):
                cam.location = (1, -2, 3)
                cam.scale = (0.75, 1.2, 1.35)
                cam.rotation_mode = "XYZ"
                cam.rotation_euler = (0, 0, 0)
                cam.rotation_mode = mode
                if mode == "QUATERNION":
                    cam.rotation_quaternion = attitude
                elif mode == "AXIS_ANGLE":
                    cam.rotation_axis_angle = (attitude.angle, *attitude.axis)
                else:
                    cam.rotation_euler = attitude.to_euler(mode)
                bpy.context.view_layer.update()
                before = cam.matrix_world.copy()
                pose = before.normalized()
                wrapper = CameraWrapper(camera_obj=cam)
                bpy.context.view_layer.update()
                self.assertEqual(cam.rotation_mode, "ZYX" if mode == "ZYX" else "XYZ")
                assert_pose(cam.matrix_world, before)
                assert_pose(wrapper.matrix_world, pose)

                saved = wrapper.get_state_dict()
                wrapper.truck(0.1, apply=True)
                wrapper.pan(8, apply=True)
                bpy.context.view_layer.update()
                expected = pose @ Matrix.Translation((0.1, 0, 0)) @ Matrix.Rotation(
                    math.radians(-8), 4, "Y"
                )
                assert_pose(cam.matrix_world.normalized(), expected)
                assert_pose(wrapper.sync().matrix_world, expected)
                wrapper.set_state_dict(saved).apply()
                bpy.context.view_layer.update()
                assert_pose(cam.matrix_world, before)

    def lighting(self):
        root = collection(self.scene.collection, "PB_Lighting")
        root["pb_binding"] = "pb_collections_v1"
        root["pb_default"] = "day"
        common = collection(root, "PB_Common")
        day = collection(root, "PB_Day")
        night = collection(root, "PB_Night")
        for group in (day, night):
            group["pb_world"] = bpy.data.worlds.new(group.name)
        self.scene.world = day["pb_world"]
        tree = bpy.data.node_groups.new("Lighting", "ShaderNodeTree")
        root["pb_shader"] = tree
        node = tree.nodes.new("ShaderNodeValue")
        node.name = "PB_DayFactor"
        node.outputs[0].default_value = 1
        return common, day, night, node

    def test_environment_switch(self):
        common, day, night, node = self.lighting()
        for selection, active, inactive in (("day", day, night), ("night", night, day)):
            bind_lighting(self.scene, selection, "day")
            self.assertFalse(active.hide_render or active.hide_viewport or common.hide_render)
            self.assertTrue(inactive.hide_render and inactive.hide_viewport)
            self.assertEqual(self.scene.world, active["pb_world"])
            self.assertEqual(node.outputs[0].default_value, float(selection == "day"))

    def test_hidden_shared_lighting(self):
        common, day, night, node = self.lighting()
        root = bpy.context.view_layer.layer_collection.children["PB_Lighting"]
        for obj, attr in ((common, "hide_render"), (common, "hide_viewport"),
                          (root.children["PB_Common"], "exclude"),
                          (root.children["PB_Night"], "hide_viewport"),
                          (root, "exclude")):
            with self.subTest(group=obj.name, attr=attr):
                setattr(obj, attr, True)
                try:
                    with self.assertRaises(SceneError) as caught:
                        bind_lighting(self.scene, "night", "day")
                    self.assertEqual(caught.exception.code, "INVALID_LIGHTING_BINDING")
                    self.assertEqual(self.scene.world, day["pb_world"])
                    self.assertEqual(node.outputs[0].default_value, 1)
                    self.assertFalse(day.hide_render or night.hide_render)
                finally:
                    setattr(obj, attr, False)

    def test_hidden_storage_and_transformed_instances(self):
        storage = collection(self.scene.collection, "Storage")
        storage.hide_render = True
        source = collection(storage, "Shelf")
        source.objects.link(self.floor)
        self.scene.collection.objects.unlink(self.floor)
        for x in (3, 6):
            instance = bpy.data.objects.new("Copy", None)
            self.scene.collection.objects.link(instance)
            instance.instance_type = "COLLECTION"
            instance.instance_collection = source
            instance.location.x = x
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        for query in (self.geometry.support_surfaces, self.geometry.lighting_obstacles):
            rows = list(query(graph, None))
            self.assertEqual(sorted(o.matrix_world.translation.x for o in rows), [3, 6])
            self.assertTrue(all(o.source == self.floor for o in rows))

    def test_locked_target_moves_then_hides(self):
        ref = meter.make_reference(self.scene, "spot", (.5, .5))
        self.assertIsNotNone(ref["anchor"], ref)
        state = dict(mode="A", locked_ev100=7.0, ae_lock_enabled=True,
                     locked_meter_reference=ref)
        original = deepcopy(state)

        def locate():
            result = meter.camera_meter_selection(self.scene, state, {})
            self.assertEqual(state, original)
            self.assertEqual(result["method"], "spot")
            return result

        self.cam.location.x = .30
        bpy.context.view_layer.update()
        moved = locate()["uv_point"][0]
        self.assertLess(moved, .5)
        self.cam.data.lens *= 1.35
        bpy.context.view_layer.update()
        self.assertLess(locate()["uv_point"][0], moved)
        bpy.ops.mesh.primitive_cube_add(size=.5, location=(.15, 0, 2))
        bpy.context.view_layer.update()
        self.assertEqual(locate()["reason"], "occluded")
        bpy.context.object.hide_render = True
        bpy.context.view_layer.update()
        self.assertTrue(locate()["available"])
        self.cam.location.x = 9
        bpy.context.view_layer.update()
        self.assertEqual(locate()["reason"], "outside_frame")

    def test_temporary_camera_failure_and_repeated_success(self):
        cam = self.cam
        cam.data.lens = 38
        cam.data.keyframe_insert(data_path="lens", frame=1)
        self.scene.frame_set(11, subframe=.125)
        def snapshot():
            return (self.scene.camera, cam.matrix_world.copy(), cam.data.lens,
                    cam.data.animation_data.action, scene_time(self.scene),
                    len(bpy.data.actions), len(bpy.data.objects), len(bpy.data.cameras),
                    self.floor.cycles.use_motion_blur)
        original = snapshot()
        request = dict(nominal_matrix=[list(row) for row in cam.matrix_world],
                       focal_length_exposure_mm=[35., 38.], shutter_seconds=.125,
                       scene_time=scene_time(self.scene),
                       state=dict(motion.default_state(), enabled=True, zoom_delta_mm=3,
                                  roll_delta_deg=-20, tilt_delta_deg=5, pan_delta_deg=8))
        for animated in (False, True):
            request["authored_scene_motion"] = animated
            for fail in (True, False, False):
                with self.subTest(animated=animated, fail=fail):
                    try:
                        with motion.temporary_camera(self.scene, request) as temp:
                            self.assertNotEqual(self.scene.camera, cam)
                            temp.configure_interval(.9, 1.)
                            temp.configure_sample(0.)
                            self.assertEqual(temp.camera.data.lens, 35)
                            self.assertEqual(temp.camera.location, cam.location)
                            self.assertEqual(scene_time(self.scene) != original[4], animated)
                            if fail:
                                raise InterruptedError("injected")
                            temp.configure_sample(1.)
                            self.assertEqual(temp.camera.data.lens, 38)
                            self.assertLess(temp.camera.rotation_quaternion.angle, .001)
                    except InterruptedError:
                        if not fail:
                            raise
                    self.assertEqual(snapshot(), original)

    def test_support_excludes_actor_but_keeps_low_platform(self):
        bpy.ops.mesh.primitive_cube_add(size=.01, location=(0, 0, .005))
        platform = bpy.context.object
        bpy.ops.mesh.primitive_cube_add(size=.075, location=(0, 0, .0475))
        self.owner.objects.link(bpy.context.object)
        bpy.context.view_layer.update()
        hit = self.geometry.support_hit(Vector((0, 0, .16)), Vector((0, 0, -1)))
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], platform)
        self.assertAlmostEqual(hit[1].z, .01, places=6)
        origin, ray = Vector((0, 0, .16)), Vector((0, 0, -1))
        self.assertIsNone(self.geometry.support_hit(origin, ray, max_distance=.149))
        self.geometry.rules = [dict(exclude_pattern=platform.name, blocks_support=True)]
        self.assertIsNone(self.geometry.support_hit(origin, ray))
        self.geometry.rules[0]["blocks_support"] = False
        self.assertEqual(self.geometry.support_hit(origin, ray)[0], self.floor)

    def test_owned_mesh_above_scaled_instance(self):
        group = bpy.data.collections.new("Step")
        bpy.ops.mesh.primitive_cube_add(size=1)
        step = bpy.context.object
        group.objects.link(step)
        self.scene.collection.objects.unlink(step)
        instance = bpy.data.objects.new("Offset", None)
        instance.instance_type = "COLLECTION"
        instance.instance_collection = group
        instance.location = (1, 0, .05)
        instance.scale = (.6, .4, .1)
        self.scene.collection.objects.link(instance)
        bpy.ops.mesh.primitive_cube_add(size=.1, location=(1, 0, .15))
        self.owner.objects.link(bpy.context.object)
        bpy.context.view_layer.update()
        hit = self.geometry.support_hit(Vector((1, 0, .3)), Vector((0, 0, -1)))
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], step)
        self.assertAlmostEqual(hit[1].z, .1, places=6)


@unittest.skipUnless(os.environ.get("PHYSBOOTH_SMPLX_DATA"), "requires local SMPL-X")
class PoseControl(unittest.TestCase):
    def test_shoulder_correction_control(self):
        # Check the actual mirrored local rotations, independently of the limits table.
        from physbooth._engine import studio
        from physbooth._engine.actor import Actor
        from physbooth.pose import BODY, SMPLXPose

        scene = studio.build()
        scene["pb_studio"] = True
        actor = Actor(collection(scene.collection, "Subject"), dict(
            actor="smplx", correction=dict(anatomical=False, collision=False, contact=False)
        ), fresh=True)
        for radians, expected in ((1.2, 1.2), (1.46, 1.46),
                                  (1.9, math.pi/2), (-1.2, -math.pi/4)):
            body = [(0., 0., 0.)] * len(BODY)
            shoulders = (("left_shoulder", -1), ("right_shoulder", 1))
            for name, sign in shoulders:
                body[BODY.index(name)] = (0., 0., sign * radians)
            pose = SMPLXPose(body_pose=body)
            for enabled in (False, True):
                actor.correction["anatomical"] = enabled
                actor.set_pose(dict(smplx=pose.to_dict(), support="none"))
                for name, sign in shoulders:
                    with self.subTest(joint=name, angle=radians, correction=enabled):
                        z = actor.joints[name].matrix_basis.to_euler("XYZ").z
                        self.assertAlmostEqual(z, sign * (expected if enabled else radians), places=5)


@unittest.skipUnless(os.environ.get("PHYSBOOTH_ASSETS"), "requires local YBot")
class FootControl(unittest.TestCase):
    def test_visible_and_hidden_bot_have_same_floor(self):
        os.environ["PHYSBOOTH_BLENDER_DEVICE"] = "cpu"
        bot = Path(os.environ["PHYSBOOTH_ASSETS"]) / "human/YBot.blend"
        actor = Manager(dict(camera_name="MainCamera", equipment={"settings": {}},
                             actor="YBot", actor_file=str(bot), device="cpu",
                             seed=21, width=160, correction={}), fresh=True).actor
        graph = bpy.context.evaluated_depsgraph_get()
        meshes = [o for o in actor.owner.objects if o.type == "MESH" and not o.hide_render]
        points = []
        for obj in meshes:
            ev = obj.evaluated_get(graph)
            points.extend(ev.matrix_world @ v.co for v in ev.data.vertices)
        inv = actor.mount.matrix_world.inverted()
        feet = [min((p for p in points if (inv @ p).x * sign > 0), key=lambda p: p.z)
                for sign in (-1, 1)]

        def gaps():
            bpy.context.view_layer.update()
            result = []
            for point in feet:
                hit = actor.geometry.support_hit(point + Vector((0, 0, .15)), Vector((0, 0, -1)))
                result.append(round((point.z-hit[1].z)*1000, 3) if hit else None)
            return result

        visible = gaps()
        hidden = [o.hide_get() for o in meshes]
        try:
            for obj in meshes:
                obj.hide_set(True)
            control = gaps()
        finally:
            for obj, flag in zip(meshes, hidden):
                obj.hide_set(flag)
            bpy.context.view_layer.update()
        print("YBot sole gaps (mm)", dict(visible=visible, hidden=control), flush=True)
        self.assertTrue(all(g is not None and abs(g) <= 1 for g in control), control)
        self.assertEqual(visible, control)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
