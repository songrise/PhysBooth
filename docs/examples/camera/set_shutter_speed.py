cam = env.camera
cam.zoom(24)
cam.set_mode("M")
cam.set_aperture(2.8)
cam.set_iso(3200)
cam.set_shutter_speed("1/125")
before = env.shoot()

cam.set_iso(100)
cam.set_shutter_speed("1/4")
after = env.shoot()
