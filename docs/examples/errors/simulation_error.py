from physbooth import Equipment, PhysBooth, SimulationError

kit = Equipment(lens="standard_24_70_f28")
with PhysBooth(actor=None, equipment=kit, preview_preset="draft") as env:
    env.reset()
    try:
        env.planner.camera.zoom(200)
    except SimulationError as exc:
        if exc.code != "OUT_OF_RANGE" or not exc.rolled_back:
            raise
        print(exc.action_index, exc.details["maximum"])
        env.planner.camera.zoom(exc.details["maximum"])
