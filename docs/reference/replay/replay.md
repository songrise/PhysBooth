<!-- status: ready -->
<!-- replay/replay -->

Repeat a trusted recording with the matching assets and renderer to check reproducibility.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

Continue from [the Recorder example](#ref-replay-recorder/example). Use a fresh directory and HTML filename on each run. Open the printed file in a browser to compare the two runs.

{{example}}

## Behavior

{{returns}}

Returns a comparison dictionary and saves `replay.json`. Inspect `metadata_match` for differences in state and `pixel_exact` for exact RGB agreement.

A completed replay can still report differences. Inspect `report["captures"]` for per-frame camera matches and mean absolute pixel errors on a 0–255 scale.

{{related}}
