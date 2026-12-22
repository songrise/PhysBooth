# Recording and replay

## Host logging and recording

Enable standard Python logging in your application. The SDK configures no global handlers. You can select `physbooth.session`, `.setup`, `.blender`, `.camera`, `.lighting`, `.actor`, `.state` or `.capture` independently under the `physbooth` namespace.

```python
import logging
from physbooth import PhysBooth, Recorder

logging.basicConfig(level=logging.INFO)
with PhysBooth(width=384) as env:
    rec = env.attach(Recorder("runs/portrait", images="all", diagnostics=True))
    env.reset()
    env.camera.zoom(55)
    env.shoot()
if rec.error:
    raise rec.error
print(rec.path)
```

Attach before `reset()`. Each session gets a fresh directory, with a unique suffix if the requested destination already exists. Read `rec.path` after each session. The default without a recorder leaves no persistent archive. Host code can also attach an object with `on_event(event)`. This synchronous hook receives a copy of each event. Avoid calling the environment from a hook. A failing listener is detached for this session and logged. Recorder failures are available in `rec.error` and do not trigger retries or change completed operations.

- `manifest.json` identifies the SDK, Blender, camera, task and simulation settings. Prepared scene and character copies, collision rules and resolved equipment are hashed. External textures are outside this check.
- `events.jsonl` records ordered requests and outcomes. A state ID labels a revision, including captures that could change exposure or focus. Checkpoints reference the saved revision. A restore returns to that ID. An interrupted request may have an unknown outcome. Never retry it automatically.
- `captures/<id>/metadata.json` includes the readout filtered by the observation policy and a SHA-256 of the original RGB bytes. Choose `images="none"`, `"final"` (default) or `"all"` and `image_format="png"` (default) or `"jpg"`. JPEG is only for viewing. Snapshots stay private and temporary.
- `summary.json` is written on close. `diagnostics/errors.jsonl` records failures. `diagnostics=True` adds private sensor and exposure data. `worker_log="on_error"` saves the worker output after a failure. Choose `"none"` or `"always"` to override. Treat archives as host data. Diagnostic files may contain paths and scene geometry. Only forward public observations and action responses to the planner.

## Performance profiling

Choose `Recorder("runs/profile", profiling=True)` for per-request `profiling.jsonl` and aggregates in `summary.json`. For an in-memory profile without a recording, attach `profiler = env.attach(Profiler())` before reset and read `profiler.summary` after shooting. The profiler starts fresh on reset. Both options can run together.

The counters include launch preparation, tracked actions, capture, rollback and checkpoint operations. They exclude idle time between calls, status/schema queries, shutdown and writing the completed event. The separate session duration includes elapsed time between calls. Worker CPU time can exceed wall time across threads. Peak RSS is the Linux worker process high-water mark in MiB, separate from GPU memory.

Use `exclusive_ms` for additive breakdowns. `inclusive_ms` includes nested work, so a preflash includes the Cycles renders it invokes. `sdk.ipc_wait` is the exchange time outside the measured worker transaction, including Blender startup on initialization, transport and diagnostic export. `sdk.processing` includes validation and request logging. A lost request has no confirmed worker timing.

Version 0.2.1 adds [staging events and profiling](staging.md#staging-logs-and-profiling-021). One attempt covers preflight, reference views, generation, lifting and pose application. For a compatible lifting service, the profile includes request-scoped PyTorch CUDA peaks and multiview consistency.

## Replay and offline comparison

Replay requires a matching SDK version. Use the original SDK checkout to
replay 0.2.5 recordings. Version 0.3.0 includes the lens model and filter
inventory in the equipment checksum and records the active filters per frame.
Replay also checks the selected shading table, radial model version, ISP
compensation fraction, PSF model and its calibration data. Use the original checkout for older calibrations.

A session can be replayed from a closed recording. For a small CPU example using only the bundled studio, run from the checkout with a new destination each time.

```sh
python examples/branches.py runs/original
python -m physbooth replay runs/original --output-dir runs/repeated
python -m physbooth view runs/original --comparison runs/repeated --output runs/compare.html
```

Open the HTML locally. Select a capture to follow its ancestry, use the left and right arrow keys, play the timeline, or drag the wipe between original and repeated exposures. The **Viewfinder** button toggles the original compact camera strip and any visible spot target. For a single recording, omit `--comparison`. HTML export embeds JPEG previews, the displayed action parameters and camera readouts. It requires no server or external JavaScript. Check the contents before sharing.

```python
from physbooth import replay, visualize

report = replay("runs/original", "runs/repeated")
print(report["metadata_match"], report["pixel_exact"])
visualize("runs/original", "runs/compare.html", comparison="runs/repeated")
```

For an optional two-light portrait with local assets, use `python examples/branches.py runs/afterhours --afterhours --device gpu --width 1152`. To reproduce the earlier lightweight configuration, append `--preview-preset draft --final-preset draft --samples 24 --final-samples 72`. Set `PHYSBOOTH_ASSETS` to the library with `afterhours` and `ariel_floral_pixie`. Each branch starts at the same checkpoint. The example restores the warmer setup for the final shot.

### What replay checks

Since 0.3.1 a recording can include `asset_source` with the dataset repository, commit and scene version. Replay still verifies the original inputs by hash, even if the scene version is unchanged. Recordings made with 0.3.0 also work. To recover a managed scene, use `python -m physbooth setup scenes SCENE --revision SHA --assets ./reproduction` and supply matching character assets if needed.

Use trusted recordings, including the asset library. SHA-256 checks detect accidental edits. They do not authenticate a session. Replay and the offline viewer require the current SDK, recording schema, protocol and contact algorithm. Each recording must contain digests for the manifest, event stream and any retained images. Record a new session after a format change. The reader verifies event pairs, revision links and live checkpoint references. An incomplete or ambiguous transaction stops replay. Pre-execution rejections and confirmed rollbacks are listed as skipped requests.

Replay opens a fresh worker with the original SDK configuration, seed and render settings. It checks input hashes and resolved scene metadata before launching Blender, verifies the Blender version and Cycles device, maps saved checkpoints to new handles and executes the committed actions in order. Metering and capture run again on the physical simulator. Recorded pose actions need no external staging provider. The archive includes no scene, character asset, checkpoint file or external textures. Executable and library paths come from the replay host.

`replay.json` compares action batches, task transitions, counters, public receipts and camera values using a numeric tolerance of 1e-5 (absolute and relative). Only the rendered meter deviation (`meter_deviation_ev`) allows an absolute tolerance of 0.0001 EV. A rejected cross-task restore is skipped only when the log confirms the target belongs to an earlier task generation. Pixel verification uses the SHA-256 of the original uncompressed RGB bytes, including when images were omitted. Retain PNGs to also measure mean and maximum absolute channel differences on the 8-bit scale. GPU and denoiser variability can change pixels. Use `--strict-pixels` to fail after writing the report on any RGB mismatch. The HTML reports pre-JPEG differences. Source recordings remain untouched.
