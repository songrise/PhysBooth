# PhysBooth 0.3.0

A local photography simulator for planners, search algorithms and interactive scripts. The host imports a Python SDK. Each session owns a headless Blender process, communicates over a private socket pair and returns RGB photographs, camera readings and action receipts. You supply the policy. The built-in studio and articulated mannequin run offline without A3Pose, character downloads, model weights or API keys.

The host SDK and shared settings use **Apache-2.0**. The Blender worker and backend use **GPL-3.0-or-later**. The wheel contains both components. See [LICENSE](LICENSE) for the file boundaries and [NOTICE](NOTICE) for provenance. Scene and character assets have separate terms. See the [50-scene inventory](docs/scene-inventory.csv).

The wheel contains the SDK, Blender worker, device profiles and viewer. Use the matching SDK kit for examples, documentation and scene metadata. The optional lifting extension installs separately. Blender, scene models, character assets and model weights are supplied separately.

## Quick start

Use Linux, Python 3.10 or later, Pillow, PyYAML and a separate Blender 4.5.8 LTS installation with Cycles. The default device is CPU. Run these commands from the checkout.

```sh
export PHYSBOOTH_BLENDER=/path/to/blender
# Optionally choose a large writable scratch volume for private working copies.
export PHYSBOOTH_WORK_ROOT=/path/to/scratch
python -m pip install .
```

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

### Initial actor placement

By default, `initial_placement="deferred"` loads the selected rig and starts with an empty view. An initial pose or the first successful `set_pose`, `actor.preset` or `stage` places the actor. Until then AF-C has no subject to track. Query `planner.action_schemas()` again after placement or restore to discover subject-dependent tools such as orbit, subject metering and portrait lighting.

- Supply `target_uv` for a visible support or send a complete SMPL-X pose with translation. Neither needs a default standing point. A first pose with only local joint edits or yaw requests the scene's standing point at that time.
- For a portrait with fixed placement, use `PhysBooth(initial_placement="standing", task="composition_only")` or provide a `set_pose` action in `initial_state` before the task starts. The same choice applies to pose-only and lighting tasks.
- With `actor=None` the session has no rig and cannot stage a subject.

### Shot presets

