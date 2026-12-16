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
python -m scripts.release_qa --group scene_audit --output "$AUDIT" --scene metro --resume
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
| `baseline` | The 34 release scenes with full-frame generic zoom. Reset and shoot without moving. |
| `matrix` | 23 real sessions covering all 21 supported body/lens pairs, including two extra phone scenes. The Brutalist full-frame control is shared with baseline. This samples scenes per pair. |
| `actions` | Six scenes on three bodies. Each uses a distinct deterministic seed, four validated action batches and a final capture after restoring and releasing the first checkpoint. |

The render set has 62 unique sessions in addition to the 34 scene audits. The host also checks acceptance or rejection of all 33 profile combinations, including unsupported pairs. When adding lenses, update the matrix in `cases.py` and run the coverage test. Keep the 34-scene list explicit so missing assets cannot silently reduce coverage.

## Rerun and inspect

```bash
python -m scripts.release_qa --output "$OUT" --resume
python -m scripts.release_qa --output "$OUT" --group matrix --scene yearbook --resume
python -m scripts.release_qa --output "$OUT" --case seq_06_stairs --report-only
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
