cam = env.camera
cam.zoom(27)
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/8")

# Compare
before = env.shoot()
env.actor.preset("playing_piano")
after = env.shoot()
