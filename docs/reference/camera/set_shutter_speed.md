<!-- status: ready -->
<!-- camera/set_shutter_speed -->

Watch the train windows on the right of the subway platform. They merge into a streak at 1/4 s while the platform signs stay sharp. Both shots use f/2.8. Lowering ISO from 3200 to 100 keeps brightness similar.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

Set the camera to M or S before calling `cam.set_shutter_speed("1/4")`. In M you also choose aperture. In S the camera sets it for you. In A the camera controls shutter speed.

## Parameters

{{parameters}}

Check the [active camera settings](#ref-equipment/camera-settings) for supported speeds.

## Results and side effects

{{returns}}

The speed stays selected in manual mode until you change it. A longer exposure increases the light collected and can blur moving objects. This pair uses `motion_blur=True` to capture the moving train, disables handheld shake and turns sensor noise off.

To move the camera during a shot, see [exposure motion](#ref-camera-set-exposure-motion).

## Availability

{{permissions}}

If the camera rejects a speed, check `allowed` in the [error details](#ref-errors-request-error/behavior).

{{related}}
