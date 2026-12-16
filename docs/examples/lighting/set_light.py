cam = env.camera
cam.zoom(50)
cam.look_at("head", (0.33, 0.78))
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/8")
before = env.shoot()

env.lighting.set_light(
    "key", distance=1.8, azimuth=40, elevation=25,
    energy=35, size=1.0, color_temperature=4500,
)
after = env.shoot()
