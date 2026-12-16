<!-- status: ready -->
Soften highlights by scattering light before the sensor clips. White mist produces more broad veiling light than black mist.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Choose an equipped kind and a strength string from `1/8`, `1/4`, `1/2` and `1`. Use `off` without a strength to remove it.

## Example

Start a joint session with `Equipment(filters="all")` and call `env.reset()` first.

{{example}}

## Results and side effects

{{returns}}

Fitting a new diffusion filter replaces the previous one. The bare lens PSF and any ND filter remain in effect. Look for changes around bright edges and in the surrounding shadows. Settings persist across photographs and are restored with checkpoints.

## Availability

{{permissions}}

{{related}}
