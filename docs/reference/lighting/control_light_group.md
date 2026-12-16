<!-- status: ready -->

Move or adjust all lamps in the active group together.

## Example

Rotate the [three-point setup](#ref-lighting-apply-lighting-preset) by 45° around the head. The key (1), fill (2) and rim (3) keep their power and distance. Compare the shadow beside the nose.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

Each call starts from the current light positions. The new radius is `(distance + distance_delta) × (1 + scale_delta)`. A lamp at 2 m moves to 3 m when you add 0.5 m and scale by another 20%.

The group keeps its pivot. Changing the distance can change the illumination even when you leave lamp power unchanged.

## Availability

Deploy at least one emitter and pass at least one permitted setting. The task can restrict placement, power and colour separately.

{{permissions}}

{{related}}
