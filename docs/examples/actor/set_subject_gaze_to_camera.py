env.actor.set_pose({"yaw_deg": -15, "joints": {"head": [2, -3, 2]}})
cam = env.camera
cam.look_at("head")
cam.dolly(1)
cam.dolly(1)
cam.zoom(172)
cam.look_at("head", (0.56, 0.58))
cam.set_aperture(4)
env.lighting.set_light("key", distance=1.5, azimuth=10, elevation=18,
                       size=1.0, energy=36, color_temperature=4800)

# Compare
before = env.shoot()
env.actor.look_at_camera()
after = env.shoot()
