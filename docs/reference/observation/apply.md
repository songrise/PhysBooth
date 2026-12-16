<!-- status: ready -->
<!-- observation/apply -->

Run one batch of actions without requesting an image.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns a list of permitted results. Each action sees changes made earlier in the batch. A nonempty batch counts as one step. Use [observe()](#ref-observation-observe) to inspect the result visually.

{{related}}
