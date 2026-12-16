<!-- status: ready -->
<!-- camera/set_white_balance -->

Adjust the camera's color response while keeping the light sources, metering and sensor exposure unchanged.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Pass an integer temperature in kelvin for a fixed setting, or pass only `mode="auto"`. Higher settings warm the same scene. The default of 6500 K preserves the profile gains.

## Example

{{example}}

## Results and side effects

{{returns}}

The setting persists across shots and task changes. Photographic observations report the mode and applied temperature in `camera["white_balance"]`. Automatic mode estimates a single temperature per capture from the average blue-to-red ratio of usable Bayer cells. A dominant color may bias the estimate. With fewer than eight usable cells it falls back to 6500 K and reports `fallback=True`.

## Availability

{{permissions}}

Enable the ISP and grant `isp.white_balance`. A fixed task permission freezes the choice of mode. To freeze the temperature too, initialize with a manual value.

{{related}}
