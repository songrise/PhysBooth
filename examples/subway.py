"""Photograph a passing train using the Subway Platform farewell preset.

Requires the installed subway_platform scene and an authorized local XBot.
Run from a writable directory. Outputs auto.jpg and subway.jpg.
"""

import argparse
import json
from pathlib import Path

from physbooth import PhysBooth, SceneCatalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    args = parser.parse_args()

    plan = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
    shot = SceneCatalog().shot_presets("subway_platform")["farewell"]
    with PhysBooth.from_preset(shot, device=args.device, **plan["setup"]) as env:
        env.reset()
        p = env.planner
        p.apply(plan["frame"])
        view = p.step(plan["light"])
        view.image.save("auto.jpg", quality=94)

        # Keep the subject still and let the moving train draw a streak.
        if view.camera["shutter_seconds"] < 1/60:
            p.camera.set_mode("M")
            p.camera.set_iso(100)
            p.camera.set_aperture(2.2)
            p.camera.set_shutter_speed("1/8")

        photo = p.shoot()
        photo.image.save("subway.jpg", quality=94)
        print("Auto shutter (s):", view.camera["shutter_seconds"])
        print("Final shutter (s):", photo.camera["shutter_seconds"])


if __name__ == "__main__":
    main()
