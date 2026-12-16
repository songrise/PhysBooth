Create a host session, select a scene and define what the planner can control. The constructor prepares the configuration. `reset()` opens a fresh private scene and returns the first observation.

@signature

## Scene and subject

@params
scene | str | Scene ID from `SceneCatalog().list()`, or `"studio"` for the built-in set. See [scene selection](#sdk-scenes).
actor | str or None | Use `"XBot"` or `"YBot"` for a licensed Mixamo rig in `assets-local/human/`. Other choices are a supported Genesis 9 (G9) file stem without the `.blend` extension, `"smplx"`, the built-in debug figure or `None` for an empty scene. File stems are case-sensitive and accept ASCII letters, digits, hyphens and underscores.
initial_placement | str | `"deferred"` loads the rig and waits for a successful pose or staging action. Use `"standing"` to place the subject at the scene’s standing point before setup. This requires an actor. See [the first observation](#ref-session-reset).
initial_viewport | str or None | Starting camera position and orientation. Choose a semantic name such as `"piano_corner"` from the scene's `initial_viewports`. Omit to use the scene default.
lighting_condition | str or None | Authored illumination, e.g. `"day"` or `"night"` if listed in `lighting_conditions`. Omit to use the scene default. This choice is independent of portable lights.
camera_name | str or None | Host override using a Blender camera name. An indexed scene checks it against the camera list. Mutually exclusive with `initial_viewport`.

## Camera and task

@params
camera | str | Fallback body (`"full_frame"`, `"aps_c"` or `"smartphone"`), independent of the starting viewpoint. An equipment body can override it. See [body specifications](#ref-equipment/camera-profiles).
equipment | Equipment, str, dict or path | Select a named kit or supply [equipment limits](#ref-equipment). Omitting this option leaves the device inventory unrestricted. An explicit empty kit provides zero off-camera devices.
simulation | SimulationConfig or dict | Configure the [sensor, ISP and motion](#ref-simulation). The host chooses these settings once for the session.
task | Task, str, dict or path | Select a [preset or custom task](#ref-task). The default grants all task fields. Equipment, subject availability and observation policy still limit the actions.
observation | str or ObservationPolicy | `"photographic"` returns camera metadata and receipts. `"rgb_only"` withholds both and removes explicit metering actions. [Compare policies](#ref-task/observation-policy).
initial_state | list, dict or path | Up to 128 setup actions as a list of `{"action": ..., "params": {...}}` records or a mapping with an `actions` list. The host applies them after equipment defaults and before activating the task. The host uses the joint task and photographic feedback during setup. Equipment limits already apply.

## Rendering

@params
device | str | `"cpu"`, `"gpu"` or `"cuda"`. The last two select the same GPU path. Availability depends on the Blender installation.
width | int | Requested image width, 64–8192 px. Read the returned image size for the actual aspect ratio. The viewfinder can add a status strip.
preview_preset | str | Render preset used by `reset()`, `observe()` and `step()`. Choose `"draft"`, `"standard"` or `"high"`.
final_preset | str | Preset used by `shoot()`. Accepts the same three names.
samples | int or None | Preview sample ceiling, 1–4096 per pixel. Omit to inherit the preset. The render time limit still applies.
final_samples | int or None | Final sample ceiling, 1–4096 per pixel. Independent of the preview override.
seed | int | Session seed from 0 to 2147483647. Reuse it for comparisons. Render timing and hardware can still affect pixel values.
handheld_blur | bool or None | Top-level override for [camera shake](#ref-simulation/handheld_blur). Leave unset when passing a simulation object.
motion_blur | bool or None | Top-level override for [scene motion](#ref-simulation/motion_blur). Conflicting top-level and simulation values raise `ValueError`.

@renders

The time limit covers rendering. Scene loading and image processing take additional time. See the [capture guide](#sdk-capture) for example images.

## Runtime and paths

@params
assets | str or Path | Library root. Resolution order is explicit path, `PHYSBOOTH_ASSETS`, then `assets-local` under the current working directory.
blender | str or Path | Blender executable. Falls back to `PHYSBOOTH_BLENDER`, then `blender` on the system path.
work_root | str or Path | Parent directory for private session files. Falls back to `PHYSBOOTH_WORK_ROOT`, then the system temporary directory.
timeout | number or None | Worker communication timeout in seconds. Use a positive finite value up to `threading.TIMEOUT_MAX`, or `None` to disable it.
threads | int | Blender thread count, 1–256.

## Optional staging

Direct local joint edits on XBot and YBot work without a staging provider. See [subject staging](#sdk-staging) for the two pose formats.

@params
staging | Staging or None | Optional language pipeline from `physbooth.staging`. Requires `actor="smplx"` or a configured retargeter. Cannot be combined with either provider callback.
correction | PoseCorrection or dict | Controls canonical pose fitting. `anatomical`, `collision` and `contact` are independent booleans, all enabled by default. Contact fitting addresses visible gaps and intersections.
retargeter | Rokoko or None | Pass `Rokoko()` to transfer canonical poses to a supported Mixamo or Genesis 9 character. Requires the installed Blender add-on.
stage_provider | callable or None | Callback used by `actor.stage()` without the canonical pipeline. Receives `instruction`, `observation` and `target_uv` as keywords and returns a pose mapping.
pose_provider | callable or None | Callback used by `actor.from_proposal()`. Receives `image` and `target_uv` as keywords and returns a pose mapping.

## Example

This example uses the local XBot file from the [quick start](#docs). The host sets up the portrait and hands the planner a framing task.

```
from physbooth import PhysBooth

with PhysBooth(
    actor="XBot", initial_placement="standing", equipment="portrait",
    task="composition_only", preview_preset="draft",
    initial_state=[{"action": "zoom", "params": {"focal_length": 50}}],
) as env:
    env.validate()
    view = env.reset()
    print(view.scene_options)
    print(env.planner.available_actions())
    view.viewfinder.save("first.jpg")
```

## Returns and errors

`PhysBooth(...)` returns the session. `reset()` closes any previous worker, initializes the selected scene and returns an `Observation` with `image`, `camera`, `results` and `scene_options`. Access planner controls through `env.planner`.

Use `env.validate()` before reset to resolve local assets. `env.validate(blender=True)` also binds a private scene for inspection. Missing character files raise `FileNotFoundError`. Invalid configuration can raise `ValueError` or `TypeError`. A missing viewport or unsupported lighting condition raises `SceneError`. For action and checkpoint failures, inspect [RequestError](#ref-errors-request-error) or [SimulationError](#ref-errors-simulation-error). Both expose structured feedback through `to_dict()`.
