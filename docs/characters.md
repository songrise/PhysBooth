# Characters, poses and props

## Install XBot and YBot

```sh
python -m physbooth setup bots
```

The setup command uses the `physbooth.setup` logger. By default it prints download instructions, import progress and verification results to stdout, and warnings and errors to stderr. It leaves your application’s logging configuration unchanged.

To install just one missing character, run `python -m physbooth setup xbot` or `python -m physbooth setup ybot`. If your session passes an explicit asset directory, pass the same directory to setup with `--assets /path/to/library`.

The default command installs both characters locally. If a file is missing, the command opens [Adobe Mixamo](https://www.mixamo.com/) and waits up to ten minutes per character. Sign in, select **X Bot** and **Y Bot** under **Characters** and download each as **FBX Binary with skin**, without animation. Use the default filenames. Login and downloads stay in your browser.

The command looks for the named FBX files in the asset library's `human/` folder, the current directory and `~/Downloads`, in that order. Blender converts them, verifies all 52 controllable joints and checks an arm and a finger pose. Existing `.blend` files are checked and never overwritten. The default library is `~/.local/share/physbooth/assets`. An existing `assets-local/` in the working directory takes precedence. To use the same library across projects, set `PHYSBOOTH_ASSETS` or pass matching `--assets` and `assets=` paths.

```sh
# Server or offline installation from a directory containing both FBX files
python -m physbooth setup bots --source /path/to/downloads
# One character only
python -m physbooth setup xbot --source "/path/to/X Bot.fbx"
python -m physbooth setup ybot
```

Use `--no-browser` to print the link and wait, or `--timeout 0` to check local files immediately. Use only trusted files you are authorized to use. The SDK and dataset do not include the character models.

**Genesis 9 loader coming soon.** Existing compatible Genesis 9 `.blend` files still work.

## Initial actor placement

By default, `initial_placement="deferred"` loads the selected rig and starts with an empty view. An initial pose or the first successful `set_pose`, `actor.preset` or `stage` places the actor. Until then AF-C has no subject to track. Query `planner.action_schemas()` again after placement or restore to discover subject-dependent tools such as orbit, subject metering and portrait lighting.

- Supply `target_uv` for a visible support or send a complete SMPL-X pose with translation. Neither needs a default standing point. A first pose with only local joint edits or yaw requests the scene's standing point at that time.
- For a portrait with fixed placement, use `PhysBooth(initial_placement="standing", task="composition_only")` or provide a `set_pose` action in `initial_state` before the task starts. The same choice applies to pose-only and lighting tasks.
- With `actor=None` the session has no rig and cannot stage a subject.

## Shot presets

The optional preset overlay is distributed through [PhysBooth on Hugging Face](https://huggingface.co/datasets/Ruixiang/PhysBooth). For manual installation, place `poses/`, `props/` and `anchors/` next to `scenes/` in `$PHYSBOOTH_ASSETS`. The gallery recipes require a local XBot installation.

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

## Portable props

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
