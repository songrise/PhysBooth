<!-- status: ready -->
<!-- camera/set_shutter_speed -->

Change how long the sensor collects light. On this Hong Kong street, watch the red tail lights while the signs stay sharp. At f/4 the slower shot uses a lower ISO to keep brightness similar.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

Set the camera to M or S before calling `cam.set_shutter_speed("1/4")`. In M you also choose aperture. In S the camera sets it for you. In A the camera controls shutter speed.

## Parameters

{{parameters}}

Choose a supported shutter string from the [active camera settings](#ref-equipment/camera-settings). The Python wrapper also accepts a duration in seconds and converts it to a fraction. The selected value must match an available speed.

## Results and side effects

{{returns}}

The speed stays selected in manual mode until you change it. A longer exposure increases the light collected and can blur moving objects. This pair uses `motion_blur=True` to integrate animated traffic, disables handheld shake and turns sensor noise off.

To move the camera during a shot, see [exposure motion](#ref-camera-set-exposure-motion).

## Availability

{{permissions}}

If the camera rejects a speed, check `allowed` in the [error details](#ref-errors-request-error/behavior).

{{related}}
