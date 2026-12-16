cam = env.camera
cam.zoom(32)
cam.set_mode("M")
cam.set_aperture(4)
cam.set_iso(100)
cam.set_shutter_speed("1/4")

# Compare
cam.set_nd_filter(stops=0)
before = env.shoot()
cam.set_nd_filter(stops=3)
after = env.shoot()
