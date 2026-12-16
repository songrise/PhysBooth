<!-- status: ready -->

Compare the same sunlit desks in American Classroom. The cooler setting gives the walls a blue cast. Raising the white balance temperature warms the image while the light, metering and sensor exposure stay fixed.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Pass an integer temperature from 2500 to 10,000 K for a fixed setting, or pass only `mode="auto"`. Higher settings warm the same scene. The default of 6500 K preserves the profile gains.

## Results and side effects

{{returns}}

Use `cam.set_white_balance(mode="auto")` to let the ISP estimate the temperature. The setting persists across shots and task changes. Photographic observations report the mode and applied temperature in `camera["white_balance"]`. Automatic mode estimates a single temperature per capture from the average blue-to-red ratio of usable Bayer cells. A dominant color may bias the estimate. With fewer than eight usable cells it falls back to 6500 K and reports `fallback=True`.

## Availability

{{permissions}}

Enable the ISP and grant `isp.white_balance`. A fixed task permission freezes the choice of mode. To freeze the temperature too, initialize with a manual value.

{{related}}
