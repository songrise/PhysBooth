<!-- status: ready -->
<!-- staging/from_proposal -->

Supply a reference image to a host configured with a `pose_provider` callback.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

The provider converts the image to a pose. The SDK submits the resulting pose through [set_pose](#ref-actor-set-pose) under the current task’s permissions.

{{related}}
