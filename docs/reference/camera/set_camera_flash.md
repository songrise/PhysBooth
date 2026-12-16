<!-- status: ready -->

Use a small burst of on-camera flash to bring out the subject against Hong Kong’s night traffic. Both frames use the same manual exposure.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Set `enabled=True` to fire the flash. Choose an `output_level` fraction from the equipped flash, or use `ttl_enabled=True` for automatic output. `sync` selects `front` or `rear` curtain timing.

## Results and side effects

{{returns}}

The camera carries the flash as it moves. `output_level` is a fraction of full flash output, independent of the shutter time. Check `camera["flash"]` after capture for the flash state. Use `enabled=False` to turn it off.

## Availability

{{permissions}}

See [flash timing](#manual-flash) for a rear-curtain example.

{{related}}
