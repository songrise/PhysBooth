cam = env.camera
cam.truck(0.63)
cam.dolly(1)
cam.dolly(0.55)
cam.pedestal(-0.39)
cam.pan("left", 4)
cam.tilt("up", 3.5)
cam.zoom(52)
cam.set_mode("A")
cam.set_aperture(4)
cam.set_iso(400)

# Compare
cam.focus_uv((0.84, 0.32))
before = env.shoot()
cam.focus_uv((0.32, 0.59))
after = env.shoot()
