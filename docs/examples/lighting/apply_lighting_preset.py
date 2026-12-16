env.actor.set_pose({"yaw_deg": 0, "joints": {
    "neck": [2, -6, 0], "head": [-3, -10, 2],
    "left_shoulder": [4, 0, -78], "left_elbow": [14, 0, 0],
    "right_shoulder": [4, 0, 78], "right_elbow": [18, 0, 0],
}})
cam = env.camera
cam.look_at("head")
for _ in range(7):
    cam.dolly(1)
cam.zoom(145)
cam.look_at("head", (0.50, 0.65))
env.actor.look_at_camera()
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/60")
cam.set_iso(320)

# Preset
env.lighting.preset("three_point", energy=100, scale=0.85)
portrait = env.shoot()
