# PhysBooth release QA

Run from a source checkout on Linux with the local scene library, YBot, Blender, the SDK dependencies and NumPy. This developer tool is outside the Python distribution. It uses the real SDK and renderer, with an observer inside the test worker for independent checks. It does not call any model API, save the scenes or change planner observations.

```bash
export PYTHONPATH=src
export PHYSBOOTH_ASSETS="$PWD/assets-local"
export PHYSBOOTH_BLENDER="$(command -v blender)"  # or an absolute path
OUT="$(mktemp -d /root/autodl-tmp/.cache/tmp/pb-release-XXXXXXXX)"
python -m scripts.release_qa --list
python -m scripts.release_qa --output "$OUT" --workers 2
```

## Scene audit

Run the asset checks independently on CPU without a renderer, YBot or a model service. The default full release command also runs these checks and includes their result in the overall exit status.

```bash
AUDIT="$(mktemp -d /root/autodl-tmp/.cache/tmp/pb-scenes-XXXXXXXX)"
python -m scripts.release_qa --group scene_audit --output "$AUDIT" --workers 2
python -m scripts.release_qa --group scene_audit --output "$AUDIT" --scene metro_concourse --resume
python -m scripts.release_qa --group scene_audit --output "$AUDIT" --report-only
```

Each scene opens in a separate factory-startup Blender process with script execution disabled. The audit reads the original scene, tries lighting variants in memory and never saves the file. Logs and per-scene JSON go in `scene_audit/` under the output directory. Start with `scene_audit/REPORT.md` or `scene_audit/report.json`. A filtered report uses the `selection-` prefix. Resume reuses successful or review results while code, metadata, Blender and asset stamps match. Use a fresh directory if a file was replaced while preserving its size and modification time.

| Area | Evidence and checks |
|---|---|
| Structure | Active scene, additional scenes, six expected root collections, loose objects and scene units |
| Cameras | Every declared viewport, camera constraints, animation, focus overrides, scaling and marked or fallback support rays at authored focal length |
| Collision | SDK source roles, case-sensitive rule match counts, zero matches, suspicious substrings, hidden paths, evaluated instances, room bounds and collision-only proxies |
| Lighting | Saved World, visibility, common branch, shader factor and both switches for paired scenes, plus inactive lights linked through another visible path |
| Dependencies | Packed counts and external files for images including HDRIs, fonts, volumes, libraries, movies, sound and caches |
| Geometry | Singular transforms, empty material slots referenced by faces, small floor mesh normals and downward hits on missed support rays |

See the [scene contract](../../docs/scene-catalog.md). Invalid physical roles, broken bindings, unusable declared cameras, missing required files and stale explicit support marks block release. Unmatched patterns, non-unit camera scales, naming heuristics and suspicious geometry require review. Unlisted cameras and differing saved defaults are informational. The audit samples the saved frame. It does not simulate lux, verify every normal, trace all animation frames, or replace the [360-degree review](../../docs/scene-review.zh.md).

## Render checks

The default is one GPU worker. Use two only if memory permits. Each case opens a fresh session using the default viewport and lighting, YBot with explicit `initial_placement="standing"` for support checks, the joint task, draft previews at 3 samples and a draft final at 6 samples. Width defaults to 384 px. Override with `--device cpu`, `--width` and `--seed` (default 617). These are functional captures. Use separate production-quality tests for image quality.

| Group | Coverage |
|---|---|
| `baseline` | The 50 release scenes with full-frame generic zoom. Reset and shoot without moving. |
| `matrix` | 70 Blender sessions covering all 68 supported body/lens pairs, including two extra phone scenes. The Brutalist Hall full-frame control is shared with baseline. This samples scenes per pair. |
| `actions` | Six scenes on three bodies. Each uses a distinct deterministic seed, four validated action batches and a final capture after restoring and releasing the first checkpoint. |

The render set has 125 unique sessions in addition to the 50 scene audits. The host also checks acceptance or rejection of all 184 profile combinations, including unsupported pairs. When adding lenses, update the matrix in `cases.py` and run the coverage test. Keep the 50-scene list explicit so missing assets cannot silently reduce coverage.

## Rerun and inspect

```bash
python -m scripts.release_qa --output "$OUT" --resume
python -m scripts.release_qa --output "$OUT" --group matrix --scene yearbook_studio --resume
python -m scripts.release_qa --output "$OUT" --case seq_06_curved_staircase --report-only
python -m scripts.release_qa --output "$OUT" --report-only
PYTHONPATH=src:tests python -m unittest -v test_release_qa test_scene_audit
```

Use a dedicated directory on a filesystem that permits executing the temporary Blender launcher. Use a single driver per directory. Resume keeps completed pass/review sessions with matching settings, code fingerprint and file size/mtime for Blender, scene, manifest, collision settings and YBot. It moves superseded cases to `previous/`. Use a fresh directory after changing external textures or drivers. Reporting alone reads saved evidence, never launches Blender and does not certify that the local install still matches. Supply the original seed for that run.

