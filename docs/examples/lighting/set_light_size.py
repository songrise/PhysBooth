env.actor.set_pose({"yaw_deg": 0, "joints": {"head": [0, -8, 3]}})
cam = env.camera
cam.look_at("head")
cam.dolly(1)
cam.dolly(0.9)
cam.zoom(154)
cam.look_at("head", (0.50, 0.57))
env.actor.look_at_camera()
cam.set_mode("M")
cam.set_aperture(5.6)
cam.set_shutter_speed("1/60")
cam.set_iso(400)
env.lighting.set_light("key", distance=1.25, azimuth=-42,
                       elevation=32, energy=110, color_temperature=4800)

# Compare
env.lighting.set_light("key", size=0.15)
before = env.shoot()
env.lighting.set_light("key", size=1.5)
after = env.shoot()
