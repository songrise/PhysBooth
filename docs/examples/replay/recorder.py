from physbooth import PhysBooth, Recorder

with PhysBooth(scene="record_shop", actor=None, device="gpu",
               width=480, seed=42, preview_preset="draft",
               final_preset="draft") as env:
    rec = env.attach(Recorder("session", images="all"))
    env.reset()
    env.camera.pan("left", 20)
    env.shoot()

print(rec.path)
