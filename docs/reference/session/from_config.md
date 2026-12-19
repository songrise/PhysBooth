<!-- status: ready -->
<!-- session/from_config -->

Create a session from a saved experiment definition on the host.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns a configured PhysBooth instance. Use `initial_pose` and `props` in the experiment file to supply the starting pose and prop names. To load a named shot in Python, call [from_preset()](#ref-session-from-preset). Unknown experiment fields are rejected. Call [reset()](#ref-session-reset) when you want the initial view.

{{related}}
