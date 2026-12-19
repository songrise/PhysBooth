<!-- status: ready -->

Compare the plaster walls under the lanterns in the Moroccan riad. At 3500 K the camera removes more of the warm cast. At 7500 K the same light looks amber. The exposure stays fixed.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

A setting of 6500 K preserves the profile gains.

## Results and side effects

{{returns}}

Use `cam.set_white_balance(mode="auto")` to let the ISP estimate the temperature. The setting persists across shots and task changes. Photographic observations report the mode and applied temperature in `camera["white_balance"]`. Automatic mode estimates a single temperature per capture from the average blue-to-red ratio of usable Bayer cells. A dominant color may bias the estimate. With fewer than eight usable cells it falls back to 6500 K and reports `fallback=True`.

## Availability

{{permissions}}

Enable the ISP and grant `isp.white_balance`. A fixed task permission freezes the choice of mode. To freeze the temperature too, initialize with a manual value.

{{related}}
