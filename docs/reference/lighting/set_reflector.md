<!-- status: ready -->

Look at the eye and cheek on the right of the frame. A white panel bounces the key light back into shadow while the camera and lamp stay fixed.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

To place a panel, supply its ID, `width`, `height` and `distance` in metres, plus `azimuth` and `elevation` in degrees. It faces the pivot by default. Use `yaw`, `pitch` and `roll` to tilt it. `pivot_point` can name a body part.

## Results and side effects

{{returns}}

Choose `white`, `silver` or `gold` for `tint`. `roughness` runs from 0 to 1. A reflector has no power setting. It redirects light already in the scene and stays out of the camera view. Reuse its ID to change one field or pass `enabled=False` to disable it.

## Availability

{{permissions}}

Compare this with [negative fill](#ref-lighting-set-black-flag).

{{related}}
