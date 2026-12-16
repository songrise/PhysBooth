<!-- status: ready -->
<!-- staging/smplx_pose -->

Describe a full-body pose for [set_pose](#ref-actor-set-pose) or return one from a pose provider.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

The constructor validates vector lengths and finite values. Its `to_dict()` method omits `translation` when unset. On first placement you can specify a support point or use the scene’s standing position.

{{related}}
