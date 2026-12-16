from physbooth import PhysBooth, RequestError

with PhysBooth(actor=None, preview_preset="draft") as env:
    env.reset()
    try:
        env.planner.apply([
            {"action": "zoom", "params": {"focal_length": 50}},
            {"action": "zoom", "params": {}},
        ])
    except RequestError as exc:
        print(exc.code, exc.action_index)  # INVALID_REQUEST 1
        print(exc.to_dict()["details"])
