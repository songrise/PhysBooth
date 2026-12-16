<!-- status: ready -->

The white mist filter softens highlights on the cheek and spreads the glow around the carousel bulbs. Both frames use the same area light and an 80 mm lens at f/2.8, 1/30 s and ISO 200.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

At the same strength, `white_mist` scatters more light into the surrounding shadows than `black_mist`.

## Results and side effects

{{returns}}

Equip the filter before reset with `Equipment(filters=["white_mist"])`. To remove it, call `cam.set_diffusion_filter("off")`. Fitting a new diffusion filter replaces the previous one. The bare lens PSF and any ND filter remain in effect. Look for changes around bright edges and in the surrounding shadows. Settings persist across photographs and are restored with checkpoints.

## Availability

{{permissions}}

{{related}}
