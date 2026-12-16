planner = env.planner
if "set_white_balance" in planner.action_schemas():
    planner.camera.set_white_balance(kelvin=4200)
    fixed = planner.observe()
    planner.camera.set_white_balance(mode="auto")
    auto = planner.observe()
    print(auto.camera.get("white_balance"))
