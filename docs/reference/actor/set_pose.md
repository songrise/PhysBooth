<!-- status: ready -->

Move XBot from the rug to the piano bench in the Record Shop. Expand the Python example for the full `piano_pose` dictionary, including both hands on the keys.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

`target_uv` picks a visible support point using normalized image coordinates from the lower left. `yaw_deg` rotates the subject relative to the camera-facing direction. For XBot, `joints` maps joint names to local XYZ Euler angles in degrees.

## Results and side effects

{{returns}}

A deferred actor appears on first placement. Joint angles depend on the rig. The support point depends on the camera view, so these values assume the Piano Corner starting view. For a canonical `SMPLXPose`, use the SDK’s `support` option when fitting a pose to a surface.

## Availability

{{permissions}}

First placement requires `actor.placement`. Later updates can be restricted to individual controls.

{{related}}
