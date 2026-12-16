yaw = -6
joints = {
    "spine2": [-3, 2, 3], "spine3": [1, 3, -1],
    "neck": [2, 0, -3], "head": [2, 4, -5],
    "left_shoulder": [19, 43, -70], "left_elbow": [70, 0, 0],
    "right_shoulder": [9, -48, 72], "right_elbow": [66, 0, 0],
    "left_wrist": [-16, -10, 2], "right_wrist": [0, 9, -3],
}
for side in ("left", "right"):
    for finger, bend in zip(("index", "middle", "ring", "pinky"), (14, 18, 22, 26)):
        for joint in (1, 2):
            joints[f"{side}_{finger}{joint}"] = [bend, 0, 0]
env.actor.set_pose({"yaw_deg": yaw, "joints": joints})
cam = env.camera
cam.zoom(50)
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/8")

# Compare
def portrait(azimuth):
    params = {"pivot_point": "chest", "radius": 2.8, "azimuth": azimuth, "elevation": 5}
    env.apply([{"action": "place_spherical", "params": params}])
    return env.shoot()

before, after = portrait(0), portrait(35)
