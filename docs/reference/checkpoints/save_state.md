<!-- status: ready -->
<!-- checkpoints/save_state -->

Keep the current scene for a later alternative shot.

## Example

Try two views from the same spot in the Record Shop. Restoring the checkpoint before the right pan brings the camera back to its original heading.

{{comparison}}

{{example}}

## Python interface

{{signature}}

{{parameters}}

## Behavior

{{returns}}

Returns an opaque handle and consumes one live checkpoint slot. Save the handle to [restore](#ref-checkpoints-restore-state) or [release](#ref-checkpoints-release-state) it later.

{{related}}
