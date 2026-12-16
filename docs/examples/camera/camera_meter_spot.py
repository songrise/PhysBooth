yaw = -23
joints = {
    "spine2": [-3, 4, 3], "spine3": [1, 3, -1],
    "neck": [2, 6, -3], "head": [2, 11, -5],
    "left_shoulder": [19, 43, -70], "left_elbow": [70, 0, 0],
    "right_shoulder": [9, -48, 72], "right_elbow": [66, 0, 0],
    "left_wrist": [-16, -10, 2], "right_wrist": [0, 9, -3],
}
for side in ("left", "right"):
    for finger, bend in zip(("index", "middle", "ring", "pinky"), (14, 18, 22, 26)):
        for joint in (1, 2):
            joints[f"{side}_{finger}{joint}"] = [bend, 0, 0]
env.actor.set_pose({"yaw_deg": yaw, "joints": joints})
cam = env.camera
cam.zoom(88)
cam.look_at("head", (0.38, 0.62))
env.actor.look_at_camera()
cam.set_mode("A")
cam.set_aperture(2.8)
cam.set_iso(400)

# Compare
cam.meter_matrix()
before = env.shoot()
cam.meter_spot((0.38, 0.62))
after = env.shoot()