The optional preset overlay is distributed separately from the SDK through [PhysBooth on Hugging Face](https://huggingface.co/datasets/Ruixiang/PhysBooth) when available. Place `poses/`, `props/` and `anchors/` next to `scenes/` in `$PHYSBOOTH_ASSETS`. The gallery recipes require a local XBot installation.

A `ShotPreset` groups a scene, actor, existing starting viewport, pose and optional props.
The host resolves these choices before the task starts. A pose contains only placement and
joint rotations. It cannot select a camera, lens, exposure or lighting condition.

```python
from physbooth import PhysBooth, SceneCatalog, ShotPreset

catalog = SceneCatalog()
shot = catalog.shot_presets("neon_convenience_store")["rain_portrait"]
# Also construct your own immutable combination from installed identifiers.
assert shot == ShotPreset(
    scene="neon_convenience_store", actor="XBot", initial_viewport="default",
    initial_pose="catching_rain", props=("red_umbrella",),
)

with PhysBooth.from_preset(shot, task="composition_only") as env:
    view = env.reset()

# Explicit overrides leave the original shot unchanged.
with PhysBooth.from_preset(shot, props=[], task="joint") as env:
    env.reset()
    env.actor.set_props(["red_umbrella"])
    env.actor.preset("catching_rain")  # Keep selected props and current camera.
    env.actor.set_props([])            # Release the grip and remove the umbrella.
```

The three initialization arguments also work directly on `PhysBooth`. Pass
`initial_viewport="default"` to override a shot's starting view, `initial_pose=None`
to skip its pose, or `props=[]` to omit its props.

### Portable props

Handheld and wearable props follow the selected character's bones in any scene,
including the built-in studio. XBot can wear a scarf, graduation cap or backpack. Handheld props include
an umbrella, book, dumbbell, pinwheel, beach ball, binoculars, fan, paper airplane and copper mug.
They stay hidden until placement. Equipping the umbrella also sets the right arm
and finger grip. Removing it restores joints that still match that grip.

```python
catalog = SceneCatalog()
choices = catalog.options("rainy_alley", actor="XBot").props
with PhysBooth("rainy_alley", actor="XBot", initial_pose="catching_light",
               props=["red_umbrella", "red_scarf"]) as env:
    view = env.reset()
    env.actor.set_props(["red_scarf"])  # Remove only the umbrella.
    env.actor.set_props([])             # Remove all props.
```

An environmental prop requires a matching scene anchor. For example,
`PhysBooth("moroccan_riad", actor=None, props=["paper_boat"])` uses the
`pool_surface` anchor. The boat remains there when the actor moves. The swim ring, soccer ball and rolling suitcase also stay at their scene anchors.
The SDK rejects unavailable props and conflicting grips or anchors before applying a change.
Bindings do not check clearance against nearby walls or other props.

Install the optional directories alongside `scenes/` and `human/` under the asset root.
The checkout's `tools/link_assets.py` links individual files. The wheel excludes the assets.

- `props/<id>.json` declares character bindings or an anchor name. Each character
  binding specifies a bone, a bone-local offset in metres, XYZ Euler angles in degrees
  and optional grip joints. The corresponding `props/<id>.json.gz` stores the mesh once.
- `anchors/<scene>.json` maps semantic names to world positions for a specific scene version.
- `poses/<scene>.json` stores poses and shot recipes. Recipes refer to props by ID.
  A scene needs no pose file to use portable props.

Only the host can query shot combinations through `shot_presets`. Planner tools
`apply_pose_preset` and `set_props` require placement, pose and hand permissions.
Recordings store resolved actions, viewport and asset hashes. The gallery provides
starting states, so reproducing a website photograph also requires its subsequent
framing, lights, motion and exposure settings.

| Scene | Shot | Initial viewport | Initial pose | Optional prop |
| --- | --- | --- | --- | --- |
| `neon_convenience_store` | `rain_portrait` | default | `catching_rain` | `red_umbrella` |
| `dover_white_cliffs` | `sea_breeze` | default | `looking_out` | `red_scarf` |
| `moroccan_riad` | `poolside` | default | `leaning_by_pool` | `paper_boat` |
| `record_shop` | `piano_recital` | piano_corner | `playing_piano` | — |
| `subway_platform` | `farewell` | default | `waving_goodbye` | — |
| `rainy_alley` | `streetlight` | default | `catching_light` | — |
| `boutique_street` | `night_portrait` | default | `finger_frame` | — |
| `vintage_theatre` | `on_stage` | default | `singing` | — |
| `amusement_park` | `fairground_breeze` | default | `raising_pinwheel` | `pinwheel` |
| `corner_bookstore` | `window_reading` | default | `reading_by_window` | `open_book` |
| `modern_gym` | `strength_training` | default | `single_arm_curl` | `dumbbell` |
| `afterhours_bar` | `copper_toast` | default | `raising_mug` | `copper_mug` |
| `alpine_village` | `mountain_watch` | default | `scanning_peaks` | `binoculars` |
| `american_classroom` | `first_flight` | default | `launching_plane` | `paper_airplane` |
| `chinese_street` | `summer_stroll` | default | `showing_fan` | `folding_fan` |
| `mediterranean_beach` | `beach_day` | default | `cradling_ball` | `beach_ball` |
| `yearbook_studio` | `graduation_day` | default | `graduation_v_sign` | `graduation_cap` |
| `chinese_street` | `after_school` | default | `slung_over_shoulder` | `school_backpack` |
| `school_corridor` | `hallway_dribble` | default | `stopping_ball` | `soccer_ball` |
| `subway_platform` | `last_train` | default | `waiting_by_suitcase` | `rolling_suitcase` |
| `vintage_natatorium` | `pool_break` | default | `resting_on_pool_edge` | `swim_ring` |
| `attic_art_studio` | `color_study` | default | `choosing_brush` | `paint_box` |
| `lakeside_cabin` | `quiet_cast` | pier_side | `watching_float` | `fishing_kit` |
| `victorian_parlor` | `next_move` | by_coffee_table | `studying_board` | `chess_table` |
| `violet_car` | `road_trip` | default | `leaning_on_car` | `leather_suitcase` |

### Render quality

The host selects two independent Cycles presets. `reset()`, `observe()` and `step()` use `preview_preset="standard"`. Only `shoot()` uses `final_preset="high"`. Both accept all three choices.

| Preset | Default SPP limit | Internal width and height | Max bounces | Cycles time limit |
| --- | ---: | --- | ---: | --- |
| `draft` | 8 preview, 32 final | 100% | Scene settings | 10 s |
| `standard` | 64 | 80%, then bilinear upscale | 12 | 20 s |
| `high` | 256 | 100% | 18 | 60 s |

All presets return the requested output dimensions and honor the host device. The Cycles limits apply to rendering, so early termination can reduce actual samples and a full capture can take longer. The `draft` preset changes only the sample budget and the Cycles time limit.

```python
# Keep the default standard and high settings, lowering only the preview SPP limit.
with PhysBooth(device="gpu", width=1152, samples=48) as env:
    preview = env.reset()
    photo = env.shoot()
```

Set `samples` and `final_samples` independently (1–4096). Omitting either uses its preset limit. These four options also work in experiment JSON or YAML. Recordings store both preset names and resolved sample limits. Replay requires both preset names and rejects unknown presets.

### Viewing camera status

`obs.image` is the clean RGB photograph. `obs.viewfinder` produces a separate Pillow image with a supersampled camera strip. The readout follows the achieved exposure, focal sweep, focus, AE lock, active meter and flash sync. A visible spot target is drawn in white, or amber with a lock when AE lock is active. Hidden targets stay hidden. The display uses the recorded screen position with no new ray cast or metering pass. RGB-only observations keep the image unmarked. Install DejaVu Sans for the original typeface.

When AF-C acquires a subject in front of the camera, it takes over from any authored Blender Focus Object in the private session. Disabling AF-C then locks the last focus distance. Without a subject, the authored focus target stays in place.

## Camera simulation

The host sets one immutable capture configuration per session. It applies to both previews and final photographs and survives checkpoints and task changes. Read the resolved switches from `host.simulation`. They are absent from the planner action schema.

```python
from physbooth import PhysBooth, SimulationConfig

with PhysBooth(simulation=SimulationConfig(isp=False)) as host:
    preview = host.reset()
    print(host.simulation)
```

A dictionary, YAML or JSON file also works. Try `PhysBooth.from_config("examples/simulation.yaml")` to disable both the ISP and handheld shake.

| Switch | Default | Effect when disabled |
|---|---|---|
| `isp` | true | Sample RGB independently per pixel. Skip Bayer sampling, lens shading correction, demosaicing, white balance, color correction, spatial denoising and sharpening. Keep electronic readout and the common display curve when the sensor is enabled. |
| `noise` | true | Omit shot and read noise. Keep full-well saturation and ADC quantization. Cycles sampling noise is independent. |
| `sensor` | true | Bypass charge, full-well saturation, ADC and the sensor tone curve. Apply the exposure and ISO gain to integrated linear RGB for standard sRGB output. Display clipping still applies. |
| `handheld_blur` | true | Remove simulated handheld shake. |
| `motion_blur` | false | Hold authored scene motion at the nominal time. Deliberate exposure-time camera movement is controlled separately. |

Setting `sensor=False` disables noise and ISP automatically. Explicitly enabling either in this mode raises an error. Metering, optical effects, flash and intentional camera motion stay available. The previous top-level `handheld_blur` and `motion_blur` keywords still work. Conflicting values in the two forms raise an error.

### Focus

When the task grants `camera.focus`, the planner can set a distance or focus
once at an image point. Each successful adjustment selects MF. Moving the
camera or zooming holds the distance relative to the camera. Use the
photographic observation's `focus_mode` and `focus_distance` to inspect it.

```python
p = env.planner
if "focus_uv" in p.action_schemas():
    p.camera.set_focus_distance(2.5)       # metres along the optical axis
    result = p.camera.focus_uv((.35, .42))  # normalized, bottom-left origin
    frame = p.observe()
    p.camera.set_auto_focus(True)          # resume continuous subject focus
```

Every lens has a fixed near focus limit. AF-C keeps tracking when a subject
is too close. Explicit distance and point focus select MF at the nearest
achievable plane. A limited photographic observation reports
`focus_limited=True` and `focus_distance=None`. The planner receives no
numeric lens limit or adjustment control.

A miss leaves the previous focus intact. The photographic receipt reports
`applied=False` and `reason="target_unavailable"`. Focusing never requests
exposure metering. Under the RGB-only policy the calls return no receipts.

### White balance

With the ISP enabled, manual 6500 K preserves the default color response. For a
different starting point, set `Equipment(camera={"initial": {"white_balance": {"kelvin": 4500}}})`.
After reset, use the planner's live schemas to check permission.

```python
p = env.planner
if "set_white_balance" in p.action_schemas():
    print(p.capabilities["camera"]["white_balance"])
    p.camera.set_white_balance(kelvin=4200)
    fixed = p.observe()
    p.camera.set_white_balance(mode="auto")
    print(p.observe().camera.get("white_balance"))
```

The independent permission `isp.white_balance` is included in `joint`, `camera_only`,
`lighting_exposure` and `available_light`. A higher manual setting (2500–10000 K)
warms the picture. Automatic WB estimates a global temperature from the current
Bayer readout, falling back to 6500 K when too few valid samples remain.
A dominant color can bias the estimate. Only the ISP gains change. Metering,
scene lights and collected charge stay unchanged. Photographic observations
report the applied value. The viewfinder shows AWB or a non-default manual value
when space permits.

### Camera bodies, lenses and filters

Choose `full_frame` (default), `aps_c` or `smartphone`. Each body supports
MULTI and SPOT metering. Full frame starts with MULTI and the other bodies
start with SPOT. Pass a `metering` list to choose the initial method first
and limit the available methods. After reset, inspect
`env.capabilities["camera"]["body"]` for the active body.

Select a lens independently of the camera body. The default `generic_zoom` retains
10–200 mm and f/1.4–22 on both larger sensor formats. Other simulated lenses include

- Zooms — `ultrawide_16_35_f28`, `standard_24_70_f28`, `telephoto_70_200_f28`
- Primes — `prime_24_f14`, `prime_35_f18`, `prime_50_f14`, `prime_85_f14`, `prime_135_f18`
- Close focus — `macro_100_f28` approximates a close-focusing prime without modelling focus breathing or calibrated reproduction ratios.

The phone requires its
integrated `phone_dual_zoom` lens. A mapping such as
`lens={"profile": "standard_24_70_f28", "focal_length_mm": [35, 50]}`
restricts a lens further. Focal lengths are actual millimetres.

For `Equipment(camera="smartphone")`, use `env.camera.zoom(2.125)` for 0.5×,
`env.camera.zoom(3.1875)` for 0.75× or `env.camera.zoom(4.25)` for 1× (default).
The phone approximates both cameras with one sensor and a continuous zoom.
The aperture follows the focal length from f/2.4 to f/1.8. The 13–26 mm
equivalent range is read-only.

```python
from physbooth import Equipment, PhysBooth

kit = Equipment(camera={"body": "full_frame", "metering": ["multi", "spot"]},
                lens="standard_24_70_f28",
                filters=["nd", "black_mist", "white_mist"])
with PhysBooth(equipment=kit, task="lighting_exposure") as env:
    original = env.reset()
    print(env.capabilities["camera"]["filters"])
    env.camera.set_nd_filter(stops=3)
    env.camera.set_diffusion_filter("black_mist", "1/4")
    shot = env.shoot()
    env.camera.set_diffusion_filter("off")
    env.camera.set_nd_filter(0)
```

`filters=None` supplies no filters. Use `"all"` or a list of names to equip them.
An equipped filter starts off. Task permissions `exposure.nd` and
`exposure.diffusion` control the corresponding actions independently. One ND
and one diffusion filter can be fitted together. Their settings survive captures,
task transitions, checkpoints and replay. The viewfinder marks fitted filters
with ND, BM or WM. Photographic metadata reports `lens_profile`, `nd_stops`
and `diffusion_filter`. Clean photos contain no overlays.

Lens shading reduces incident light before the PSF, filters and sensor.
The [lens manifest and sources](src/physbooth/_lens_shading.py) give corner
losses in EV for each lens at its native focal lengths and apertures. Nine
profiles use published full-frame tests as proxies. The generic zoom and
phone use estimates. The model interpolates in log aperture and linear
focal length, holds the nearest endpoint outside the sampled range, and
uses the nominal lens settings throughout each exposure. APS-C samples
the inner part of the same full-frame image circle.

For a design-corner loss V, a pixel at normalized radius r (capped at one)
loses `L = V r² (0.4 + 0.6 r²)` EV. The radial curve is an approximation.
Metering, including cropped spot readings and TTL preflash, sees the optical
loss regardless of the ISP setting. The ISP scales black-subtracted Bayer
samples by `2^(0.8 L)` before white balance and demosaicing, and their
variance by the squared gain. This leaves 20% of the loss in linear-light
EV before tone mapping. For example, 2.89 EV at 50 mm f/1.4 becomes
0.578 EV at the full-frame design corner. The gain cannot recover sensor
SNR. Disabling the ISP leaves the full optical loss in place.

Eight Sony FE lens profiles use a spatially varying point spread function
(SV-PSF). The [calibration tables and sources](src/physbooth/_lens_psf.py)
give published MTF50 measurements for the center and outer field. We fit
an isotropic Gaussian core after approximately removing the test camera's
pixel aperture. We interpolate residual variance over log f-number, focal
length and image radius, then include diffraction at 550 nm once. Missing
or physically inconsistent samples use neighboring valid anchors, with
constant residual variance beyond the measured range. APS-C uses the
central part of the full-frame image circle.

MTF50 constrains sharpness but cannot recover a full 2D kernel, coma or
color fringing. The generic zoom, 100 mm macro and phone retain the
spatially invariant estimate. All profiles use illustrative scattering
wings. Mist adds a normalized scatter kernel at 1/8, 1/4, 1/2 or 1 strength.
White mist spreads more light into distant shadows than black mist.

Cycles handles geometric defocus. The PSF acts on scene-linear light before
clipping, sensor noise and Bayer sampling, including with the sensor or ISP
disabled. Its pixel scale follows the internal render grid, so differences
can be subtle in low-resolution previews. No planner setting is required.

ND transmits `2**(-stops)` of ambient and flash light for 1–10 whole stops.
Both filters affect spot, multi and TTL metering. Unlocked automatic exposure
can compensate within the lens and shutter limits. AE lock retains the stored
meter reference. Removing filters restores the bare lens PSF.

## Task control

Run `python examples/task_switch.py` to try a staged session and a constrained one-light experiment. The [single-light YAML file](examples/single_light.yaml) specifies the initial pose of the light, its power range and the fixed exposure. Load it with `PhysBooth.from_config("examples/single_light.yaml")`. The [task guide](docs/tasks.zh.md) lists all ten presets, field permissions and usage counters.

```python
from physbooth import PhysBooth, Task

with PhysBooth(task="staging_only", equipment="portrait") as host:
    initial = host.reset()
    planner = host.planner
    planner.actor.set_pose({"yaw_deg": -20})
    host.set_task("composition_only")
    planner.camera.zoom(55)
    composition = planner.observe()
    host.set_task("lighting_only")
    planner.lighting.set_light("key", distance=1.8, azimuth=45, elevation=30, energy=35)
    host.set_task(Task(controllable=["lighting.power"]))
    print(planner.action_schemas()["set_light"])
    planner.lighting.set_light("key", energy=25)
    print(planner.usage)
```

The host owns task switching, equipment, reset and startup actions. Give a cooperating controller `host.planner` or pass only its action schemas and observations to an external process. The Blender worker enforces task permissions and checks for unintended state changes. A checkpoint can only be restored within the task that created it. Restoring a checkpoint preserves cumulative usage. The default `joint` task keeps all supported controls available. Omitting the equipment list retains the original dynamic equipment behavior.

Choose `observation="photographic"` for images, camera readings and receipts or `"rgb_only"` for just RGB. The latter hides explicit metering tools and returns empty camera and result fields. Failure signals, tool descriptions and resource counters remain available.

Camera motion follows the scene collision rules used for the subject. A pure volume boundary lets the camera pass. Solid obstacles can stop or redirect it. If the endpoint misses the target by at least 0.1 mm, the photographic receipt adds `"movement_limited": true`. Only host counters (`env.usage` and `env.task_usage`) include `camera_travel_m`. The `physbooth.camera` logger and recorder events (`camera_movements`) report each move's requested distance, actual displacement and endpoint error in metres. Distances are straight-line displacements even for orbits and slides.

### Portable lighting placement

The worker checks enabled emitters, reflectors and black flags when deployed, moved, resized or re-enabled. It checks each emitter in a preset or group move separately. Power and color changes leave positions alone. The camera flash stays mounted.

- The worker sweeps from the lighting pivot toward the requested position. Reflectors use their saved frame. World-space flags use the subject's head, or the camera in an empty scene. Only the final position must clear the subject.
- An obstacle first shortens the distance along the requested direction. If that leaves less than half the reach or no usable placement, the worker checks up to three nearby directions within 15° azimuth and 10° elevation. It keeps the feasible endpoint closest to the request. Lamp power stays as requested.
- Collision proxies use 90% of panel width and height or 90% of the point/spot radius (minimum nominal housing radius 5 cm), with 3 cm clearance around the proxy. Rendered dimensions stay unchanged. Small edge overlaps are possible. The model omits stands, cables, device-to-device interference and the route a person would take to carry equipment.

A constrained photographic receipt adds `"placement_limited": true`. If no candidate fits, `LIGHT_PLACEMENT_BLOCKED` rolls back the action batch. The host logger `physbooth.lighting` and recorder field `light_placements` include per-device positions, distances, angle changes, obstacle and method. Replay compares these records.

### Experiment limits

The external planner or benchmark runner decides when to stop and which checkpoints to keep. Read `planner.usage` for session totals and `planner.task_usage` for the current task. Both report the number of live checkpoints across the session. A successful nonempty action batch counts as one step, even if the planner made several model calls. Count planner rounds separately when needed.

Starting with 0.1.3, remove `Budget` imports and move any `budget` entries from the simulator and task configurations to the runner. Old entries raise an error to avoid silently running a previously capped experiment without limits.

## SDK contract

- Call `reset()` to start a fresh session and get its first observation. Read `env.capabilities` for Blender version, device, lens limits, actor type and joint names. `observe()` uses preview samples. `shoot()` uses final samples. Both return an `Observation` with a Pillow RGB `image`, a filtered `camera` dictionary and `results`.
- Use `env.camera`, `env.lighting` and `env.actor` for [single commands](src/physbooth/controls.py). For example, `env.camera.meter_uv((.5, .6), adjust_exposure=False)` reads a spot. `meter_spot(uv)` and `meter_matrix()` request exposure adjustment and lock. Screen UVs use the lower-left origin. Lens lengths are in mm, distances in meters and camera angles in degrees.
- `physbooth.action_schemas()` returns JSON parameter schemas for all supported actions. Send a list of up to 128 action objects via `apply()` for receipts or `step()` for receipts with a preview. The worker checks device and rig constraints. No planner stage, reward, model call or Judge is imposed.
- `PhysBooth(timeout=300)` sets the Blender socket timeout in seconds. Use a positive finite number within the platform limit, or `None` for blocking I/O. The optional SMPLest-X request and startup timeouts require positive finite seconds.
- Pass the opaque string returned by `save_state()` unchanged to `restore_state()` or `release_state()`. A malformed handle raises `RequestError` locally. An already released or unknown handle raises `SimulationError` with `CHECKPOINT_EXPIRED` or `CHECKPOINT_UNKNOWN` before dispatch. Restoring across a task switch raises `CHECKPOINT_TASK_MISMATCH`. Recordings retain public checkpoint IDs and target states so replay can verify skipped requests.
- Use `exc.to_dict()` on `RequestError` (a local `ValueError`) or `SimulationError` (a `RuntimeError`) for [structured action feedback](docs/action-feedback.md). The zero-based `action_index` identifies the failing action in a batch when available.
- Each nonempty batch uses one private rollback file. Invalid schemas fail before execution. On an execution error check `SimulationError.rolled_back`. A lost worker has an unknown action outcome. Call `reset()` to start over. Checkpoints are full Blender snapshots, local to the session and potentially large. Group actions, release unneeded handles and use a context manager. Closing or resetting discards private files. Save photographs separately. Seeded GPU renders can still vary slightly.
- Use trusted assets and callbacks. Pass only actions and observations to an external policy. The local Python client and worker are trusted processes, with no sandbox for arbitrary Python code.

## Scenes and subjects

### Discover and validate a scene (0.2.5)

```python
from physbooth import PhysBooth, SceneCatalog

catalog = SceneCatalog()
choices = catalog.options("american_classroom")
print(choices.initial_viewports, choices.lighting_conditions)
start = "near_windows" if "near_windows" in choices.initial_viewports else "default"
with PhysBooth("american_classroom", initial_viewport=start,
               lighting_condition=choices.lighting_condition,
               camera="full_frame") as env:
    first = env.reset()
    print(first.scene_options)  # also available as env.planner.scene_options
```

Use `initial_viewport` for the starting position and `camera` for the simulated camera profile. Supply the planner with `catalog.options(scene)` to let it choose a starting viewpoint and lighting condition before launch. The [scene manifest](docs/scene-catalog.md) binds each semantic ID to a camera in the asset. Unlabeled scenes report an empty lighting list and keep the saved lighting. Unsupported choices fail before Blender starts. Use `env.validate(blender=True)` for optional host-side binding checks.

Twelve paired assets support `lighting_condition="day"` or `"night"` at session creation. American Classroom, Amusement Park, Bakery Cafe, Chinese Street, Kyoto Pagoda Street, Curved Staircase, Moroccan Riad and Vintage Natatorium default to day. Record Shop, Boutique Street, Hong Kong and Rainy Alley default to night. Use the [matching manifests and Blender assets](docs/scene-catalog.md#paired-day-and-night-lighting). Omitting the option preserves the authored default.

### Local assets

For a matching 50-scene library, link individual files into `assets-local/`. The helper uses the library’s own manifests and collision rules when present and fills missing metadata from the SDK kit. Use only with matching scene revisions. The helper refuses to overwrite unrelated files. The SDK reads scene and G9 input files into private working copies before loading them. Keep the source library mounted for external textures. The package contains no third-party blends.

```sh
python tools/link_assets.py /path/to/library
export PHYSBOOTH_ASSETS="$PWD/assets-local"
python examples/afterhours.py
```

The [Afterhours Bar example](examples/afterhours.py) uses a compatible GPU and the local Ariel character. It writes `initial.jpg`, `view.jpg` and `portrait.jpg` in the working directory. Custom scenes use `scenes/<id>.blend`, an unparented perspective camera called `MainCamera` by default and optional `scenes/collision/<id>.json`. Publish additional starting positions in the scene manifest and select one with `initial_viewport=`. The inventory records available assets. Compatibility varies by scene and rig.

- To place the initial subject behind foreground furniture or on a narrow walkway, set the camera object's `pb_default_support_xyz` custom property to three world coordinates in metres at foot level. The simulator traces down from 1.9 m above that mark and requires an upward surface within 5 cm of the marked height. A blocked or missing support fails initialization. Cameras without a mark retain the viewfinder search. Explicit `target_uv` actions remain independent.
- Choose `actor=None` for an empty scene or keep the default `"mannequin"` for dependency-free debugging. For local character assets use `"XBot"`, `"YBot"` (case-sensitive Mixamo file stems), a supported Genesis 9 file stem such as `"ariel_floral_pixie"`, or `"smplx"`.
- Obtain **X Bot** directly from [Adobe Mixamo](https://www.mixamo.com/) for permitted uses. Import your own skinned FBX into an empty Blender file at default scale with animation disabled. Keep the original bone names, pack resources and save as `$PHYSBOOTH_ASSETS/human/XBot.blend`. Keep the character on your machine. Check [Mixamo's AI/ML restrictions](https://wwwimages2.adobe.com/content/dam/cc/en/legal/servicetou/Mixamo-Addl-Terms-en_US-20210623.pdf) before use.
- Place the licensed Bot files in `$PHYSBOOTH_ASSETS/human/`. Direct placement and rig-local joint control work without Rokoko. For example, call `env.actor.set_pose({"yaw_deg": 15, "joints": {"left_elbow": [0, 20, 0]}})` after resetting `PhysBooth(actor="XBot")`. Both Bots report `mixamo` and 52 joint names. Use `retargeter=Rokoko()` with the SMPL-X data for [canonical poses and language staging](docs/staging.md).
- `env.actor.set_pose({"joints": {"right_elbow": [-40, 0, 0]}})` assigns rig-local XYZ Euler angles in degrees. A pose may also specify camera-relative `yaw_deg` or a `target_uv` for placement on a visible upward surface. The lowest evaluated mesh point sets ground height. This does not guarantee balance or seated support. G9 also supports `env.actor.look_at_camera()` on compatible eye rigs.
- For SMPL-X set `PHYSBOOTH_SMPLX_DATA` to a licensed add-on data directory containing `smplx_model_20230302.blend`. Supply `body_pose` as 21 axis-angle vectors in radians in SMPL-X body order. The optional `anatomical` and `collision` corrections are specific to this adapter.
- Use `env.actor.set_pose(SMPLXPose(...), support="auto")` for complete canonical poses. Both direct poses and language staging support [visual contact fitting](docs/staging.md#visual-support-fitting) with `auto`, `standing`, `seated` or `none`. Configure `PoseCorrection` and optional `Rokoko()` on the host, independently of language staging.

### Optional natural language staging

For a paid end-to-end check, see the [0.2.2 validation example](docs/staging.md#live-validation). It uses an external language planner, two generated proposals, calibrated lifting, optional Genesis 9 retargeting, a final photograph and offline replay.

Configure `PhysBooth(actor="smplx", staging=Staging(proposal=..., lifting=...))` on the host. The planner calls `env.actor.stage("Sit on the stool.", target_uv=(0.45, 0.35))` and then `env.observe()`. The [staging guide](docs/staging.md) covers installation, provider interfaces, external requests, permissions, direct SMPL-X input and Genesis 9 transfer. Legacy host callbacks remain available separately.

The [optional lifting service](services/lifting/README.md) supports SDK-managed native inference with `SMPLestX(device="cuda:0")` or a user-managed local, Docker or remote service with `SMPLestX(endpoint="http://127.0.0.1:6007")`. The SDK and Blender do not import PyTorch.

## Host logging and recording

Enable standard Python logging in your application. The SDK configures no global handlers. You can select `physbooth.session`, `.blender`, `.camera`, `.lighting`, `.actor`, `.state` or `.capture` independently under the `physbooth` namespace.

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

Version 0.2.1 adds [staging events and profiling](docs/staging.md#staging-logs-and-profiling-021). One attempt covers preflight, reference views, generation, lifting and pose application. For a compatible lifting service, the profile includes request-scoped PyTorch CUDA peaks and multiview consistency.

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

Use trusted recordings, including the asset library. SHA-256 checks detect accidental edits. They do not authenticate a session. Replay and the offline viewer require the current SDK, recording schema, protocol and contact algorithm. Each recording must contain digests for the manifest, event stream and any retained images. Record a new session after a format change. The reader verifies event pairs, revision links and live checkpoint references. An incomplete or ambiguous transaction stops replay. Pre-execution rejections and confirmed rollbacks are listed as skipped requests.

Replay opens a fresh worker with the original SDK configuration, seed and render settings. It checks input hashes and resolved scene metadata before launching Blender, verifies the Blender version and Cycles device, maps saved checkpoints to new handles and executes the committed actions in order. Metering and capture run again on the physical simulator. Recorded pose actions need no external staging provider. The archive includes no scene, character asset, checkpoint file or external textures. Executable and library paths come from the replay host.

`replay.json` compares action batches, task transitions, counters, public receipts and camera values using a numeric tolerance of 1e-5 (absolute and relative). Only the rendered meter deviation (`meter_deviation_ev`) allows an absolute tolerance of 0.0001 EV. A rejected cross-task restore is skipped only when the log confirms the target belongs to an earlier task generation. Pixel verification uses the SHA-256 of the original uncompressed RGB bytes, including when images were omitted. Retain PNGs to also measure mean and maximum absolute channel differences on the 8-bit scale. GPU and denoiser variability can change pixels. Use `--strict-pixels` to fail after writing the report on any RGB mismatch. The HTML reports pre-JPEG differences. Source recordings remain untouched.
