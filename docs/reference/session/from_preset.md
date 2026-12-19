<!-- status: ready -->

Start a session with a saved shot. The host chooses the scene, actor, viewpoint, pose and props before handing control to the planner.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

The first [reset()](#ref-session-reset) loads the shot. In this example the planner can reframe the portrait while XBot holds the umbrella.

Explicit arguments take precedence over the [ShotPreset](#ref-session-shot-preset). Use `props=[]` to leave the umbrella out or `initial_pose=None` to skip the pose. Each override affects only that session. To start standing, pass both `initial_pose=None` and `initial_placement="standing"`.

A shot selects a starting viewpoint. Set the lens, exposure and lights separately using [session options](#ref-session) or planner controls.

{{related}}
