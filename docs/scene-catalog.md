# Scene selection and asset versions

The host chooses the environment when it creates a session. A task can still control portable lights and flash through its equipment policy. Changing tasks or restoring a checkpoint preserves the environment. The planner can read the semantic starting options. The host keeps Blender object names, support coordinates and inspection results private.

## Asset layout

```text
$PHYSBOOTH_ASSETS/
  scenes/
    <id>.blend
    collision/<id>.json      optional collision rules
    manifests/<id>.json      optional v1 scene metadata
  internal/scenes/           Imaging Lab and its sidecars
  poses/<id>.json            scene poses and shot presets
  props/<prop>.json          prop binding
  props/<prop>.json.gz       compressed mesh for the binding
  anchors/<id>.json          scene attachment points for anchored props
  human/XBot.blend           local character imported from Mixamo
```

The Hugging Face release also includes a top-level `catalog.json` with scene IDs, sizes and file lists. The SDK installs each selected scene with its sidecars and any required poses, anchors and props. Characters are installed separately.

Use the [example manifest](../assets/scenes/manifests/example.json) as a template. Its names are illustrative. A library remains usable without these files. The SDK reads manifests only from the selected asset root. It never creates or updates them.

- The ID must match the filename stem. Bundled scene names use two or three words, with lowercase IDs such as `kyoto_pagoda_street`. When upgrading, install the blend, manifest and collision rules together and update scene IDs in your scripts. For earlier recordings, keep the original SDK and asset library. The built-in `studio` is reserved. Use `catalog.list(include_studio=True)` to include it alongside installed scenes.
- Use `initial_viewports` to bind each lowercase semantic ID to one distinct Blender camera object. Include `default` and omit modeling and inspection cameras. The selected object supplies the initial transform and lens subject to equipment limits. The `camera` argument selects the simulation profile independently.
- Legacy manifests without `initial_viewports` publish only `default`. It maps to `default_camera` or `MainCamera`. Legacy `cameras` arrays are host-only allowlists. Never combine these legacy fields with `initial_viewports`. The host can still pass `camera_name` for legacy tools, subject to the allowlist. An unmapped legacy selection reports `initial_viewport=None`.
- Omit `lighting` for an unclassified scene. Its `default_lighting` is `None` and `lighting_conditions` is empty. No name, brightness or clock heuristics are used.
- For one authored condition, declare one entry in `conditions` and the same value in `default`. A pair requires [a Blender binding](#paired-day-and-night-lighting). Without that binding the catalog raises `LIGHTING_SWITCH_UNAVAILABLE`.
- Omit `lighting_condition` or pass `None` to keep the saved lighting. The explicit strings `day` and `night` require a corresponding declaration. YAML and JSON use the same top-level field.

## Scene versions

Each official scene starts at `1.0.0` and evolves independently of the SDK. Use a patch increment for fixes, a minor increment for compatible additions such as extra views, and a major increment for incompatible layout or coordinate changes. Publish matching scene files, sidecars and dependencies together.

The manifest's integer `version` specifies its JSON format. Its `scene_version` string is the content revision in `MAJOR.MINOR.PATCH` form. For example, set these custom properties on the active Blender Scene when authoring Moroccan Riad.

```python
scene["pb_scene_id"] = "moroccan_riad"
scene["pb_scene_version"] = "1.0.0"
scene["pb_schema_version"] = 1  # Blender scene layout
```

The host reads `SceneCatalog().get("moroccan_riad").version` from the manifest without launching Blender. Opening the file during reset or `validate(blender=True)` checks all three properties. An incomplete or mismatched pair fails with `SCENE_VERSION_MISMATCH`. Custom assets may omit both the manifest revision and all three properties. Such scenes and the built-in studio report `None`. Version details stay out of planner options.

Recordings store `scene_version` in their manifest. Replay checks this revision and the original file and selection hashes. Keep the exact original asset files with older recordings, including those made before the first stamp.

## Choosing an initial viewport

Call `SceneCatalog.options(scene)` before starting Blender. Pass only the returned `SceneOptions` to a planner, or use `dataclasses.asdict` for a JSON payload. Both lists describe the scene. The singular fields contain defaults before selection and resolved choices on a session.

```python
from physbooth import PhysBooth, SceneCatalog

choices = SceneCatalog().options("american_classroom")
print(choices.initial_viewports, choices.lighting_conditions)
start = "near_windows" if "near_windows" in choices.initial_viewports else "default"
with PhysBooth("american_classroom", initial_viewport=start,
               lighting_condition=choices.lighting_condition,
               camera="sony_a7") as env:
    frame = env.reset()
    assert frame.scene_options == env.planner.scene_options
    print(frame.scene_options.initial_viewport, frame.scene_options.lighting_condition)
```

YAML and JSON accept the same `initial_viewport` and `lighting_condition` fields. The initial viewpoint stays recorded as the starting choice even after the photographer moves. Selecting another one requires a new session. No camera-switching action is added. An unknown name raises `UNSUPPORTED_INITIAL_VIEWPORT` before Blender starts. Specifying both `initial_viewport` and `camera_name` raises `INVALID_INITIAL_VIEWPORT`.

## Default actor placement and collision

Install the matching [manifests](../assets/scenes/manifests/) and [collision rules](../assets/scenes/collision/) alongside the corresponding revision of each scene in the selected asset root. Recheck placement after moving a camera or rebuilding a floor.

[Yearbook Studio](../assets/scenes/manifests/yearbook_studio.json) keeps the blue muslin and posing platform as `default`. Select `library`, `alpine_lake`, `conservatory` or `terracotta` with `initial_viewport` to start facing a different physical backdrop. Each auxiliary view has its own standing mark. All five share the same studio lighting.

A v1 manifest may provide a `default_support_xyz` map from exact camera names to world-space floor coordinates in metres. For example, [Lakeside Cabin](../assets/scenes/manifests/lakeside_cabin.json) marks a pier for `Camera.001` and leaves the main camera unchanged. The selected mark takes precedence over the camera's `pb_default_support_xyz` property in the private session. With neither mark the SDK uses its usual screen rays. The backend casts down from 1.9 m above the mark and rejects a missing support or height error over 5 cm with `DEFAULT_SUPPORT_FAILED`. Marks select a starting position independently of focal length. They do not reframe the shot or override later explicit subject placement. The selected coordinates contribute to the replay digest and stay out of planner observations.

An enabled `exclude_pattern` rule can set `blocks_support` to true for water. Support rays stop there so the submerged floor cannot be selected through the surface. Ordinary exclusions remain transparent to these rays. Restrict patterns to the intended objects since the matcher checks the entire case-sensitive name.

### Physical roles and instances

The backend uses `SceneGeometry` for body collisions, camera movement, default placement, foot contact and seat search. Set the Blender mesh object's custom property `pb_physical_role` when a mesh needs special treatment.

| Source role | Body and camera obstacle | Eligible for support |
| --- | --- | --- |
| `solid` (default) | Yes, on a visible collection path | Yes, subject to contact checks |
| `nonphysical` | No | No |
| `collision_only` | Yes, even when hidden from renders | No |

For ordinary meshes the backend checks object render visibility, the surface material and collection ancestors. A mesh linked along several paths remains eligible when at least one path is visible. Leave proxies available to the viewport dependency graph. Hide them from renders with `hide_render`. Only the dedicated room envelope has a separate analytic test when hidden from viewport rays.

The backend reads existing `a3pose_physical_role` tags when the new property is absent and treats `a3pose_collision_only` as a proxy flag. An enabled rule such as `{"pattern": "*weatherboard*", "role": "solid"}` overrides a stale source tag. The last matching role rule wins. Role rules do not expand the allowlist. Explicit exclusions still take priority, including an exclusion on the instancer that generates a group of copies.

Instances inherit their source role and carry individual world transforms. Within a single body solve, copies of the same evaluated mesh share a local BVH. Each copy keeps its own inverse transform, surface normals and containment test. The solver considers objects whose world bounds overlap the posed skeleton bounds extended by 1.25 m on each side. A fresh solve reads the evaluated scene again. The camera and support rays also use the current scene. The camera can collide with the session's visible actor, while the actor's own meshes are excluded from body and support queries.

For Rainy Bedroom's six overlapping exterior slabs, `a3pose_room_boundary_v1` stores nested world-space boxes (`outer_lower`, `room_lower`, `room_upper`, `outer_upper`). The solver considers points outside the room and inside the outer box to be in collision. Update those bounds if the room moves.

### Naming new collision objects

Use these names when authoring new assets. Existing scenes can keep their names. The SDK reads the collision rules and object properties. A prefix alone has no effect.

| Role | Blender object name | Authoring rule |
| --- | --- | --- |
| Ordinary solid | `Bench_Seat` | Keep the descriptive name. Include it in the scene's collision rules. |
| Collision-only proxy | `PB_Collider_Bench_Frame` | Set `pb_physical_role="collision_only"`, hide from renders and include in collision rules. Keep a separate visible support surface for feet or seated poses. |
| Visual detail | `PB_NoCollide_Bench_Trim` | Set `pb_physical_role="nonphysical"` or exclude with `PB_NoCollide_*`. Support rays may pass through. |
| Surface that stops support rays | `PB_BlockSupport_Lake` | Exclude with `PB_BlockSupport_*` and set `blocks_support` to true. |

Use the exact case and trailing underscore on **object** names. A prefix pattern covers Blender duplicates such as `PB_NoCollide_Bench_Trim.001`. Avoid substring rules such as `*herb*`, which also match `weatherboard`. When using an allowlist, explicitly include the ordinary solids and `PB_Collider_*`. Before publishing, inspect which objects match each rule and verify support at the intended staging locations.

## Validation and diagnostics

| Call | Checked |
| --- | --- |
| `catalog.get(id)` | Installed scene and optional manifest |
| `catalog.validate(id, initial_viewport=..., lighting_condition=...)` | Readable nonempty file, declared choices and collision rules |
| `env.validate()` | Same static checks and presence of a named custom character file |
| `env.validate(blender=True)` | Also opens a private copy, checks selected camera and device, binds the chosen actor and checks default placement. Returns declared cameras after checking them, or discovers usable perspective cameras when unindexed. |
| `env.reset()` | Repeats static resolution, starts the normal worker, applies the initial actions and task, and returns a metered preview |

Run optional binding checks before reset or after close. They skip initial actions, task activation, rendering and recording. They check placement for the selected camera only. Pass `actor=None` to inspect cameras without placing a subject. Binding cannot establish visual quality, check all external textures or certify support for every pose.

`SceneError.code` identifies host errors such as `SCENE_NOT_FOUND`, `SCENE_UNREADABLE`, `INVALID_SCENE_MANIFEST`, `INVALID_COLLISION_RULES` and `UNSUPPORTED_LIGHTING`. An undeclared camera in an indexed scene fails with `CAMERA_NOT_FOUND`. Blender startup errors use `SimulationError.code`, including `SCENE_LOAD_FAILED`, `CAMERA_NOT_FOUND`, `INVALID_CAMERA`, `DEVICE_UNAVAILABLE`, `ACTOR_BIND_FAILED`, `DEFAULT_SUPPORT_FAILED` and `INVALID_INITIAL_STATE`. A missing local executable or custom character file can raise `FileNotFoundError`. For detailed Blender traces attach a Recorder before reset.

The recorder stores the starting choice, lighting condition and a digest covering the resolved camera and scene metadata. Changes to the published bindings can invalidate older recordings. Keep the original manifests with the corresponding assets for replay. Replay verifies the digest alongside the blend and rule hashes. Replay rejects incompatible recording formats and missing scene selection hashes before starting Blender. A manifest is an asset author's declaration. The SDK cannot verify that a label describes the light visually.

## Paired day and night lighting

Select a condition once per session. For example, `PhysBooth("record_shop", lighting_condition="day", initial_viewport="piano_corner")` opens the piano view by daylight. Omit the condition to retain the saved variant. The host can query `SceneCatalog().options(scene)` before allocating a worker. There is no planner action for changing the time of day.

| Default | Paired scene IDs |
| --- | --- |
| Day | `american_classroom`, `amusement_park`, `bakery_cafe`, `chinese_street`, `kyoto_pagoda_street`, `curved_staircase`, `moroccan_riad`, `vintage_natatorium` |
| Night | `record_shop`, `boutique_street`, `hong_kong`, `rainy_alley` |

Amusement Park keeps its late-afternoon sky by default. The night preset switches off the sun and sky fill and adjusts the wheel, carousel, plaza and concession lights. In Curved Staircase, the night preset lights the handrails and changes the existing pendant, shelf and architectural lights. Both presets leave camera exposure settings unchanged.

Chinese Street retains only the original 30 mm gate view (`default`). At night, two pole-mounted sodium lamps illuminate the entrance. Three more alternate along the street behind the camera, and selected apartment windows light up.

Rainy Alley uses the 50 mm `default` view in both conditions. The default `night` retains the rainy twilight and the existing lantern and sign intensities. The `day` preset uses the overcast sky with the lamps and illuminated signs off. Both start at frame 856 with the same wet paving and rain.

Six optional night presets use packed 2K EXR skies by Greg Zaal and Jarod Guest from Poly Haven (CC0). American Classroom, Chinese Street, Kyoto Pagoda Street and Curved Staircase use [Kloppenheim 02](https://polyhaven.com/a/kloppenheim_02_puresky). Amusement Park and Bakery Cafe use [Qwantani Moonrise](https://polyhaven.com/a/qwantani_moonrise_puresky). Each scene sets its own rotation, tint and intensity. The same environment drives reflections, illumination and background rays. The American Classroom and Kyoto Pagoda Street daytime sky domes pass rays through at night.

Install each updated blend together with its matching manifest. Older files without the binding can still use their original manifests. For example, the Record Shop manifest includes this field.

```json
"lighting": {"default": "night", "conditions": ["day", "night"], "binding": "pb_collections_v1"}
```

### Blender authoring contract

```text
Scene Collection
  Architecture
  Furniture
  Props
  Cameras
  Collision
  PB_Lighting
    PB_Common
    PB_Day
    PB_Night
```

Keep shared geometry, fixtures, collision proxies and cameras outside the variant collections. Put shared light sources in `PB_Common` and condition-specific emitters in the respective branch. Keep all three branches included in the view layer. Disable both viewport and render visibility on the inactive branch. Use Blender ID references so World and shader names can change without breaking the binding.

- Set `PB_Lighting["pb_binding"]` to `pb_collections_v1` and `["pb_default"]` to the saved condition.
- Set `PB_Day["pb_world"]` and `PB_Night["pb_world"]` to their World datablocks. Save with the default World active.
- Set `PB_Lighting["pb_shader"]` to a shared shader node group containing a Value node named `PB_DayFactor`. Use its output to drive condition-specific emission or color on shared surfaces. Save 1 for day or 0 for night.

The worker binds collection visibility, World and the day factor on the fresh private copy before metering. Session lights, flash and camera exposure stay independent. Checkpoint restore loads the saved environment directly. Replay verifies the scene and selection hashes. A malformed binding raises `INVALID_LIGHTING_BINDING` during Blender initialization. Use `env.validate(blender=True)` to check a new pairing and inspect both renders for unintended light leaks.
