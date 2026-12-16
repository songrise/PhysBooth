env.actor.set_pose({"yaw_deg": -22, "joints": {"head": [2, 15, 4]}})
cam = env.camera
cam.zoom(100)
cam.look_at("head", (0.38, 0.61))
env.actor.look_at_camera()
cam.set_mode("A")
cam.set_iso(800)
env.lighting.set_light("key", distance=1.5, azimuth=20, elevation=26,
                       size=1.0, energy=42, color_temperature=5000)

# Compare
cam.set_aperture(1.4)
before = env.shoot()
cam.set_aperture(8)
after = env.shoot()
