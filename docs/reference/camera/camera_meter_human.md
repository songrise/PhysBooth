<!-- status: ready -->

Metering the head in a backlit portrait reveals more facial detail but can clip highlights in the street.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

Set `adjust_exposure=True` to use the reading. Then call `env.planner.camera.set_ae_lock(True)` to hold it for the shot. Otherwise a fresh automatic reading can replace it. An out-of-frame target is skipped. In automatic modes, release an existing AE lock before requesting an exposure change.

## Availability

{{permissions}}

See [AE lock](#ref-camera-set-ae-lock) for the difference between a held reading and a new one.

{{related}}
