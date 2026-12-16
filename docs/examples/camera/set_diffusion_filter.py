# Turn the torso away, then bring the face back toward the lens.
env.actor.set_pose({"yaw_deg": -38, "joints": {
    "spine3": [2, 6, -4], "neck": [3, 13, 3], "head": [1, 16, 8],
    "right_shoulder": [-8, 0, 78], "right_elbow": [24, 0, 0],
    "left_shoulder": [11, 24, -80], "left_elbow": [142, 0, 0],
    "left_wrist": [-5, -9, -7],
    # Relax the fingers near the collar.
    "left_index1": [4, 0, -4], "left_index2": [9, 0, 0],
    "left_middle1": [7, 0, -1], "left_middle2": [13, 0, 0],
    "left_ring1": [10, 0, 5], "left_ring2": [18, 0, 0],
    "left_pinky1": [13, 0, 9], "left_pinky2": [22, 0, 0],
}})

cam = env.camera
cam.look_at("head", (0.5, 0.5))
for _ in range(7):
    cam.dolly(1)
cam.pedestal(-0.17)
cam.zoom(80)
cam.look_at("head", (0.40, 0.68))
env.actor.look_at_camera()
env.lighting.set_light("key", distance=1.6, azimuth=10, elevation=18,
                       size=1.1, energy=44, color_temperature=4400)

cam.set_mode("M")
cam.set_shutter_speed("1/30")
cam.set_iso(200)
cam.set_aperture(2.8)
before = env.shoot()

cam.set_diffusion_filter("white_mist", "1")
after = env.shoot()
