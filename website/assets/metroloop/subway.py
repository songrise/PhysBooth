import json
from pathlib import Path
from physbooth import PhysBooth

plan = json.loads(Path("subway.json").read_text())
with PhysBooth("subway_platform", actor="XBot",
               device="gpu", **plan["setup"]) as env:
    env.reset()
    p = env.planner
    for step in ["front", "wave", "frame", "light"]:
        p.apply(plan[step])
        view = p.observe()

    # Keep XBot still and let the train blur.
    if view.camera["shutter_seconds"] < 1/60:
        p.camera.set_mode("M")
        p.camera.set_iso(100)
        p.camera.set_aperture(2.2)
        p.camera.set_shutter_speed("1/8")
    p.shoot().image.save("subway.jpg")
