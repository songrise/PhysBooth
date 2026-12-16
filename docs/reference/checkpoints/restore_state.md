<!-- status: ready -->
<!-- checkpoints/restore_state -->

Return to a previously saved scene within the same task.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns True on success. The checkpoint remains available for another restore. A task change invalidates it for restoration. Use [observe()](#ref-observation-observe) for a fresh preview.

[Compare two camera moves](#ref-checkpoints-save-state/example) from one checkpoint.

{{related}}
