"""A complete offline session with the local Afterhours Bar and native G9 assets."""

from physbooth import PhysBooth

with PhysBooth(
    "afterhours_bar",
    actor="ariel_floral_pixie",
    device="gpu",
    seed=21,
    width=864,
    preview_preset="standard",
    final_preset="high",
    timeout=600,
) as env:
    before = env.reset()
    before.image.save("initial.jpg", quality=94)
    print("Initial", before.camera)
    cp = env.save_state()
    lit = env.step(
        [
            {"action": "set_pose", "params": {"pose": {"yaw_deg": -18}}},
            {"action": "set_camera_mode", "params": {"mode": "M"}},
            {"action": "set_iso", "params": {"iso": 800}},
            {"action": "set_shutter_speed", "params": {"speed": "1/60"}},
            {"action": "set_aperture", "params": {"f_stop": 2.8}},
            {"action": "zoom", "params": {"focal_length": 125}},
            {
                "action": "look_at_body_part",
                "params": {"subject": "head", "screen_pos_2d": [0.42, 0.68]},
            },
            {"action": "set_subject_gaze_to_camera", "params": {}},
            {
                "action": "set_light",
                "params": {
                    "device_id": "key",
                    "distance": 1.7,
                    "energy": 32,
                    "azimuth": 48,
                    "elevation": 24,
                    "size": 1.2,
                    "color_temperature": 4500,
                },
            },
            {
                "action": "set_light",
                "params": {
                    "device_id": "edge",
                    "distance": 2.1,
                    "energy": 38,
                    "azimuth": -120,
                    "elevation": 30,
                    "size": 0.6,
                    "color_temperature": 9000,
                },
            },
        ]
    )
    print("Applied", lit.results)
    lit.image.save("view.jpg", quality=94)
    photo = env.shoot()
    photo.image.save("portrait.jpg", quality=96)
    print("Final", photo.camera)
    env.restore_state(cp)
    env.release_state(cp)
