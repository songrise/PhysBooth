p = env.planner
if "focus_uv" in p.action_schemas():
    result = p.camera.focus_uv((0.35, 0.42))
    if result is not None and not result["applied"]:
        print(result["reason"])
    frame = p.observe()