The full report is `REPORT.md`, `report.json` and three JPEG sheets. Filtered reports use the `selection-` prefix so they cannot overwrite the full summary. Regenerate the full report after a targeted rerun. Each case has its own `result.json` with the seed, timings, observations, actions and receipts or failure details. Successful sessions also retain JPEG captures, `probes.jsonl` and `support.json`. Keep these internal because they contain privileged diagnostics.

| Exit | Interpretation |
|---|---|
| 0 | All selected checks passed. Check the scope before releasing. |
| 1 | Missing or invalid evidence, unsuccessful SDK operation, profile mismatch or state invariant failure. |
| 2 | Completed with review findings. Invalid CLI arguments also exit 2 without a new report. |

The action checks cover manual exposure and WB, autofocus and minimum focus distance, movement and yaw, zoom where available, filters, light deployment and removal, preflash, TTL, exposure motion, travel accounting and checkpoint restoration. Random manual exposure can intentionally produce very dark or bright images. Compare reported settings and the underlying state, without requiring pixel equality after restore.

Review triggers include a missing support hit or a vertical gap greater than 20 mm in either direction at the lowest vertex on each side, obstructed/out-of-frame head or chest, a head in the bottom 15% of the frame, suspicious image statistics and explicitly limited actions. An asterisk separately flags waist or foot sightlines. These sparse probes can miss partial occlusion, uneven support or transparent geometry. Inspect the sheets and the scene before calling a placement physically wrong.

## Long-session consistency

Run this check separately from the 50-scene sweep. It needs the local YBot asset, Blender and NumPy. GPU process monitoring uses nvidia-smi when available. Each invocation creates a **new** directory.

```bash
python -m scripts.release_qa.consistency --sequence mixed --device gpu --output "$OUT/mixed"
python -m scripts.release_qa.consistency --sequence inverse --device gpu --output "$OUT/inverse"
python -m scripts.release_qa.consistency --report-only --output "$OUT/mixed"
```

The default studio fixture uses a standing YBot, manual exposure, AF-C, an area light, 96 px preview width and 1 spp. Every step sends one SDK action and captures a fresh image. Reset and a controlled baseline precede the counted actions. No checkpoint restores occur. Use `--cycles N` for 20N actions and `--seed` to vary their magnitudes. The mixed sequence alternates body yaw, elbow bend, camera controls, ISO and light settings with reverse operations every 20 steps. The inverse sequence unwinds a single stack of 10N local camera movements in reverse order. The test assumes unobstructed movement and a visible, focusable subject. A placement limit in another scene requires review.

Check `result.json` for maximum errors, endpoint deviations and resource statistics. The host compares SDK receipts and device inventory with evaluated Blender state and independently computes the expected motion, pose, light power and focus depth. Limits include 0.1 mm per position component and focus depth, 0.001 degrees in camera orientation and 0.0001 W in lamp power. Meter and pixel differences at endpoints are diagnostic. A changed pixel hash alone does not fail the geometry check.

The worker writes `blender.jsonl` privately. The host writes `sdk.jsonl` per step and polls Linux process counters in `samples.jsonl` about every 250 ms plus query time. RSS peaks use kernel high-water marks. GPU memory is sampled by worker PID and may miss brief peaks. A null value indicates no measurement. File descriptor counts are post-step samples. Workspace usage excludes the separately tracked worker log. Check worker exit, workspace cleanup and Blender data counts alongside the trends. No fixed memory budget is enforced.

## Batch atomicity

Run this separately in a fresh directory. The default is 10 rounds of 10 failures, on the Studio fixture with YBot and one area light. Resource monitoring uses the long-session sampler.

```bash
python -m scripts.release_qa.atomicity --device gpu --output "$OUT/atomicity"
python -m scripts.release_qa.atomicity --cycles 1 --samples 64 --device gpu --output "$OUT/atomicity64"
```

Each batch must change at least one live field before failing. Eight cases use a real invalid action after successful operations. In the two late cases, the dedicated QA worker throws after the original step capture returns and before the transaction commits. Only the QA worker recognizes the last ISO action as the injection marker. The public protocol stays unchanged.

Read `result.json` for the outcome. `transaction_pass` requires the expected executed prefix, error, index, rollback route, restored SDK counters and inventory, and matching state immediately after rollback. `transactions.jsonl` holds the Blender snapshots before any recovery capture. Temporary images and unused animation blocks are excluded from identity checks. `trials.jsonl` records the per-batch checks and image diagnostics. The next capture is compared to the preceding capture using Replay camera tolerances, including 0.0001 EV absolute tolerance on meter deviation. Pixel differences are diagnostic. A mismatch in either check, a failed checkpoint check or a cleanup failure gives a nonzero exit. A shift that persists across multiple batches may register only on its first occurrence. Compare the first and final snapshots for persistent changes.

