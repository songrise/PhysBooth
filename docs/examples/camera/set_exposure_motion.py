env.actor.set_pose({"yaw_deg": -36, "joints": {
    "spine3": [2, 6, -4], "neck": [3, 10, 3], "head": [1, 14, 7],
    "right_shoulder": [-8, 0, 78], "right_elbow": [26, 0, 0],
    "left_shoulder": [8, 27, -76], "left_elbow": [70, 0, 0],
}})
cam = env.camera
cam.look_at("head")
for _ in range(3):
    cam.dolly(1)
cam.pedestal(-0.21)
cam.zoom(52)
cam.look_at("head", (0.50, 0.65))
env.actor.look_at_camera()
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/8")
cam.set_iso(100)
cam.set_white_balance(kelvin=4800)

# Compare
cam.set_exposure_motion(enabled=True, zoom_delta_mm=12)
before = env.shoot()
cam.set_flash(enabled=True, ttl_enabled=False, sync="rear", output_level="1/16")
after = env.shoot()
