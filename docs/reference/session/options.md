<!-- status: ready -->

Check which viewpoints, lighting conditions, poses and props are installed before opening Blender.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns [SceneOptions](#ref-observation-scene-options). Without an actor filter, check `pose_actors` to see which rig each pose needs. With a filter, the available choices match that rig and the scene’s anchors. A running planner should consult [action_schemas()](#ref-observation-action-schemas) for current permissions.

{{related}}
