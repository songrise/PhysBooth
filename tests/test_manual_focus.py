"""Public manual focus contract and optional studio smoke test."""
import os
from pathlib import Path
import tempfile
import unittest

from physbooth import Equipment, ObservationPolicy, PhysBooth, Recorder, Task, replay
from physbooth.permissions import schemas
from physbooth.protocol import validate


class FocusTests(unittest.TestCase):
    def test_schema(self):
        def tools(task):
            kit = Equipment().resolve("full_frame")
            return schemas(Task.parse(task), ObservationPolicy.PHOTOGRAPHIC, kit, None, [], {})
        names = {"set_auto_focus", "set_focus_distance", "focus_uv"}
        for task in ("joint", "camera_only", Task(controllable=["camera.focus"])):
            self.assertTrue(names.issubset(tools(task)))
        for task in ("composition_only", "lighting_exposure", "staging_only"):
            self.assertFalse(names.intersection(tools(task)))
        def check(name, **params):
            validate([dict(action=name, params=params)], specs=tools("joint"))
        check("focus_uv", uv_point=(0., 1.))
        check("set_focus_distance", distance_m=2.5)
        for value in (0, -1., True, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                check("set_focus_distance", distance_m=value)
        for uv in ((0,), (.5, 1.1), (-.01, 0), (False, .5)):
            with self.assertRaises(ValueError):
                check("focus_uv", uv_point=uv)

    @unittest.skipUnless(os.getenv("PHYSBOOTH_TEST_BLENDER"), "requires Blender")
    def test_studio(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "run"
            with PhysBooth(initial_placement="standing", width=192, threads=4, samples=2, final_samples=2,
                           preview_preset="draft", final_preset="draft",
                           simulation={"noise": False, "handheld_blur": False}) as env:
                env.attach(Recorder(src, images="all"))
                env.reset()
                p = env.planner
                cam = p.camera
                cam.set_ae_lock(True)
                self.assertTrue(cam.set_focus_distance(2.5)["applied"])
                handle = p.save_state()
                cam.dolly(.1)
                cam.zoom(50)
                fixed = p.observe().camera
                self.assertEqual(fixed["focus_mode"], "MF")
                self.assertAlmostEqual(fixed["focus_distance"], 2.5)
                self.assertEqual(cam.focus_uv((.15, .72)), {"action":"focus_uv", "applied":True})
                spot = p.shoot().camera
                self.assertEqual(spot["focus_mode"], "MF")
                self.assertGreater(spot["focus_distance"], 6.)
                self.assertTrue(spot["ael_active"])
                self.assertEqual(spot["metering_method"], fixed["metering_method"])
                cam.set_auto_focus(True)
                tracked = p.observe().camera
                self.assertEqual(tracked["focus_mode"], "AF-C")
                self.assertLess(tracked["focus_distance"], spot["focus_distance"])
                p.restore_state(handle)
                restored = p.observe().camera
                self.assertEqual(restored["focus_mode"], "MF")
                self.assertAlmostEqual(restored["focus_distance"], 2.5)
            report = replay(src, Path(d) / "replay")
            self.assertTrue(report["metadata_match"], report["differences"])
