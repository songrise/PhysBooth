env.actor.set_pose({"yaw_deg": -20, "joints": {"head": [0, 15, 2]}})
cam = env.camera
cam.zoom(65)
cam.look_at("head", (0.38, 0.62))
env.actor.look_at_camera()
cam.set_mode("A")
cam.set_aperture(2.8)
cam.set_iso(400)

# Compare
before = env.shoot()
cam.meter_human("head", adjust_exposure=True)
cam.set_ae_lock(True)
after = env.shoot()
