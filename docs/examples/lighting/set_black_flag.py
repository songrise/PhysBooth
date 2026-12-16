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
env.lighting.set_light("key", distance=1.4, azimuth=-63, elevation=22,
                       energy=150, size=0.6, color_temperature=4800)

env.lighting.set_reflector("bounce", width=1.2, height=1.4,
                           distance=0.65, azimuth=50, elevation=0)

# Compare
before = env.shoot()
env.lighting.set_black_flag("flag", position=[0.31, -0.17, 1.55],
                            width=0.85, height=1.15, rotation_euler=[0, 0, 60])
after = env.shoot()
