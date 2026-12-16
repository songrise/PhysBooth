<!-- status: ready -->
<!-- camera/set_focus_distance -->

Set a fixed focus plane, for example to wait for a person to walk into focus.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Focus distance is independent of the focal length of the lens.

## Example

{{example}}

## Results and side effects

{{returns}}

Success selects MF. Moving the camera or changing focal length keeps the same distance relative to the camera. Use `set_auto_focus(True)` to resume continuous subject focus. Photographic observations include `focus_mode` and `focus_distance`. A request closer than the lens can focus stops at its nearest achievable plane. The photographic receipt includes `focus_limited=True` and the observation withholds the numeric distance while limited.

## Availability

{{permissions}}

{{related}}
