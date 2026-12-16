p = env.planner
if "set_focus_distance" in p.action_schemas():
    p.camera.set_focus_distance(2.5)
    frame = p.observe()
    print(frame.camera.get("focus_distance"))
    p.camera.set_auto_focus(True)
