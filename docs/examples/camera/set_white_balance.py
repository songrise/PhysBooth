cam = env.camera
cam.zoom(24)
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/4")
cam.set_iso(400)
cam.set_white_balance(kelvin=3500)
before = env.shoot()

cam.set_white_balance(kelvin=7500)
after = env.shoot()
