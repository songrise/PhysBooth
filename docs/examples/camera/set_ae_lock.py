cam = env.camera
cam.zoom(24)
cam.set_mode("A")
cam.set_aperture(4)

# Compare
cam.meter_spot((0.52, 0.53))
before = env.shoot()
cam.set_ae_lock(False)
after = env.shoot()
