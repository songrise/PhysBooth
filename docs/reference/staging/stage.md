<!-- status: ready -->
<!-- staging/stage -->

Ask the configured staging backend to turn an instruction into a pose.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Canonical staging requires permission to control the complete actor and returns a [StageResult](#ref-staging-stage-result). The legacy `stage_provider` receives an observation and forwards its pose through [set_pose](#ref-actor-set-pose).

{{related}}
