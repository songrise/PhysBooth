cam = env.camera
cam.zoom(42)

# Compare
start = env.save_state()
cam.pan("left", 20)
before = env.shoot()
env.restore_state(start)
cam.pan("right", 20)
after = env.shoot()
env.release_state(start)
