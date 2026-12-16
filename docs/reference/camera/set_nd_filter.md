<!-- status: ready -->
Use neutral density to admit less light while keeping the chosen aperture. In aperture priority this can give a longer shutter time.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Choose 1–10 whole stops. Zero removes the filter. Each stop halves the incident light.

## Example

Start a joint session with `Equipment(filters="all")` and call `env.reset()` first.

{{example}}

## Results and side effects

{{returns}}

ND affects the meter, ambient light and flash, including TTL. An unlocked automatic camera can compensate up to its limits. AE lock preserves the locked reference. The viewfinder shows the selected stop count. Settings persist across photographs and are restored with checkpoints.

## Availability

{{permissions}}

{{related}}
