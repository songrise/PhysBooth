from physbooth import SceneCatalog

shots = SceneCatalog().shot_presets("record_shop")
for name, shot in shots.items():
    print(name, shot.initial_viewport, shot.initial_pose, shot.props)
