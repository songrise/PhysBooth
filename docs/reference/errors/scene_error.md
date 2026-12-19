<!-- status: ready -->
<!-- errors/scene_error -->

Catch SceneError when the host cannot resolve a scene selection or validate scene metadata.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

This ValueError exposes a stable code. Inspect the message for context and check the requested scene, viewpoint and lighting names before trying again.

For `POSE_UNAVAILABLE` or `PROP_UNAVAILABLE`, check [the installed choices](#ref-session-options) for the selected rig. For `PROP_CONFLICT`, remove one item that uses the same joint or anchor. For `SCENE_VERSION_MISMATCH`, install the scene file and metadata from the same release.

{{related}}
