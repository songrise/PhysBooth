Choose the decisions a planner can make. A field can be controllable by the planner, fixed at setup or managed automatically. The active camera, equipment and actor can further narrow the available actions.

@signature

## Parameters

@params
controllable | str or sequence | Domain names or dotted fields the planner may change. For example, `"camera"` includes focus as well as framing.
automatic | str or sequence | Use `camera.focus`, `exposure.shutter` or `exposure.aperture`. The group name `exposure` here selects automatic shutter only.
default | str | Permission for unassigned fields. Choose `"fixed"` or `"controllable"`.
name | str | Label for the task. To load a preset, use its name as `PhysBooth(task=...)` or `Task.parse(...)`. Setting this label alone does not load a preset.
ambient_only | bool | Reject activation if any portable device or camera flash is on. This task cannot grant lighting or flash controls.
groups | keyword arguments | Pass a domain with a mode or a mapping of field names to `"fixed"`, `"auto"` or `"controllable"`. Assign each field once.

## Presets

For a portrait, load a [shot preset](#ref-session-from-preset) before the task begins. You can also choose the starting placement directly. In `pose_only`, `composition_only` or `lighting_only`, set [initial_placement](#ref-session/initial_placement) to `"standing"` or place the subject in [initial_state](#ref-session/initial_state). These tasks keep placement fixed. With deferred placement and no setup pose, the first view has no subject.

Both [apply_pose_preset](#ref-actor-apply-pose-preset) and [set_props](#ref-actor-set-props) require `actor.placement`, `actor.pose` and `actor.hands` together. A `pose_only` planner can still edit individual joints with [set_pose](#ref-actor-set-pose).

These mode lists assume a body with A, S and M. Automatic exposure in the first four presets uses aperture priority. The `available_light` preset also enables the ambient-only check.

@tasks

## Permission fields

A domain grants its listed fields as a group. Fields marked `auto` also accept automatic control.

@fields
actor.placement | actor | Place the subject, turn the root or move the pelvis.
actor.pose | actor | Control body joints other than the pelvis and fingers.
actor.hands | actor | Rotate finger joints supported by the rig.
actor.gaze | actor | Permit gaze control. The [eye gaze action](#ref-actor-set-subject-gaze-to-camera) requires a Genesis 9 (G9) rig.
camera.position | camera | Translate the camera. Orbit also requires orientation.
camera.orientation | camera | Pan, tilt, roll and aim at a subject.
camera.focal_length | camera | Change focal length within the available lens range.
camera.focus | camera | Choose continuous subject autofocus, lock the current distance, set a manual distance or focus once at image UV. Automatic permission enables continuous tracking. Fixed permission holds the distance.
isp.white_balance | isp | Choose a manual temperature or automatic white balance when the ISP is enabled.
exposure.mode | exposure | Choose among the compatible exposure modes.
exposure.aperture | exposure | Adjust the f-number on a variable lens. Automatic aperture requires S.
exposure.shutter | exposure | Set the shutter interval. Automatic shutter requires A.
exposure.iso | exposure | Choose ISO from the kit.
exposure.nd | exposure | Fit or remove a neutral density filter from the kit.
exposure.diffusion | exposure | Fit, change or remove a diffusion filter from the kit.
exposure.metering | exposure | Adjust or lock the reference exposure. A photographic observation can still permit diagnostic readings when this field is fixed.
exposure.compensation | exposure | Bias automatic exposure. Unavailable in a manual-only mode set.
lighting.deployment | lighting | Enable and remove portable devices. Creating one also requires placement.
lighting.placement | lighting | Set distance, angle, position and orientation.
lighting.power | lighting | Adjust emitter energy and relative brightness.
lighting.temperature | lighting | Change emitter color temperature.
lighting.modifiers | lighting | Control sizes, reflectors and flags within the inventory.
flash.power | flash | Enable the camera flash and set output level.
flash.sync | flash | Select front or rear sync.
flash.ttl | flash | Toggle TTL when supported by the kit.
motion.zoom | motion | Change focal length during exposure on a zoom lens.
motion.pan | motion | Pan during exposure.
motion.tilt | motion | Tilt during exposure.
motion.roll | motion | Rotate around the optical axis during exposure.

## Observation policy

Set `observation` on [PhysBooth](#ref-session/observation) independently of the task. Both policies return RGB images and semantic scene options.

| Policy | Camera metadata | Action receipts | Explicit metering |
| --- | --- | --- | --- |
| `photographic` | Available | Available | Subject to kit and permissions |
| `rgb_only` | Empty dict | Empty list | Hidden |

## Example

Allow framing and pose edits. Let the camera set shutter time and keep focus on the subject.

```
from physbooth import PhysBooth, SceneCatalog, Task

task = Task(
    name="pose_and_frame",
    controllable=["actor.pose", "actor.hands", "camera.position",
                  "camera.orientation", "camera.focal_length"],
    automatic=["camera.focus", "exposure.shutter"],
)
shot = SceneCatalog().shot_presets("vintage_theatre")["on_stage"]
with PhysBooth.from_preset(shot, task=task) as env:
    env.reset()
    print(env.planner.available_actions())
    env.set_task("lighting_only")
    print(env.planner.available_actions())
```

## Activation rules

Automatic shutter and aperture are mutually exclusive. Without either automatic setting, fixing `exposure.mode` requires M. With controllable mode, M is eligible, A needs controllable shutter and S needs controllable aperture. The kit filters these choices. Automatic exposure releases AE lock on task activation.

`env.set_task(...)` preserves the live scene and cumulative usage. It starts a new task interval. `planner.usage` reports session counters and `planner.task_usage` reports the current interval. Both include the number of live checkpoints. The host alone receives the camera travel distance. A checkpoint taken before this boundary cannot be restored afterward. Refresh `env.planner.action_schemas()` after placing a subject, switching tasks, changing the deployed devices or restoring a checkpoint.

Duplicate assignments, unknown fields and unsupported automatic controls raise `ValueError` when constructing a task. Check [equipment](#ref-equipment) if activation fails because no mode is compatible.

## Configuration files

`task` and `equipment` accept a Python mapping, JSON file or YAML file. The file can contain the mapping directly or a single named section. For example, pass `task="framing.yaml"` with this file.

```yaml
task:
  name: framing
  camera:
    position: controllable
    orientation: controllable
    focus: auto
  exposure:
    shutter: auto
```
