<!-- status: ready -->

Replace or clear the current prop selection. Start with the [umbrella portrait](#sdk-staging), add a scarf and remove the two items independently.

{{example}}

## Place a paper boat

The `poolside` shot in Moroccan Riad puts a paper boat at the pool anchor. To photograph just the boat, override both the actor and the starting pose. The boat stays in the water until you clear the selection.

```python
from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("moroccan_riad")["poolside"]
with PhysBooth.from_preset(shot, actor=None, initial_pose=None) as env:
    env.reset().image.save("boat.jpg")
    env.actor.set_props([])
    env.observe().image.save("empty-pool.jpg")
```

## Photograph a prop on its own

The same overrides work for the swim ring in Vintage Natatorium, the ball in School Corridor and the suitcase on Subway Platform. Each prop keeps its position when you change the pose. The ball and suitcase stay put even when the foot or hand moves away.

```python
from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("vintage_natatorium")["pool_break"]
with PhysBooth.from_preset(shot, actor=None, initial_pose=None) as env:
    env.reset()
    env.camera.pan("right", 30.75)
    env.camera.tilt("down", 21.9)
    env.camera.zoom(100)
    env.camera.set_auto_focus(False)
    env.camera.set_focus_distance(5.37)
    env.shoot().image.save("swim-ring.jpg")
```

To photograph the fishing kit without XBot, load `quiet_cast` with the same overrides. The rod, creel, line and float form one prop. The float stays at its authored position on the water. You can also isolate the paint box in Attic Art Studio, the chess table in Victorian Parlor or the leather suitcase in Violet Car.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

Each call replaces the whole selection. Pass `[]` to clear it. Removing a handheld prop restores joints that still match its grip and preserves later manual edits. Attachments stay hidden until the actor is placed. Environmental props use scene anchors and can work with `actor=None`.

With photographic feedback, the receipt includes `applied` and the complete `props` list. Check the current schema for installed items. If a requested item is unavailable, check for `PROP_UNAVAILABLE`. Shared joints or anchors raise `PROP_CONFLICT`.

## Availability

{{permissions}}

{{related}}
