from physbooth import PhysBooth

with PhysBooth(actor="XBot") as env:
    empty = env.reset()
    planner = env.planner
    print("orbit" in planner.action_schemas())  # False
    planner.actor.set_pose({"yaw_deg": 15})
    portrait = planner.observe()
    print("orbit" in planner.action_schemas())  # True
