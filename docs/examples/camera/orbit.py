planner = env.planner
before = planner.observe()
receipt = planner.camera.orbit("right", 30, subject="head")
after = planner.observe()
