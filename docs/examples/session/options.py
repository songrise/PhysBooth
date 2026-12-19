from physbooth import SceneCatalog

options = SceneCatalog().options("moroccan_riad", actor="XBot")
print(options.initial_poses)
print(options.props)  # Includes paper_boat at the pool anchor.
