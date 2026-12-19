<!-- status: ready -->

Build an immutable shot from installed scene and actor choices.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

The constructor checks names and duplicate props. [PhysBooth.from_preset](#ref-session-from-preset) accepts the recipe just like a [catalog entry](#ref-session-shot-presets). Call `env.validate()` to check it against your installed assets. The same recipe can be reused across tasks.

{{related}}
