from physbooth import PhysBooth, ShotPreset

shot = ShotPreset("dover_white_cliffs", "XBot",
                  initial_pose="looking_out", props=("red_scarf",))
with PhysBooth.from_preset(shot, props=[]) as env:
    env.reset().image.save("without-scarf.jpg")
