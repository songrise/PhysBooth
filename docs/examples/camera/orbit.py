env.actor.set_pose({"yaw_deg": -12, "joints": {"head": [0, 10, 3]}})
cam = env.camera
cam.zoom(63)
cam.look_at("head", (0.43, 0.70))
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/8")
env.actor.look_at_camera()

# Compare
before = env.shoot()
cam.orbit("right", 30, subject="head")
after = env.shoot()
