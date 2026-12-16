env.actor.set_pose({"yaw_deg": -25, "joints": {"head": [0, 19, 5]}})
cam = env.camera
cam.zoom(120)
cam.look_at("head", (0.42, 0.62))
env.actor.look_at_camera()
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/15")
cam.set_iso(400)

# Compare
before = env.shoot()
cam.set_flash(enabled=True, output_level="1/16")
after = env.shoot()
