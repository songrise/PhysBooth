env.actor.set_pose({"yaw_deg": 38, "joints": {
    "spine3": [1, -6, 4], "neck": [-2, -10, 1], "head": [4, -16, -7],
    "left_shoulder": [-4, 5, -77], "right_shoulder": [4, -9, 75],
    "right_elbow": [40, 0, 0],
}})
cam = env.camera
cam.look_at("head")
cam.dolly(1)
cam.dolly(1)
cam.truck(-0.32)
cam.zoom(105)
cam.look_at("head", (0.35, 0.66))
env.actor.look_at_camera()
cam.set_mode("M")
cam.set_aperture(3.2)
cam.set_shutter_speed("1/30")
cam.set_iso(400)
cam.set_white_balance(kelvin=4800)

# Compare
before = env.shoot()
cam.set_flash(enabled=True, ttl_enabled=False, output_level="1/32")
after = env.shoot()
