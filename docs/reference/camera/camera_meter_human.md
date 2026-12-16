<!-- status: ready -->

Metering the head in a backlit portrait reveals more facial detail but can clip highlights in the street.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

`subject` selects a body anchor, such as `head`, `chest` or `left_hand`. The camera projects it into the frame for a spot reading. The Python shortcut defaults to `head` and `adjust_exposure=False`.

## Results and side effects

{{returns}}

Set `adjust_exposure=True` to use the reading and lock it before taking the shot. Otherwise a fresh automatic reading can replace it. An out-of-frame target is skipped. In automatic modes, release an existing AE lock before requesting an exposure change.

## Availability

{{permissions}}

See [AE lock](#ref-camera-set-ae-lock) for the difference between a held reading and a new one.

{{related}}
