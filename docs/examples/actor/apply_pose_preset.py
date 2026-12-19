from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("record_shop")["piano_recital"]
with PhysBooth.from_preset(shot, initial_pose=None, task="staging_only") as env:
    env.reset()
    env.actor.preset(shot.initial_pose)
    env.observe().image.save("piano.jpg")
