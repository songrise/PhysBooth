<!-- status: ready -->
<!-- camera/place_spherical -->

Choose an absolute viewpoint around a person using a body landmark as the centre.

## Example

Move 35° towards the subject’s left. Both views aim at the chest from a requested radius of 2.8 m and an elevation of 5°. The green camera marks each requested viewpoint.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

After resolving obstacles the camera aims at the pivot from the position it reached. It uses world up to rebuild the orientation, so a previous roll need not survive.

## Availability

{{permissions}}

{{related}}
