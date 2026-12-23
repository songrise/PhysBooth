# Installation and scene setup

A local photography simulator for planners, search algorithms and interactive scripts. The host imports a Python SDK. Each session owns a headless Blender process, communicates over a private socket pair and returns RGB photographs, camera readings and action receipts. You supply the policy. The built-in studio and articulated mannequin run offline without A3Pose, character downloads, model weights or API keys.

The host SDK and shared settings use **Apache-2.0**. The Blender worker and backend use **GPL-3.0-or-later**. The wheel contains both components. See [LICENSE](../LICENSE) for the file boundaries and [NOTICE](../NOTICE) for provenance. Scene and character assets have separate terms. See the [50-scene inventory](scene-inventory.csv).

The wheel contains the SDK, Blender worker, device profiles and viewer. Use the matching SDK kit for examples, documentation and scene metadata. The optional lifting extension installs separately. Blender, scene models, character assets and model weights are supplied separately.

## Quick start

Use Linux and Python 3.10 or later. The SDK includes the Hugging Face client. From a checkout, use `python -m pip install .`. For a local build, run `python -m pip install --no-index --find-links ./wheelhouse physbooth==0.3.1` with the wheels and dependencies in that directory. Pip prefers a compatible platform wheel. Blender uses NumPy if the native lens kernels are unavailable. Rendering defaults to CPU.

```sh
python -m pip install physbooth
# For restricted dataset access, sign in with an authorized account first.
# hf auth login
python -m physbooth setup
```

Setup downloads the starter assets for the website's Subway Platform example, checks Blender and Cycles, then guides you through installing XBot and YBot. You can also use an existing Hub login or `HF_TOKEN`. No Hub account is needed for the built-in studio below. For that example, run `python -m physbooth setup blender` after installation.

