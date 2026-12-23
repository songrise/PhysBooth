"""Run with Blender --background --factory-startup -Y --python-exit-code 1."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.render_buffers import RenderBuffers, read_pixels
from physbooth._engine.scene_tools import SceneManager
from physbooth._engine.camera_flash import _flash_source, flash_settings, shared_flash


class BufferTest(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=False)
        self.scene = bpy.context.scene
        self.scene.render.engine = "CYCLES"
        self.scene.use_nodes = True
        self.tree = self.scene.node_tree
        self.authored = self.tree.nodes.new("CompositorNodeOutputFile")
        self.original = set(self.tree.nodes)
        self.cache = RenderBuffers(self.scene)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)

    def test_meter_restores_image_format(self):
        manager = SceneManager(self.scene)
        self.addCleanup(manager.buffers.clear)
        render = self.scene.render
        render.resolution_x = render.resolution_y = 64
        render.resolution_percentage = 100
        fmt = render.image_settings

        def settings():
            return fmt.file_format, fmt.color_mode, fmt.color_depth, fmt.exr_codec

        def fail_render(**kwargs):
            self.assertEqual(fmt.file_format, "OPEN_EXR")
            raise RuntimeError("injected meter failure")

        for file_format, depth in (("PNG", "8"), ("PNG", "16"), ("OPEN_EXR", "32")):
            with self.subTest(file_format=file_format, depth=depth):
                fmt.file_format = file_format
                fmt.color_mode = "RGBA"
                fmt.color_depth = depth
                fmt.exr_codec = "PIZ"
                before = settings()
                for meter in (manager.point_meter, manager.matrix_meter):
                    meter()
                    self.assertEqual(settings(), before)
                    with patch.object(manager, "_render_with_context", fail_render):
                        with self.assertRaisesRegex(RuntimeError, "injected meter failure"):
                            meter()
                    self.assertEqual(settings(), before)

    def test_reload_and_resize(self):
        path = self.path / "meter.exr"
        self.scene.render.image_settings.file_format = "OPEN_EXR"
        def write(width, value):
            image = self.cache.display(width, 4)
            image.pixels.foreach_set(np.full(width * 16, value, dtype=np.float32))
            image.update()
            image.save_render(str(path), scene=self.scene)

        write(4, 1)
        foreign = bpy.data.images.load(str(path))
        first = self.cache.load("meter", path)
        self.assertNotEqual(first, foreign)
        values = read_pixels(first)
        write(9, 0)
        second = self.cache.load("meter", path)
        self.assertEqual(first, second)
        self.assertEqual(tuple(second.size), (9, 4))
        self.assertTrue((read_pixels(second) == 0).all())
        self.assertTrue((values == 1).all())
        # A rollback snapshot can pack the previous frame before the next capture.
        second.pack()
        path = self.path / "next.exr"
        write(9, 1)
        self.assertTrue((read_pixels(self.cache.load("meter", path)) == 1).all())
        path.write_bytes(b"broken")
        with self.assertRaises(RuntimeError):
            self.cache.load("meter", path)
        self.cache.clear()
        self.assertIn(foreign.name, bpy.data.images)

    def test_disabled_compositor_reused_until_clear_or_failure(self):
        self.scene.use_nodes = False
        with self.cache.capture_nodes(str(self.path)) as first:
            self.assertTrue(self.scene.use_nodes)
        self.assertTrue(self.scene.use_nodes)
        self.assertTrue(first[1].mute)
        self.assertEqual(first[1].base_path, "")
        self.assertFalse(self.authored.mute)
        with self.cache.capture_nodes(str(self.path / "next")) as second:
            self.assertEqual(first, second)
            self.assertEqual(second[1].base_path, str(self.path / "next"))
        self.cache.clear()
        self.assertFalse(self.scene.use_nodes)
        self.assertEqual(set(self.tree.nodes), self.original)
        with self.assertRaisesRegex(RuntimeError, "injected"):
            with self.cache.capture_nodes(str(self.path)):
                raise RuntimeError("injected")
        self.assertFalse(self.scene.use_nodes)
        self.assertFalse(self.authored.mute)
        self.assertEqual(set(self.tree.nodes), self.original)

    def test_raw_render_preserves_authored_compositing(self):
        manager = SceneManager(self.scene)
        self.addCleanup(manager.buffers.clear)
        self.scene.render.use_compositing = True
        for enabled in (False, True):
            self.scene.use_nodes = enabled
            with manager.buffers.capture_nodes(str(self.path)):
                pass
            observed = []
            with patch.object(manager, "_render_with_context",
                              lambda: observed.append(self.scene.render.use_compositing)):
                manager.render_image(str(self.path / "raw.exr"), file_format="OPEN_EXR")
            self.assertEqual(observed, [enabled])
            self.assertTrue(self.scene.render.use_compositing)
            manager.buffers.clear()
            self.assertEqual(self.scene.use_nodes, enabled)

    def test_rollback_restores_disabled_compositor(self):
        self.scene.use_nodes = False
        original = {node.name for node in self.original}
        with self.cache.capture_nodes(str(self.path)):
            pass
        cleanup = self.cache.rollback_cleanup()
        path = str(self.path / "undo.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        self.cache.clear()
        bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        cleanup(bpy.context.scene)
        self.assertFalse(bpy.context.scene.use_nodes)
        self.assertEqual({n.name for n in bpy.context.scene.node_tree.nodes}, original)

    def test_nodes_and_flash_failure(self):
        scene = self.scene
        profile = flash_settings({})
        lights = len(bpy.data.lights)
        groups = len(scene.view_layers[0].lightgroups)
        with self.cache.capture_nodes(str(self.path)) as pair:
            self.assertTrue(self.authored.mute)
        self.assertFalse(self.authored.mute)
        self.assertTrue(pair[1].mute)
        with self.assertRaisesRegex(RuntimeError, "injected"):
            with self.cache.capture_nodes(str(self.path)) as again:
                self.assertEqual(pair, again)
                with shared_flash(self.cache, profile):
                    self.assertEqual(self.cache.flash.data.energy, 0)
                    with _flash_source(scene, profile, layer=pair[0], output=pair[1],
                                       buffers=self.cache):
                        self.assertGreater(self.cache.flash.data.energy, 0)
                        raise RuntimeError("injected")
        self.assertFalse(self.authored.mute)
        self.assertEqual(set(self.tree.nodes), self.original)
        self.assertEqual(len(bpy.data.lights), lights)
        self.assertEqual(len(scene.view_layers[0].lightgroups), groups)
        self.assertIsNone(self.cache.flash)

    def test_flash_reuse(self):
        profile = flash_settings({})
        lights = len(bpy.data.lights)
        layer = self.scene.view_layers[0]
        groups = len(layer.lightgroups)
        with self.cache.capture_nodes(str(self.path)), shared_flash(self.cache, profile):
            original = self.cache.flash.as_pointer()
        self.scene.camera.location.x += 1
        for selected in (profile, None, profile):
            with self.cache.capture_nodes(str(self.path)) as pair, shared_flash(self.cache, selected):
                self.assertEqual(self.cache.flash.as_pointer(), original)
                self.assertEqual(self.cache.flash.data.energy, 0)
                self.assertEqual(len(layer.lightgroups), groups + 1)
                if selected:
                    with _flash_source(self.scene, profile, layer=pair[0], output=pair[1],
                                       buffers=self.cache):
                        self.assertGreater(self.cache.flash.data.energy, 0)
            self.assertEqual(self.cache.flash.data.energy, 0)
        self.cache.release_flash()
        self.assertEqual(len(bpy.data.lights), lights)
        self.assertEqual(len(layer.lightgroups), groups)
        self.cache.clear()

    def test_internal_rollback_cleanup(self):
        lights = set(bpy.data.lights.keys())
        groups = set(self.scene.view_layers[0].lightgroups.keys())
        with self.cache.capture_nodes(str(self.path)), shared_flash(self.cache, flash_settings({})):
            self.cache.display(8, 8)
        original = {node.name for node in self.original}
        cleanup = self.cache.rollback_cleanup()
        path = str(self.path / "undo.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        self.cache.clear()
        bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        cleanup(bpy.context.scene)
        self.assertEqual(set(bpy.data.lights.keys()), lights)
        self.assertEqual(set(bpy.context.scene.view_layers[0].lightgroups.keys()), groups)
        self.assertEqual({n.name for n in bpy.context.scene.node_tree.nodes}, original)
        self.assertNotIn("PhysBoothSensorCapture", bpy.data.images)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BufferTest)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
