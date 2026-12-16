<!-- status: ready -->
<!-- camera/set_focus_distance -->

Set a fixed focus plane, for example to wait for a person to walk into focus.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Pass a positive finite distance in metres along the optical axis. The distance is measured from the camera to the plane perpendicular to that axis. It is independent of the lens focal length in millimetres.

## Example

{{example}}

## Results and side effects

{{returns}}

Success selects MF. Moving the camera or changing focal length keeps the same distance relative to the camera. Use `set_auto_focus(True)` to resume continuous subject focus. Photographic observations include `focus_mode` and `focus_distance`. A request closer than the lens can focus stops at its nearest achievable plane. The photographic receipt includes `focus_limited=True` and the observation withholds the numeric distance while limited.

## Availability

{{permissions}}

{{related}}
