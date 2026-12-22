"""Run with Blender --background --factory-startup --python-exit-code 1."""

import math
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.camera_tools import CameraWrapper
from physbooth._engine.camera_collision import _Sweep
from physbooth._engine.scene_geometry import SceneGeometry


class CameraCollisionTests(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.object.camera_add(location=(0, 0, 0), rotation=(0, 0, 0))
        self.cam = CameraWrapper(camera_obj=bpy.context.object)
        self.cam.collision_geometry = SceneGeometry(bpy.context.scene, None, ())

    def box(self, center, half):
        bpy.ops.mesh.primitive_cube_add(location=center, scale=half)
        bpy.context.view_layer.update()
        return bpy.context.object

    def test_oblique_wall_slide_and_departure(self):
        self.box((1.01, 0, 0), (.01, 10, 10))
        c = self.cam
        end = c._resolve_movement(c.location, Vector((1.1, 5, 0)))
        self.assertAlmostEqual(end.x, .9, places=5)
        self.assertAlmostEqual(end.y, 5, places=5)
        self.assertTrue(c.last_movement["movement_limited"])
        c.location = (.9, 0, 0)
        c.truck(-1, physical=True)
        self.assertAlmostEqual(c.location.x, -.1, places=5)

    def test_sweep_off_axis_edge_and_vertex(self):
        start, end = self.cam.location, Vector((8, 0, 0))
        for z, dz in ((0, 0), (.14, .04)):
            obstacle = self.box((1.001, .16, z), (.001, .1, .1))
            sweep = _Sweep(self.cam, [start, end], .1)
            distance, normal = sweep.first(start, end, .1)
            self.assertAlmostEqual(distance, 1 - math.sqrt(.1**2 - .06**2 - dz**2), places=5)
            self.assertLess(normal.y, 0)
            bpy.data.objects.remove(obstacle, do_unlink=True)

    def test_slit_width(self):
        for width in (.18, .22):
            walls = [self.box((1, sign * (.5 + width / 2), 0), (.01, .5, 2))
                     for sign in (-1, 1)]
            self.cam.location = (0, 0, 0)
            self.cam.truck(2, physical=True)
            if width < .2:
                self.assertLess(self.cam.location.x, .99)
                self.assertTrue(self.cam.last_movement["movement_limited"])
            else:
                self.assertAlmostEqual(self.cam.location.x, 2)
            for wall in walls:
                bpy.data.objects.remove(wall, do_unlink=True)

    def test_orbit_passes_around_subject(self):
        self.box((0, 0, 0), (.25, .5, .25))
        c = self.cam
        c.location = (0, 0, 2)
        c.orbit((0, 0, 0), 180, physical=True)
        self.assertFalse(c.last_movement["movement_limited"])
        self.assertAlmostEqual(c.location.z, -2, places=5)

    def test_partial_orbit_preserves_off_axis_framing(self):
        c = self.cam
        c.location = (.2, .35, 2)
        pivot = Vector((0, 0, 0))
        # A wall outside the endpoint chord, cutting the right-hand arc only.
        self.box((1.01, .35, 1.8), (.01, 1, .4))
        before = c._get_matrix_from_state().inverted() @ pivot
        c.orbit(pivot, -90, physical=True, apply=True)
        after = c._get_matrix_from_state().inverted() @ pivot
        self.assertTrue(c.last_movement["movement_limited"])
        self.assertAlmostEqual(c.location.x, .9, places=4)
        self.assertLess((after - before).length, 1e-5)
        self.assertLess((c.camera_obj.location - c.location).length, 1e-6)
        self.assertLess(c.rotation_euler.y, math.radians(30))

    def test_curved_path_hits_between_chord_and_arc(self):
        # At 2.5 degrees the chord midpoint is 1.9 mm inside the circle.
        # A post 99 mm beyond the arc would be missed by uninflated chords.
        c = self.cam
        c.location = (0, 0, 2)
        theta = math.radians(2.5)
        rot = Matrix.Rotation(theta, 3, 'Y')
        post = self.box(rot @ Vector((0, 0, 2.1)), (.01, .1, .001))
        post.rotation_euler = Euler((0, theta, 0))
        bpy.context.view_layer.update()
        c.orbit((0, 0, 0), -5, physical=True)
        self.assertTrue(c.last_movement["movement_limited"])
        self.assertGreater(c.location.x, 0)
        self.assertLess(c.location.x, 2 * math.sin(theta))

    def test_arc_clears_obstacle_inside_chord(self):
        # The chord is less than 10 cm from this post, the true arc clears it.
        c = self.cam
        c.location = (0, 0, 2)
        theta = math.radians(2.5)
        rot = Matrix.Rotation(theta, 3, 'Y')
        post = self.box(rot @ Vector((0, 0, 1.898)), (.01, .1, .001))
        post.rotation_euler = Euler((0, theta, 0))
        bpy.context.view_layer.update()
        c.orbit((0, 0, 0), -5, physical=True)
        self.assertFalse(c.last_movement["movement_limited"])
        self.assertAlmostEqual(c.location.x, 2 * math.sin(2 * theta), places=5)

    def test_contact_allows_tangent_and_reverse(self):
        c = self.cam
        self.box((1.01, 0, 0), (.01, 2, 3))
        c.truck(2, physical=True)
        c.pedestal(1, physical=True)
        self.assertAlmostEqual(c.location.y, 1, places=5)
        self.assertFalse(c.last_movement["movement_limited"])
        c.truck(-.5, physical=True)
        self.assertAlmostEqual(c.location.x, .4, places=5)
        self.assertFalse(c.last_movement["movement_limited"])

    def test_room_margin_measured_normal_to_each_wall(self):
        from physbooth._engine.utils.collision_solver import _RoomBoundary

        c = self.cam
        c.room_boundaries = (_RoomBoundary(None, Vector((-1,) * 3), Vector((1,) * 3),
                                           Vector((-2,) * 3), Vector((2,) * 3)),)
        end = c._resolve_movement(c.location, Vector((1.5, 3, .4)))
        self.assertLess((end - Vector((.9, .9, .4))).length, 1e-5)

    def test_vertical_orbit_and_blocked_full_turn(self):
        c = self.cam
        c.location = (0, 0, 2)
        self.box((0, -1.01, 1.8), (1, .01, .4))
        c.orbit((0, 0, 0), 360, axis="vertical", physical=True)
        self.assertAlmostEqual(c.location.y, -.9, places=4)
        self.assertTrue(c.last_movement["movement_limited"])
        self.assertAlmostEqual(c.rotation_euler.x, math.asin(.45), places=4)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CameraCollisionTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("Camera collision checks failed")
