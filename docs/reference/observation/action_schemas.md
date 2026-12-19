<!-- status: ready -->
<!-- observation/action_schemas -->

Inspect the actions and arguments allowed in the current state after reset.

## Python interface

{{signature}}

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns a dictionary keyed by action name. Check it again after changing the task, camera mode, actor placement or equipment. For example, `apply_pose_preset` appears only when the chosen rig has a pose in this scene and the task permits it. Read the `preset` and `props` enums under `properties` for valid names. [Action space](#api) describes the base actions.

{{related}}
