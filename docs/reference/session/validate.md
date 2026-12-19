<!-- status: ready -->
<!-- session/validate -->

Check the host’s scene selection before starting a run.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns scene metadata. The host checks the selected pose, prop availability and conflicts. Use `blender=True` to check the scene file against its manifest revision. A failed check can identify a missing asset or an invalid viewpoint before the planner begins.

{{related}}
