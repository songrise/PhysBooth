<!-- status: ready -->
<!-- camera/camera_meter_uv -->

Read the light at a point in the picture. Choose separately whether to use or lock that measurement.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

{{diagram}}

## Example

{{example}}

{{comparison}}

## Results and side effects

{{returns}}

Photographic feedback includes the spot coordinates and EV100. A measurement failure leaves the previous exposure and lock intact. To meter and lock in one call, use [meter_spot](#ref-camera-camera-meter-spot).

## Availability

{{permissions}}

{{related}}
