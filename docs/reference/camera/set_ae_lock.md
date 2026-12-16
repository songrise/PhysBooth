<!-- status: ready -->

Meter a bright classroom window, then release the lock without moving the camera. Compare the desks in the shadows.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Pass `True` to hold the current metered reference or `False` to let the camera meter again. Here `meter_spot` reads the window and locks the exposure in one call.

## Results and side effects

{{returns}}

In aperture or shutter priority the camera uses the locked reading when choosing the other setting. Manual mode keeps your chosen exposure settings. Check `camera["ael_active"]` on the observation.

## Availability

{{permissions}}

To target a person, see [subject metering](#ref-camera-camera-meter-human).

{{related}}
