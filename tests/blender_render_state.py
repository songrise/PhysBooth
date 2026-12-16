"""Run with Blender --background --factory-startup -Y --python-exit-code 1."""

from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/release_qa")]
# ruff: noqa: E402
from render_probe import render_snapshot
from physbooth.worker import Session
from physbooth._engine import (
    camera_capture,
    camera_exposure,
    camera_exposure_motion,
    camera_flash,
    scene_tools,
)
from physbooth._engine.camera_motion import motion_settings
from physbooth._engine.render_state import (
    DISPLAY,
    FRAME,
    OUTPUT,
    QUALITY,
    RenderStateError,
    RenderStateGuard,
    probe_quality,
)
from physbooth._engine.utils.configs import RENDER_PRESET_CYCLES_DRAFT


class RenderStateTests(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=False)
        scene = self.scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.render.resolution_x = scene.render.resolution_y = 64
        scene.render.resolution_percentage = 100
        scene.render.use_file_extension = False
        scene.render.image_settings.color_depth = "16"
        scene.render.image_settings.exr_codec = "PIZ"
        scene.cycles.samples = 3
        scene.cycles.use_denoising = False
        scene.frame_set(7, subframe=0.25)
        scene.view_settings.exposure = 0.625
        scene.view_settings.gamma = 1.25
        scene.view_settings.look = "AgX - Medium High Contrast"
        scene.render.motion_blur_shutter_curve.initialize()
        self.manager = scene_tools.SceneManager(scene)
        self.addCleanup(self.manager.buffers.clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = str(Path(folder.name) / "test.png")

    def test_nested_scopes(self):
        scene = self.scene
        initial = render_snapshot(scene)
        guard = RenderStateGuard(scene, FRAME, QUALITY, OUTPUT, DISPLAY)
        with guard:
            scene.render.resolution_x = 1024
            scene.cycles.samples = 17
            scene.render.image_settings.file_format = "OPEN_EXR"
            scene.render.image_settings.color_depth = "32"
            scene.view_settings.view_transform = "Raw"
            outer = render_snapshot(scene)
            with probe_quality(scene):
                self.assertEqual(scene.render.resolution_x, 320)
                middle = render_snapshot(scene)
                with self.assertRaisesRegex(RuntimeError, "inner"):
                    with guard:
                        scene.render.image_settings.file_format = "JPEG"
                        scene.cycles.samples = 2
                        raise RuntimeError("inner")
                self.assertEqual(render_snapshot(scene), middle)
            self.assertEqual(render_snapshot(scene), outer)
        self.assertEqual(render_snapshot(scene), initial)

    def test_shutter_time_camera(self):
        scene = self.scene
        mapping = scene.render.motion_blur_shutter_curve
        mapping.curves[0].points.new(0.33, 0.27)
        mapping.update()
        before = render_snapshot(scene)
        with self.assertRaisesRegex(RuntimeError, "pulse"):
            with motion_settings(scene, seconds=0.03):
                scene.frame_set(18, subframe=0.75)
                scene.camera = None
                raise RuntimeError("pulse")
        self.assertEqual(render_snapshot(scene), before)

    def test_meter_and_exr_without_authored_extensions(self):
        scene = self.scene
        before = render_snapshot(scene)
        # Keep even the reusable meter slot under the fixture directory.
        with patch.object(tempfile, "tempdir", str(Path(self.file).parent)):
            for meter in (self.manager.point_meter, self.manager.matrix_meter):
                with self.subTest(meter=meter.__name__):
                    meter()
                    self.assertEqual(render_snapshot(scene), before)
        out = self.manager.render_image(self.file, file_format="OPEN_EXR", samples=1)
        self.assertTrue(Path(out).is_file())
        self.assertEqual(render_snapshot(scene), before)

    def test_sampled_backend_and_denoising_failure(self):
        from physbooth._engine.render_denoising import denoising_device

        scene = self.scene
        session = SimpleNamespace(scene=scene, configure_sample=lambda t: None)
        scene.cycles.seed = 42
        before = render_snapshot(scene)

        def io(name, **kwargs):
            if name.endswith("001"):
                self.assertEqual(scene.cycles.seed, 43)
                raise RuntimeError("sample")
            return np.zeros(3)

        with self.assertRaisesRegex(RuntimeError, "sample"):
            with denoising_device(scene, "cpu"):
                camera_exposure_motion.SampledBackend().interval(
                    session, io, 0.0, 1.0, "test"
                )
        self.assertEqual(render_snapshot(scene), before)

    def test_partial_preset(self):
        original = scene_tools._set_if_changed
        before = render_snapshot(self.scene)

        def fail(owner, key, value):
            original(owner, key, value)
            if key == "samples":
                self.assertNotEqual(self.scene.cycles.samples, 3)
                raise RuntimeError("preset")

        with patch.object(scene_tools, "_set_if_changed", fail):
            with self.assertRaisesRegex(RuntimeError, "preset"):
                self.manager.render_image(self.file, preset=RENDER_PRESET_CYCLES_DRAFT)
        self.assertEqual(render_snapshot(self.scene), before)

    def test_failed_cleanup_is_fatal_and_other_fields_restored(self):
        class Cycles:
            samples = 4
            seed = 12

            def __setattr__(self, key, value):
                if key == "samples" and value == 4:
                    raise ValueError("simulated RNA error")
                super().__setattr__(key, value)

        fake = SimpleNamespace(cycles=Cycles())

        def dispatch(request):
            with RenderStateGuard(fake, QUALITY):
                fake.cycles.samples = 8
                fake.cycles.seed = 17

        session = Session.__new__(Session)
        session.dispatch = dispatch
        session.fatal = False
        with self.assertLogs("physbooth._engine.render_state", level="ERROR") as logs:
            with self.assertRaisesRegex(RenderStateError, "cycles.samples"):
                session.transaction({})
        self.assertIn("cycles.samples", logs.output[0])
        self.assertTrue(session.fatal)
        self.assertEqual(fake.cycles.seed, 12)

    def test_capture_faults(self):
        scene = self.scene
        camera_capture.configure_current_scene(dict(flash={}, motion_blur=True))
        camera_flash.set_camera_flash(
            scene, enabled=True, ttl_enabled=True, sync="rear"
        )
        nominal = scene.camera

        def snapshot():
            return (
                render_snapshot(scene),
                nominal.data.lens,
                nominal.data.dof.aperture_fstop,
                scene.get(camera_exposure.STATE_KEY),
                scene.get(camera_exposure.LOCK_KEY),
                nominal.data.get(camera_exposure.STATE_KEY),
                nominal.data.animation_data,
                nominal.animation_data,
                len(bpy.data.cameras),
                len(bpy.data.lights),
                len(bpy.data.actions),
                len(scene.view_layers[0].lightgroups),
                scene.use_nodes,
            )

        def pixels(manager, output, temporary, name, **kwargs):
            if name == failure:
                raise RuntimeError("inject " + name)
            return np.full((64, 64, 4), 0.5, dtype=np.float32)

        for failure in (
            "meter",
            "preflash_reference",
            "sensor",
            "flash",
            "isp",
            "save",
            "motion_ambient",
            "motion_flash",
        ):
            with self.subTest(failure=failure):
                if failure == "motion_ambient":
                    camera_exposure_motion.set_exposure_motion(
                        scene, enabled=True, roll_delta_deg=6
                    )
                before = snapshot()
                with patch.object(camera_capture, "_linear_pixels", pixels):
                    if failure == "isp":
                        fault = patch.object(
                            camera_capture,
                            "sensor_capture",
                            side_effect=RuntimeError("inject isp"),
                        )
                    elif failure == "save":
                        image = SimpleNamespace(
                            pixels=SimpleNamespace(foreach_set=lambda data: None),
                            update=lambda: None,
                            save_render=lambda *a, **kw: self._fail_save(),
                        )
                        fault = patch.object(
                            self.manager.buffers, "display", return_value=image
                        )
                    else:
                        fault = nullcontext()
                    with (
                        fault,
                        self.assertRaisesRegex(RuntimeError, "inject " + failure),
                    ):
                        self.manager.render_image(self.file)
                self.assertEqual(scene.camera, nominal)
                self.assertEqual(snapshot(), before)

    def _fail_save(self):
        self.assertEqual(self.scene.view_settings.exposure, 0.0)
        raise RuntimeError("inject save")

    def test_success_commits_ae_only(self):
        scene = self.scene
        camera_capture.configure_current_scene()
        before = render_snapshot(scene)
        pixels = np.full((64, 64, 4), 0.5, dtype=np.float32)
        with patch.object(camera_capture, "_linear_pixels", return_value=pixels):
            self.manager.render_image(self.file)
        self.assertTrue(Path(self.file).is_file())
        value = camera_exposure.read_state(scene)
        expected = camera_exposure.exposure_ev(
            value["shutter_seconds"], value["f_stop"]
        )
        self.assertAlmostEqual(scene.view_settings.exposure, expected, places=5)
        self.assertNotEqual(scene.view_settings.exposure, before["view"]["exposure"])
        before["view"]["exposure"] = scene.view_settings.exposure
        self.assertEqual(render_snapshot(scene), before)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RenderStateTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
