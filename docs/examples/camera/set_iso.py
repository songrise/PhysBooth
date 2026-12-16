cam = env.camera
cam.zoom(32)
cam.set_mode("M")
cam.set_aperture(4)
cam.focus_uv((0.46, 0.53))

# Compare
cam.set_iso(100)
cam.set_shutter_speed("1/4")
before = env.shoot()
cam.set_iso(6400)
cam.set_shutter_speed("1/250")
after = env.shoot()