On Linux x86_64, setup reuses a compatible Blender 4.5 LTS or downloads the [official 4.5.18 build](https://download.blender.org/release/Blender4.5/) (378 MB, allow 2.5 GB of free space). It checks the pinned SHA-256, extracts into a temporary directory and verifies Cycles in background mode before publishing the installation. Use a patched Python with `tarfile.data_filter` for automatic installation. No administrator access or shell changes are needed.

```sh
python -m physbooth setup blender          # Blender only
python -m physbooth setup bots             # Both bots using an existing Blender
python -m physbooth setup --check          # Offline check of the default installation
python -m physbooth setup blender --check  # Offline check of Blender only
```

Only full setup and Blender setup can download Blender. The SDK and setup look for an explicit Blender path, `PHYSBOOTH_BLENDER`, the managed runtime, then `blender` on PATH. An invalid explicit path stops setup. For a custom installation outside PATH, pass the same executable to setup (`--blender`) and the SDK (`blender=`), or set `PHYSBOOTH_BLENDER`. The managed runtime lives under `~/.local/share/physbooth/runtimes/blender-4.5.18/`. If you upgrade the SDK offline, a previously managed 4.5.8 remains usable. Run `python -m physbooth setup blender` for the new runtime. Replay requires the original Blender version, which you can select with `--blender`. An absolute `XDG_DATA_HOME` replaces `~/.local/share` for both runtimes and the user asset library. Use `PHYSBOOTH_WORK_ROOT` to select a separate scratch volume for private working copies.

## Subway Platform

The [subway example](../examples/subway.py) uses the starter scene, the `farewell` preset and [XBot](characters.md#install-xbot-and-ybot). The [shot settings](../examples/subway.json) specify the framing, key light and rim light. No model calls are involved.

After setup, run this from a writable checkout or extracted SDK kit.

```sh
python examples/subway.py --device gpu
```

Omit `--device gpu` for CPU rendering. The script writes the metered preview to `auto.jpg` and the final photograph to `subway.jpg` in the working directory. The camera is steady and the train moves during the exposure.

## Local smoke test

```python
from physbooth import PhysBooth

with PhysBooth(width=384, preview_preset="draft", final_preset="draft") as env:
    initial = env.reset()  # Empty studio until the first pose
    env.actor.set_pose({"yaw_deg": -15})
    print(env.capabilities)
    checkpoint = env.save_state()
    trial = env.step([
        {"action": "zoom", "params": {"focal_length": 55}},
        {"action": "set_light", "params": {
            "device_id": "key", "distance": 2.2, "energy": 28,
            "azimuth": 35, "elevation": 20, "size": 1.3}},
    ])
    print(trial.camera, trial.results)
    trial.viewfinder.save('preview.jpg', quality=95)
    env.shoot().image.save("portrait.jpg", quality=95)
    env.restore_state(checkpoint)
    env.release_state(checkpoint)
```

For long renders, enable `logging.basicConfig(level=logging.INFO)` in your Python application before calling `reset()`. The `physbooth.blender` logger reports elapsed time every 10 seconds during long requests, with the latest recognized Cycles stage when available. Loading GPU kernels on first use may take several minutes. These messages do not change timeouts or add steps to recordings.

## Install scenes

```sh
python -m physbooth setup scenes                       # Starter assets only
python -m physbooth setup scenes hong_kong record_shop # Selected scenes
python -m physbooth setup scenes --all                 # Complete library
python -m physbooth setup presets                      # All poses, props and anchors
python -m physbooth setup scenes --check               # Verify managed assets offline
```

The first install resolves the public Hugging Face dataset to one commit. Additional scenes use that same commit, including their manifests, collision rules, poses and props. The library stores its revision and SHA-256 hashes in `.physbooth/asset-lock.json`. Ordinary SDK calls and `--check` work offline.

```sh
python -m physbooth setup scenes --list
python -m physbooth setup scenes --update --dry-run
python -m physbooth setup scenes --update
python -m physbooth setup scenes hong_kong --revision <full-commit-sha> --assets ./experiment
```

An update moves the entire managed library to one revision. Add `--all` to include newly available scenes. To reproduce a previous session, install its recorded revision in a separate directory and pass that directory as `assets` to the SDK. To switch an existing library to a specific commit, combine `--revision` and `--update`.

Run setup online once to adopt a 0.3.0 installation. Matching files are reused. An edited file blocks replacement, so preserve your edits and use a separate library if needed. Rerun the command after an interrupted transfer. Character files and unrelated local assets are outside the managed dataset.

After setup, try the website's starting pose.

```python
from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("subway_platform")["farewell"]
with PhysBooth.from_preset(shot, preview_preset="draft") as env:
    env.reset().image.save("subway.jpg")
```

## Scenes and subjects

### Discover and validate a scene

```python
from physbooth import PhysBooth, SceneCatalog

catalog = SceneCatalog()
choices = catalog.options("american_classroom")
print(choices.initial_viewports, choices.lighting_conditions)
start = "near_windows" if "near_windows" in choices.initial_viewports else "default"
with PhysBooth("american_classroom", initial_viewport=start,
               lighting_condition=choices.lighting_condition,
               camera="sony_a7") as env:
    first = env.reset()
    print(first.scene_options)  # also available as env.planner.scene_options
```

Use `initial_viewport` for the starting position and `camera` for the simulated camera profile. Supply the planner with `catalog.options(scene)` to let it choose a starting viewpoint and lighting condition before launch. The [scene manifest](scene-catalog.md) binds each semantic ID to a camera in the asset. Unlabeled scenes report an empty lighting list and keep the saved lighting. Unsupported choices fail before Blender starts. Use `env.validate(blender=True)` for optional host-side binding checks.

Twelve paired assets support `lighting_condition="day"` or `"night"` at session creation. American Classroom, Amusement Park, Bakery Cafe, Chinese Street, Kyoto Pagoda Street, Curved Staircase, Moroccan Riad and Vintage Natatorium default to day. Record Shop, Boutique Street, Hong Kong and Rainy Alley default to night. Use the [matching manifests and Blender assets](scene-catalog.md#paired-day-and-night-lighting). Omitting the option preserves the authored default.

### Local assets

For a matching 50-scene library, link individual files into `assets-local/`. The helper uses the library’s own manifests and collision rules when present and fills missing metadata from the SDK kit. Use only with matching scene revisions. The helper refuses to overwrite unrelated files. The SDK reads scene and G9 input files into private working copies before loading them. Keep the source library mounted for external textures. The package contains no third-party blends.

```sh
python tools/link_assets.py /path/to/library
export PHYSBOOTH_ASSETS="$PWD/assets-local"
python examples/afterhours.py
```

The [Afterhours Bar example](../examples/afterhours.py) uses a compatible GPU and the local Ariel character. It writes `initial.jpg`, `view.jpg` and `portrait.jpg` in the working directory. Custom scenes use `scenes/<id>.blend`, an unparented perspective camera called `MainCamera` by default and optional `scenes/collision/<id>.json`. Publish additional starting positions in the scene manifest and select one with `initial_viewport=`. The inventory records available assets. Compatibility varies by scene and rig.

- To place the initial subject behind foreground furniture or on a narrow walkway, set the camera object's `pb_default_support_xyz` custom property to three world coordinates in metres at foot level. The simulator traces down from 1.9 m above that mark and requires an upward surface within 5 cm of the marked height. A blocked or missing support fails initialization. Cameras without a mark retain the viewfinder search. Explicit `target_uv` actions remain independent.
- Choose `actor=None` for an empty scene or keep the default `"mannequin"` for dependency-free debugging. For local character assets use `"XBot"`, `"YBot"` (case-sensitive Mixamo file stems), a supported Genesis 9 file stem such as `"ariel_floral_pixie"`, or `"smplx"`.
- Run [local character setup](characters.md#install-xbot-and-ybot) to install both Mixamo rigs. Check [Mixamo's AI/ML restrictions](https://wwwimages2.adobe.com/content/dam/cc/en/legal/servicetou/Mixamo-Addl-Terms-en_US-20210623.pdf) before use.
- Place the licensed Bot files in `$PHYSBOOTH_ASSETS/human/`. Direct placement and rig-local joint control work without Rokoko. For example, call `env.actor.set_pose({"yaw_deg": 15, "joints": {"left_elbow": [0, 20, 0]}})` after resetting `PhysBooth(actor="XBot")`. Both Bots report `mixamo` and 52 joint names. Use `retargeter=Rokoko()` with the SMPL-X data for [canonical poses and language staging](staging.md).
- `env.actor.set_pose({"joints": {"right_elbow": [-40, 0, 0]}})` assigns rig-local XYZ Euler angles in degrees. A pose may also specify camera-relative `yaw_deg` or a `target_uv` for placement on a visible upward surface. The lowest evaluated mesh point sets ground height. This does not guarantee balance or seated support. G9 also supports `env.actor.look_at_camera()` on compatible eye rigs.
- For SMPL-X set `PHYSBOOTH_SMPLX_DATA` to a licensed add-on data directory containing `smplx_model_20230302.blend`. Supply `body_pose` as 21 axis-angle vectors in radians in SMPL-X body order. The optional `anatomical` and `collision` corrections are specific to this adapter.
- Use `env.actor.set_pose(SMPLXPose(...), support="auto")` for complete canonical poses. Both direct poses and language staging support [visual contact fitting](staging.md#visual-support-fitting) with `auto`, `standing`, `seated` or `none`. Configure `PoseCorrection` and optional `Rokoko()` on the host, independently of language staging.

### Optional natural language staging

For a paid end-to-end check, see the [0.2.2 validation example](staging.md#live-validation). It uses an external language planner, two generated proposals, calibrated lifting, optional Genesis 9 retargeting, a final photograph and offline replay.

Configure `PhysBooth(actor="smplx", staging=Staging(proposal=..., lifting=...))` on the host. The planner calls `env.actor.stage("Sit on the stool.", target_uv=(0.45, 0.35))` and then `env.observe()`. The [staging guide](staging.md) covers installation, provider interfaces, external requests, permissions, direct SMPL-X input and Genesis 9 transfer. Legacy host callbacks remain available separately.

The [optional lifting service](../services/lifting/README.md) supports SDK-managed native inference with `SMPLestX(device="cuda:0")` or a user-managed local, Docker or remote service with `SMPLestX(endpoint="http://127.0.0.1:6007")`. The SDK and Blender do not import PyTorch.
