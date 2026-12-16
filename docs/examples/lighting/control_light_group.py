yaw = -17
joints = {
    "spine2": [-3, 4, 3], "spine3": [1, 3, -1],
    "neck": [2, 6, -3], "head": [2, 6, -5],
    "left_shoulder": [15, 48, -70], "left_elbow": [70, 0, 0],
    "right_shoulder": [14, -41, 72], "right_elbow": [58, 0, 0],
    "left_wrist": [-5, -10, 4], "right_wrist": [-4, 9, -3],
}
env.actor.set_pose({"yaw_deg": yaw, "joints": joints})
cam = env.camera
cam.look_at("head")
cam.dolly(1)
cam.dolly(0.9)
cam.zoom(118)
cam.look_at("head", (0.50, 0.60))
env.actor.look_at_camera()
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/60")
cam.set_iso(320)

# Compare
env.lighting.preset("three_point", energy=100, scale=0.85)
before = env.shoot()
env.lighting.adjust_group(horizontal_angle_delta=45)
after = env.shoot()
