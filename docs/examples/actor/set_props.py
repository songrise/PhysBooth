from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("neon_convenience_store")["rain_portrait"]
with PhysBooth.from_preset(shot) as env:
    env.reset()  # XBot starts with the umbrella.
    env.actor.set_props(["red_umbrella", "red_scarf"])
    env.actor.set_props(["red_scarf"])  # Remove only the umbrella.
    env.actor.set_props([])             # Remove the scarf too.
    env.actor.set_props(shot.props)      # Restore the original selection.