## Temporary render settings

Run the small Blender fixtures from the repository root with a writable scratch directory.

```bash
"$PHYSBOOTH_BLENDER" --background --factory-startup -Y --python-exit-code 1 --python tests/blender_render_state.py
"$PHYSBOOTH_BLENDER" --background --factory-startup -Y --python-exit-code 1 --python tests/blender_render_buffers.py
```

The fixtures exercise nested scopes, preset and capture failures, EXR and PNG output,
shutter curves, temporary cameras, sample seeds, TTL and the final exposure update.
The capture fault tests replace the linear render with known pixels. The meter tests
use Cycles. A failed property restoration must log the field, attempt the other
restorations and stop the worker.

When adding temporary settings, include dependent properties in the same restore
group in `_engine/render_state.py`. Keep the independent checks in `render_probe.py`
and test a nondefault starting value. The atomicity worker uses this probe before
the next capture can overwrite a leaked setting.

## Extended interaction release check

This developer-only sweep uses the public SDK and a read-only worker probe. Use an immutable checkout and a fresh output directory. Set the Blender and asset environment variables above, plus `PHYSBOOTH_SMPLX_DATA` (SMPL-X add-on data folder) and `PHYSBOOTH_ROKOKO_ADDON` (local add-on folder). Run from the repository root. No provider credentials are needed for the local sweep.

```bash
python -m scripts.release_qa.interactions --group pilot --output "$OUT/cases"
python -m scripts.release_qa.interactions --group all --resume --output "$OUT/cases"
python -m scripts.release_qa.interaction_report "$OUT"
```

The pilot uses Yearbook Studio, Moroccan Riad and Record Shop. The full roster requires 50 scenes, 66 initial viewports, 82 viewport/lighting pairs and 8 additional G9 sessions. It contains 766 captures if every operation succeeds. Select a group with `--group interaction`, `--group view` or `--group g9`, and filter using repeatable `--scene ID`. Device choices are `--device cpu` and `--device gpu`. Use one writer per case. Resume compares the original device, code fingerprint, selected asset metadata and evidence files. Failed or mismatched attempts move to `previous/`. Do not resume a paid staging run via this command.

| Group | What is exercised |
|---|---|
| interaction | 50 deferred YBot sessions. Initial view, pose, orbit, truck, dolly, zoom, AF-C, matrix/human/spot metering, AEL reframing, manual exposure, area light, reflector, dimming, removal, front flash, TTL rear flash with simultaneous roll and zoom twice, checkpoint restore, release and final photograph. |
| view | The other 32 viewport/lighting combinations. Explicit standing initialization and a final photograph. A support failure here can coexist with a valid deferred first view. |
| g9 | Eight extra sessions with Ariel or Renata. SMPL-X, Rokoko, gaze, the same camera and light sequence, and two explicit seated targets. |

The first two groups use a width of 384 px and 3/6 samples. G9 uses 768 px and 12/64 samples. Check `REPORT.md`, `report.json`, `interaction.jpg`, `view.jpg` and `g9.jpg`. The final photograph follows checkpoint restoration. Intermediate images such as `lit.jpg` and `motion-vf.jpg` show edits before restoration. Each case stores privileged geometric observations locally, separate from planner feedback. Review flags include a sole sample over 20 mm away from support, possible visibility loss, potential surface crossings and extreme exposure. A crossing of the straight chord between captures does not prove the camera moved through a wall. The report checks the worker camera against the SDK wrapper after scale normalization. A cached, unpowered flash rig is excluded from authored lights. CPU and memory peaks are per session. GPU memory is sampled per Blender process.

The report can be regenerated during a run. It uses the current local release roster and checks input fingerprints. Its exit code covers the interaction roster only. Zero means pass, 1 indicates a failure, 2 indicates unfinished work and 3 requires visual review. Companion reports are read independently when present. Save the existing scene audit, matrix and actions groups under `$OUT/audit`, `$OUT/matrix` and `$OUT/actions` respectively. Consistency and atomicity folders are `mixed`, `inverse`, `atomicity` and `atomicity64_full`. Compare the default 1 spp atomicity run against `--cycles 10 --samples 64` if a low-sample reading differs. Keep both results.

### Optional language test

Only when separately authorized, run the paid example once. It sends one language request and two image requests to OpenAI. It requires a configured local lifting service and the native G9 asset. The example verifies the committed pose, the two calibrated views, the stage and retargeting traces, then replays the recording locally. Judge the physical contact and camera metadata independently of the generated figure's apparent size.

```bash
python examples/language_staging.py "$OUT/live" --live --riad --actor ariel_floral_pixie
```
