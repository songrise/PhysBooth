cam = env.camera
cam.zoom(27)
cam.set_mode("M")
cam.set_aperture(4)
cam.set_shutter_speed("1/8")
piano_pose = {
    "target_uv": [0.5064, 0.13664], "yaw_deg": 117.08,
    "joints": {
        "spine1": [21.951, -0.0, 0.0],
        "spine2": [4.249, -0.0, 0.0],
        "spine3": [-3.579, 0.0, 0.0],
        "neck": [9.06, -0.0, 0.0],
        "head": [-5.92, -0.112, -2.169],
        "left_hip": [76.648, -2.228, 3.032],
        "left_knee": [-80.032, -3.495, -3.368],
        "left_ankle": [3.471, -0.025, 0.777],
        "left_foot": [-0.065, -0.0, -0.662],
        "left_shoulder": [57.111, -18.536, 33.384],
        "left_elbow": [-14.955, 11.169, 73.368],
        "left_wrist": [-17.73, 50.574, -22.481],
        "left_index1": [0.564, -0.007, 1.422],
        "left_index2": [22.01, 0.01, -0.052],
        "left_index3": [19.418, 0.005, -0.028],
        "left_middle1": [0.564, -0.007, 1.421],
        "left_middle2": [22.009, 0.008, -0.043],
        "left_middle3": [19.418, 0.007, -0.038],
        "left_pinky1": [0.564, -0.006, 1.183],
        "left_pinky2": [22.01, 0.004, -0.018],
        "left_pinky3": [19.417, 0.005, -0.03],
        "left_ring1": [0.564, -0.007, 1.416],
        "left_ring2": [22.009, 0.008, -0.041],
        "left_ring3": [19.418, 0.006, -0.036],
        "right_hip": [76.26, 2.028, -2.991],
        "right_knee": [-62.364, 3.199, 3.418],
        "right_ankle": [-13.795, -0.1, -0.884],
        "right_foot": [-0.063, 0.0, 0.521],
        "right_shoulder": [57.108, 18.597, -33.49],
        "right_elbow": [-14.698, -11.005, -73.514],
        "right_wrist": [-18.264, -50.691, 23.096],
        "right_index1": [0.564, 0.007, -1.398],
        "right_index2": [22.01, -0.003, 0.013],
        "right_index3": [19.417, -0.008, 0.047],
        "right_middle1": [0.564, 0.007, -1.36],
        "right_middle2": [22.01, 0.01, -0.05],
        "right_middle3": [19.418, -0.013, 0.077],
        "right_pinky1": [0.563, 0.007, -1.477],
        "right_pinky2": [22.01, 0.01, -0.049],
        "right_pinky3": [19.417, -0.016, 0.096],
        "right_ring1": [0.564, 0.007, -1.435],
        "right_ring2": [22.01, -0.012, 0.064],
        "right_ring3": [19.418, -0.008, 0.047],
    },
}

# Compare
before = env.shoot()
env.actor.set_pose(piano_pose)
after = env.shoot()
