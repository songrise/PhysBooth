<!-- status: ready -->

Choose a preset to compare the same portrait under different lights. Follow each numbered lamp to its matching entry below the diagram.

{{diagram}}

Dashed lines drop from each light to a 0.5 m grid. Heights are relative to the head. The green camera shows the viewing direction. The icons and beams are schematic.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Choose a `preset` by name. `body_part` selects the pivot and defaults to `head`. The shoulder line sets the horizontal frame and world Z points up. `rotation` turns the rig around the vertical axis in degrees. `scale` multiplies lamp offsets and emitter dimensions. These portraits use a scale of 0.85 and no rotation.

## Results and side effects

{{returns}}

`energy` is the base power in watts. Each lamp has its own multiplier. `color_temperature` is the base in kelvin, before lamp offsets. The diagrams show the requested layout. A wall or prop can limit placement. Check the receipt for `placement_limited`. Applying another preset replaces the current rig. To move a rig together, use `env.lighting.adjust_group()`.

## Availability

{{permissions}}

Check `env.planner.action_schemas()["apply_lighting_preset"]` for the presets available to the current kit and task.

{{related}}
