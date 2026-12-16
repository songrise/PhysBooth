cam = env.camera
cam.zoom(28)
cam.set_mode("A")
cam.set_aperture(4)
cam.set_iso(1250)

# Compare
before = env.shoot()
cam.set_nd_filter(stops=5)
after = env.shoot()
