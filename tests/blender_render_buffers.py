"""Run with Blender --background --factory-startup -Y --python-exit-code 1."""

from pathlib import Path
import sys
import tempfile
import unittest

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from physbooth._engine.render_buffers import RenderBuffers, read_pixels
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
        path.write_bytes(b"broken")
        with self.assertRaises(RuntimeError):
            self.cache.load("meter", path)
        self.cache.clear()
        self.assertIn(foreign.name, bpy.data.images)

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

    def test_internal_rollback_cleanup(self):
        with self.cache.capture_nodes(str(self.path)):
            self.cache.display(8, 8)
        original = {node.name for node in self.original}
        cleanup = self.cache.rollback_cleanup()
        path = str(self.path / "undo.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        cleanup(bpy.context.scene)
        self.assertEqual({n.name for n in bpy.context.scene.node_tree.nodes}, original)
        self.assertNotIn("A3PoseSensorCapture", bpy.data.images)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BufferTest)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
