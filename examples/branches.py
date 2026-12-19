"""Record two portrait branches, restore the first and shoot. No model calls."""

import argparse
import logging
from pathlib import Path
from physbooth import PhysBooth, Recorder


def action(name, **params):
    return {"action": name, "params": params}


def record(
    destination,
    *,
    afterhours=False,
    device="cpu",
    width=480,
    preview_preset="standard",
    final_preset="high",
    samples=None,
    final_samples=None,
):
    scene, actor = (
        ("afterhours_bar", "ariel_floral_pixie") if afterhours else ("studio", "mannequin")
    )
    with PhysBooth(
        scene=scene,
        actor=actor,
        device=device,
        seed=21,
        timeout=600,
        width=width,
        preview_preset=preview_preset,
        final_preset=final_preset,
        samples=samples,
        final_samples=final_samples,
    ) as env:
        rec = env.attach(
            Recorder(destination, images="all", profiling=True, diagnostics=True)
        )
        env.reset()
        env.step(
            [
                action("set_pose", pose=dict(yaw_deg=-15)),
                action("set_camera_mode", mode="M"),
                action("set_iso", iso=500 if afterhours else 100),
                action("set_shutter_speed", speed="1/60" if afterhours else "1/125"),
                action("set_aperture", f_stop=2.2 if afterhours else 2.8),
                action("zoom", focal_length=85 if afterhours else 42),
                action("look_at_body_part", subject="head", screen_pos_2d=[0.44, 0.72]),
            ]
        )
        base = env.save_state()

        def frame(angle, lens, u):
            return [
                action(
                    "place_spherical",
                    pivot_point="head",
                    radius=2.25,
                    azimuth=angle,
                    elevation=4,
                ),
                action("zoom", focal_length=lens),
                action("look_at_body_part", subject="head", screen_pos_2d=[u, 0.55]),
            ] + ([action("set_subject_gaze_to_camera")] if afterhours else [])

        def lamp(key, angle, energy, cct):
            return action(
                "set_light",
                device_id=key,
                azimuth=angle,
                elevation=24,
                distance=1.7,
                energy=energy,
                size=1.1,
                color_temperature=cct,
            )

        env.step(
            frame(15, 103, 0.43)
            + [lamp("key", -25, 36, 4200), lamp("edge", 136, 46, 9200)]
        )
        warm = env.save_state()
        env.restore_state(base)
        env.step(
            frame(-38, 76, 0.61)
            + [lamp("key", 14, 30, 10500), lamp("edge", -121, 52, 2900)]
        )
        env.restore_state(warm)
        env.shoot()
        env.release_state(warm)
        env.release_state(base)
    if rec.error:
        raise rec.error
    return rec.path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--afterhours",
        action="store_true",
        help="Requires the Afterhours Bar and Ariel assets.",
    )
    parser.add_argument("--device", choices=["cpu", "gpu"], default="cpu")
    parser.add_argument("--width", type=int, default=480)
    presets = ("draft", "standard", "high")
    parser.add_argument("--preview-preset", choices=presets, default="standard")
    parser.add_argument("--final-preset", choices=presets, default="high")
    parser.add_argument("--samples", type=int)
    parser.add_argument("--final-samples", type=int)
    logging.basicConfig(level=logging.INFO)
    print(record(**vars(parser.parse_args())))
