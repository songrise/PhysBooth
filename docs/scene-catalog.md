# Scene selection in PhysBooth 0.2.5

The host chooses the environment when it creates a session. A task can still control portable lights and flash through its equipment policy. Changing tasks or restoring a checkpoint preserves the environment. The catalog, lighting selection and inspection results stay outside the planner's capabilities and observations.

## Asset layout

```text
$PHYSBOOTH_ASSETS/
  scenes/
    <id>.blend
    collision/<id>.json      optional collision rules
    manifests/<id>.json      optional v1 scene metadata
```

Use the [example manifest](../assets/scenes/manifests/example.json) as a template. Its names are illustrative. A library remains usable without these files. The SDK reads manifests only from the selected asset root. It never creates or updates them.

- The ID must match the filename stem. The built-in `studio` is reserved. Use `catalog.list(include_studio=True)` to include it alongside installed scenes.
- Omit `default_camera` to use `MainCamera`. An explicit `cameras` array lists the allowed cameras and must include the default. Without this array, `info.cameras` gives the conventional starting name and `info.cameras_indexed` is false. Other names can still be tried in Blender.
- Omit `lighting` for an unclassified scene. Its `default_lighting` is `None` and `lighting_conditions` is empty. No name, brightness or clock heuristics are used.
- Only label a condition when the saved file already realizes it. Declare one entry in `conditions` and the same value in `default`. A dual declaration is rejected with `LIGHTING_SWITCH_UNAVAILABLE` until a backend can apply both variants.
- Omit `lighting_condition` or pass `None` to keep the saved lighting. The explicit strings `day` and `night` require a corresponding declaration. YAML and JSON use the same top-level field.

```python
from physbooth import PhysBooth, SceneCatalog, SceneError, SimulationError

catalog = SceneCatalog()
for scene in catalog.list():
    if "day" in scene.lighting_conditions:
        with PhysBooth(scene.id, lighting_condition="day") as env:
            try:
                frame = env.reset()
            except (SceneError, SimulationError) as exc:
                print(scene.id, exc.code, str(exc))
```

## Validation and diagnostics

| Call | Checked |
| --- | --- |
| `catalog.get(id)` | Installed scene and optional manifest |
| `catalog.validate(id, camera_name=..., lighting_condition=...)` | Readable nonempty file, declared choices and collision rules |
| `env.validate()` | Same static checks and presence of a named custom character file |
| `env.validate(blender=True)` | Also opens a private copy, checks selected camera and device, binds the chosen actor and checks default placement. Returns declared cameras after checking them, or discovers usable perspective cameras when unindexed. |
| `env.reset()` | Repeats static resolution, starts the normal worker, applies the initial actions and task, and returns a metered preview |

Run optional binding checks before reset or after close. They skip initial actions, task activation, rendering and recording. They check placement for the selected camera only. Pass `actor=None` to inspect cameras without placing a subject. Binding cannot establish visual quality, check all external textures or certify support for every pose.

`SceneError.code` identifies host errors such as `SCENE_NOT_FOUND`, `SCENE_UNREADABLE`, `INVALID_SCENE_MANIFEST`, `INVALID_COLLISION_RULES` and `UNSUPPORTED_LIGHTING`. An undeclared camera in an indexed scene fails with `CAMERA_NOT_FOUND`. Blender startup errors use `SimulationError.code`, including `SCENE_LOAD_FAILED`, `CAMERA_NOT_FOUND`, `INVALID_CAMERA`, `DEVICE_UNAVAILABLE`, `ACTOR_BIND_FAILED`, `DEFAULT_SUPPORT_FAILED` and `INVALID_INITIAL_STATE`. A missing local executable or custom character file can raise `FileNotFoundError`. For detailed Blender traces attach a Recorder before reset.

The recorder stores the resolved camera name, condition and a digest of the parsed scene metadata and selection. Replay verifies the digest alongside the blend and rule hashes. Legacy recordings retain their original input checks. A manifest is an asset author's declaration. The SDK cannot verify that a label describes the light visually.

## Reserved Blender layout for future dual lighting

Keep shared geometry, support surfaces, collision proxies and cameras outside variant collections. Organize shared fixtures separately from condition-specific emitters. The proposed Blender collection layout is:

```text
PB_Lighting
  PB_Common
  PB_Day
  PB_Night
```

A future binding will also need to select the matching World and any condition-specific emissive material settings on shared objects. It should apply that selection once on a fresh private copy before metering, preserve it in checkpoints, and keep session-owned equipment separate. These names are reserved for authoring guidance only. Version 0.2.5 neither requires nor looks up these collections, swaps Worlds, changes emission, or adjusts exposure to mimic time of day.
