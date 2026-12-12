"""Offline three-stage session managed by the host. Run in a writable directory."""

from pathlib import Path
from physbooth import PhysBooth


def main():
    with PhysBooth(task="staging_only", equipment="portrait", width=384) as host:
        host.reset()
        planner = host.planner
        planner.actor.set_pose({"yaw_deg": -20, "joints": {"right_elbow": [-45, 0, 0]}})
        host.set_task("composition_only")
        planner.camera.zoom(55)
        planner.camera.look_at("head", (0.45, 0.68))
        preview = planner.observe()
        preview.image.save("composition.jpg", quality=94)
        host.set_task("lighting_only")
        planner.lighting.set_light(
            "key", distance=1.8, azimuth=45, elevation=30, energy=35
        )
        final = planner.shoot()
        final.image.save("portrait.jpg", quality=94)
        print(planner.usage)

    with PhysBooth.from_config(
        Path(__file__).with_name("single_light.yaml"), width=384
    ) as host:
        host.reset()
        print(host.available_actions())
        host.planner.lighting.set_light("key", energy=45)
        host.shoot().image.save("single_light.jpg", quality=94)


if __name__ == "__main__":
    main()
