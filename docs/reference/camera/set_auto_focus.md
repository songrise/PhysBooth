<!-- status: ready -->
<!-- camera/set_auto_focus -->

Use continuous focus when the subject or camera moves. Hold the current distance when you want to reframe without moving the focus plane relative to the camera.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Pass `True` for AF-C or `False` for MF. AF-C needs a [placed subject](#ref-session/initial_placement) to track. For an empty scene, [pick a surface once](#ref-camera-focus-uv) or [set a distance](#ref-camera-set-focus-distance).

## Results and side effects

{{returns}}

Check `focus_mode` and `focus_distance` on the next photographic observation. If the subject is too close, AF-C keeps tracking and reports `focus_limited=True` with no numeric distance. Exposure lock is independent of focus.

## Availability

{{permissions}}

An automatic `camera.focus` permission enables tracking without exposing the switch to the planner.

{{related}}
