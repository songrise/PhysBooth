cam = env.camera
cam.pan("right", 14)
cam.zoom(35)
cam.set_mode("M")
cam.set_aperture(4)
cam.set_iso(100)
cam.set_shutter_speed("1/125")

# Compare
cam.set_nd_filter(stops=0)
before = env.shoot()
cam.set_nd_filter(stops=5)
cam.set_shutter_speed("1/4")
after = env.shoot()
