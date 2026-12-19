<!-- status: ready -->
<!-- observation/scene_options -->

Discover which named choices the scene exposes for the start of a run.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Use [SceneCatalog.options](#ref-session-options) to discover choices before a session. During a run, `initial_poses` and `props` list available choices. To find the current selection after an edit, read the action receipt under photographic feedback.

A planner can check the live [action schemas](#ref-observation-action-schemas) to see which changes its task permits.

{{related}}
