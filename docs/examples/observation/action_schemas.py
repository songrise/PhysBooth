from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("neon_convenience_store")["rain_portrait"]
with PhysBooth.from_preset(shot, task="staging_only") as env:
    env.reset()
    actions = env.planner.action_schemas()
    if "apply_pose_preset" in actions:
        fields = actions["apply_pose_preset"]["properties"]
        print(fields["preset"]["enum"])
        print(fields["props"]["items"].get("enum", []))
