<!-- status: ready -->
<!-- staging/generate -->

Implement this callback to propose a posed image for each calibrated view.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Return a Pillow image with the original width and height. Staging rejects a changed image size before it invokes [lift](#ref-staging-lift).

{{related}}
