from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("neon_convenience_store")["rain_portrait"]
with PhysBooth.from_preset(shot, task="composition_only") as env:
    env.validate()
    env.reset().image.save("rain.jpg")
