---
pretty_name: PhysBooth
license: other
viewer: false
language:
  - en
tags:
  - 3d
  - blender
  - photography
  - simulation
  - embodied-ai
  - arxiv:2605.30318
---

![PhysBooth — A simulator for agentic photography with physically based imaging. Vintage Natatorium, the Manhattan Bridge seen from DUMBO in Brooklyn, Aquarium Gallery and a moving train on the New York subway.](./media/cover.jpg)

**[Website](https://physbooth.github.io/)** · **[Documentation](https://physbooth.github.io/docs/)** · **[PyPI](https://pypi.org/project/physbooth/)** · **[Paper](https://arxiv.org/abs/2605.30318)** · **[Quick Start](#first-photograph)** · **[360° Viewer](https://physbooth.github.io/scenes/)** · **[Licenses](./LICENSE.md)**

**PhysBooth is a physically based simulation environment for agentic photography.** Explore 50 radiometrically calibrated 3D scenes, direct subjects and shape the light. Use the viewfinder and meter to frame each shot and set exposure. PhysBooth simulates the lens, sensor and image processing to produce the final photograph.

## Photograph a passing train

Keep the waving hand sharp as the train blurs past. In this example, a scripted agent checks the shutter speed after adding two lights. At 1/507 s the train doors are still sharp, so it switches to manual exposure at 1/8 s.

[![An agent observes the platform, poses the subject, reframes the shot, adds two lights and slows the shutter. PhysBooth returns the viewfinder image and camera readings after each step.](./media/agent-loop.jpg)](./media/agent-loop.jpg)

## Photography in motion

![Boutique Street at a fixed focal length, during a zoom burst, and with the same zoom plus rear-curtain flash.](./media/zoom-flash.jpg)

*Boutique Street · 1/8 s · f/4 · ISO 100 · Same pose, camera position and focus. Rear flash at 1/16 power. · [Full size](./media/zoom-flash.jpg)*

Zooming from 40 to 52 mm while the shutter is open stretches the string lights into trails. The fingers blur too. In the last frame, a short flash just before the shutter closes picks out the fingertips while the trails remain.

## Calibrated lighting, day and night

Scene lighting is calibrated against real-world illuminance ranges. In Hong Kong, the road receives 29 times as much light as the covered sidewalk by day. At night the sidewalk receives nearly five times as much light as the road.

[![Hong Kong by day and night. Four dots show simulated illuminance at the same street-level locations.](./media/illuminance.jpg)](./media/illuminance.jpg)

## Choose your camera

Camera and lens profiles span five sensor formats, from smartphone to medium format, and are calibrated against real-world sensor and optical performance.

[![Camera bodies and lenses above five sensor formats shown to scale, from smartphone through 1-inch, APS-C and full frame to medium format.](./media/camera-family.jpg)](./media/camera-family.jpg)

## From photons to photographs

The [camera simulator](https://physbooth.github.io/docs/#ref-simulation/imaging-calibration) turns light traced by Cycles into a photograph through lens optics, Bayer sensor sampling and image processing.

![Imaging Lab test crops. Lens profile, sensor noise and image processing are disabled in the top row and enabled in the bottom row of their respective columns. Expected green-channel sensor SNR on the grey sphere from light to shade is 21.3, 15.0 and 10.3 dB.](./media/imaging.jpg)

*Imaging Lab · Included in the full library. Compare the glow, shadow noise and color bands in each column. · [Full size](./media/imaging.jpg)*

## First photograph

Start with **Mirror Gallery** on Linux x86-64 with Python 3.10+. No character or AI model is required.

```bash
python -m pip install physbooth
python -m physbooth setup blender
```

If the dataset requires authentication, run `hf auth login` before downloading the scene.

```bash
python -m physbooth setup scenes mirror_gallery
```

```python
from physbooth import PhysBooth

with PhysBooth("mirror_gallery", actor=None) as camera:
    camera.reset()
    camera.shoot().viewfinder.save("mirror-gallery.jpg", quality=95)
```

![Mirror Gallery with the native PhysBooth viewfinder status bar](./media/mirror-gallery.jpg)

*Use `.viewfinder` for the camera readout or `.image` for a clean photograph.*

## Shot presets

![Neon Convenience Store portrait without a prop and with a red umbrella](./media/props.jpg)

The `rain_portrait` preset adjusts XBot’s grip around the umbrella. Pass `props=[]` to `from_preset` to keep the pose without the umbrella.

<details>
<summary>Set up XBot and photograph the umbrella portrait</summary>

Download **X Bot** from [Adobe Mixamo](https://www.mixamo.com/) as an FBX with skin and no animation. Leave it in your Downloads folder. The SDK imports and verifies it locally.

```bash
python -m physbooth setup xbot
python -m physbooth setup scenes neon_convenience_store
```

```python
from physbooth import PhysBooth, SceneCatalog

shot = SceneCatalog().shot_presets("neon_convenience_store")["rain_portrait"]
with PhysBooth.from_preset(shot) as camera:
    camera.reset()
    camera.shoot().image.save("rain-portrait.jpg", quality=95)
```

</details>

Adobe's terms apply independently. In particular, the [Mixamo Additional Terms](https://wwwimages2.adobe.com/content/dam/cc/en/legal/servicetou/Mixamo-Addl-Terms-en_US-20210623.pdf) and [Adobe General Terms §17](https://www.adobe.com/legal/terms.html) restrict AI/ML uses, including testing. A personal download does not grant permission for those uses. Use an independently authorized character and compatible presets for any use outside those permissions.

<details>
<summary>All 25 shot presets and their props</summary>

| Scene | Shot | Pose | Props |
|---|---|---|---|
| `afterhours_bar` | `copper_toast` | `raising_mug` | `copper_mug` |
| `alpine_village` | `mountain_watch` | `scanning_peaks` | `binoculars` |
| `american_classroom` | `first_flight` | `launching_plane` | `paper_airplane` |
| `amusement_park` | `fairground_breeze` | `raising_pinwheel` | `pinwheel` |
| `attic_art_studio` | `color_study` | `choosing_brush` | `paint_box` |
| `boutique_street` | `night_portrait` | `finger_frame` | — |
| `chinese_street` | `after_school` | `slung_over_shoulder` | `school_backpack` |
| `chinese_street` | `summer_stroll` | `showing_fan` | `folding_fan` |
| `corner_bookstore` | `window_reading` | `reading_by_window` | `open_book` |
| `dover_white_cliffs` | `sea_breeze` | `looking_out` | `red_scarf` |
| `lakeside_cabin` | `quiet_cast` | `watching_float` | `fishing_kit` |
| `mediterranean_beach` | `beach_day` | `cradling_ball` | `beach_ball` |
| `modern_gym` | `strength_training` | `single_arm_curl` | `dumbbell` |
| `moroccan_riad` | `poolside` | `leaning_by_pool` | `paper_boat` |
| `neon_convenience_store` | `rain_portrait` | `catching_rain` | `red_umbrella` |
| `rainy_alley` | `streetlight` | `catching_light` | — |
| `record_shop` | `piano_recital` | `playing_piano` | — |
| `school_corridor` | `hallway_dribble` | `stopping_ball` | `soccer_ball` |
| `subway_platform` | `farewell` | `waving_goodbye` | — |
| `subway_platform` | `last_train` | `waiting_by_suitcase` | `rolling_suitcase` |
| `victorian_parlor` | `next_move` | `studying_board` | `chess_table` |
| `vintage_natatorium` | `pool_break` | `resting_on_pool_edge` | `swim_ring` |
| `vintage_theatre` | `on_stage` | `singing` | — |
| `violet_car` | `road_trip` | `leaning_on_car` | `leather_suitcase` |
| `yearbook_studio` | `graduation_day` | `graduation_v_sign` | `graduation_cap` |

</details>

## Scene gallery

**[Explore all 50 scenes in 360°](https://physbooth.github.io/scenes/)** · Drag to look around or choose another viewpoint. Twelve scenes offer both day and night lighting.

[![Ten featured scenes including DUMBO Bridge View, Moroccan Riad, Aquarium Gallery, Kyoto Pagoda Street, Vintage Natatorium, Afterhours Bar, Dover White Cliffs, Record Shop, Pisa Tower Square, Hong Kong](./media/featured.jpg)](https://physbooth.github.io/scenes/)

Expand a group for SDK IDs and lighting options. Select a scene name to open its panorama.

<details>
<summary>01–10 · City streets</summary>

![DUMBO Bridge View, Hong Kong, Boutique Street, Kyoto Pagoda Street, Chinese Street, Rainy Alley, Westminster Street, Corner Bookstore, Neon Convenience Store, Hachiko Shibuya](./media/streets.jpg)

| No. | Scene | SDK ID | Starting viewpoints | Lighting |
|---|---|---|---|---|
| 01 | [DUMBO Bridge View](https://physbooth.github.io/scenes/#scene/dumbo_bridge_view/authored) | `dumbo_bridge_view` | `default` | authored |
| 02 | [Hong Kong](https://physbooth.github.io/scenes/#scene/hong_kong/night) | `hong_kong` | `default` | day, night |
| 03 | [Boutique Street](https://physbooth.github.io/scenes/#scene/boutique_street/night) | `boutique_street` | `default` | day, night |
| 04 | [Kyoto Pagoda Street](https://physbooth.github.io/scenes/#scene/kyoto_pagoda_street/day) | `kyoto_pagoda_street` | `default` | day, night |
| 05 | [Chinese Street](https://physbooth.github.io/scenes/#scene/chinese_street/day) | `chinese_street` | `default` | day, night |
| 06 | [Rainy Alley](https://physbooth.github.io/scenes/#scene/rainy_alley/night) | `rainy_alley` | `default` | day, night |
| 07 | [Westminster Street](https://physbooth.github.io/scenes/#scene/westminster_street/authored) | `westminster_street` | `default` | authored |
| 08 | [Corner Bookstore](https://physbooth.github.io/scenes/#scene/corner_bookstore/authored) | `corner_bookstore` | `default` | authored |
| 09 | [Neon Convenience Store](https://physbooth.github.io/scenes/#scene/neon_convenience_store/authored) | `neon_convenience_store` | `default` | authored |
| 10 | [Hachiko Shibuya](https://physbooth.github.io/scenes/#scene/hachiko_shibuya/authored) | `hachiko_shibuya` | `default` | authored |

</details>

<details>
<summary>11–20 · Landscapes and gardens</summary>

![Bamboo Grove, Alpine Village, Lakeside Cabin, Dover White Cliffs, Dutch Windmills, Tree Walk, Mediterranean Beach, Garden Gate, Moroccan Riad, Clay Tennis Club](./media/outdoors.jpg)

| No. | Scene | SDK ID | Starting viewpoints | Lighting |
|---|---|---|---|---|
| 11 | [Bamboo Grove](https://physbooth.github.io/scenes/#scene/bamboo_grove/authored) | `bamboo_grove` | `default` | authored |
| 12 | [Alpine Village](https://physbooth.github.io/scenes/#scene/alpine_village/authored) | `alpine_village` | `default` | authored |
| 13 | [Lakeside Cabin](https://physbooth.github.io/scenes/#scene/lakeside_cabin/authored) | `lakeside_cabin` | `default`, `pier_side` | authored |
| 14 | [Dover White Cliffs](https://physbooth.github.io/scenes/#scene/dover_white_cliffs/authored) | `dover_white_cliffs` | `default` | authored |
| 15 | [Dutch Windmills](https://physbooth.github.io/scenes/#scene/dutch_windmills/authored) | `dutch_windmills` | `default` | authored |
| 16 | [Tree Walk](https://physbooth.github.io/scenes/#scene/tree_walk/authored) | `tree_walk` | `default`, `foot_of_stairs` | authored |
| 17 | [Mediterranean Beach](https://physbooth.github.io/scenes/#scene/mediterranean_beach/authored) | `mediterranean_beach` | `default` | authored |
| 18 | [Garden Gate](https://physbooth.github.io/scenes/#scene/garden_gate/authored) | `garden_gate` | `default` | authored |
| 19 | [Moroccan Riad](https://physbooth.github.io/scenes/#scene/moroccan_riad/day) | `moroccan_riad` | `default` | day, night |
| 20 | [Clay Tennis Club](https://physbooth.github.io/scenes/#scene/clay_tennis_club/authored) | `clay_tennis_club` | `default` | authored |

</details>

<details>
<summary>21–30 · Landmarks and galleries</summary>

![Cloud Gate, Eiffel Tower, Pisa Tower Square, Orsay Clock, Stained Glass Cathedral, Brutalist Hall, Tokyo Church, Renaissance Gallery, Mirror Gallery, Vintage Theatre](./media/architecture.jpg)

| No. | Scene | SDK ID | Starting viewpoints | Lighting |
|---|---|---|---|---|
| 21 | [Cloud Gate](https://physbooth.github.io/scenes/#scene/cloud_gate/authored) | `cloud_gate` | `default` | authored |
| 22 | [Eiffel Tower](https://physbooth.github.io/scenes/#scene/eiffel_tower/authored) | `eiffel_tower` | `default` | authored |
| 23 | [Pisa Tower Square](https://physbooth.github.io/scenes/#scene/pisa_tower_square/authored) | `pisa_tower_square` | `default` | authored |
| 24 | [Orsay Clock](https://physbooth.github.io/scenes/#scene/orsay_clock/authored) | `orsay_clock` | `default` | authored |
| 25 | [Stained Glass Cathedral](https://physbooth.github.io/scenes/#scene/stained_glass_cathedral/authored) | `stained_glass_cathedral` | `default` | authored |
| 26 | [Brutalist Hall](https://physbooth.github.io/scenes/#scene/brutalist_hall/authored) | `brutalist_hall` | `default` | authored |
| 27 | [Tokyo Church](https://physbooth.github.io/scenes/#scene/tokyo_church/authored) | `tokyo_church` | `default`, `sanctuary` | authored |
| 28 | [Renaissance Gallery](https://physbooth.github.io/scenes/#scene/renaissance_gallery/authored) | `renaissance_gallery` | `default`, `triptych` | authored |
| 29 | [Mirror Gallery](https://physbooth.github.io/scenes/#scene/mirror_gallery/authored) | `mirror_gallery` | `default` | authored |
| 30 | [Vintage Theatre](https://physbooth.github.io/scenes/#scene/vintage_theatre/authored) | `vintage_theatre` | `default`, `balcony` | authored |

</details>

<details>
<summary>31–40 · Interiors and studios</summary>

![Afterhours Bar, Bakery Cafe, Record Shop, Attic Art Studio, Minimalist Lounge, Curved Staircase, Rainy Bedroom, Victorian Parlor, American Classroom, Yearbook Studio](./media/interiors.jpg)

| No. | Scene | SDK ID | Starting viewpoints | Lighting |
|---|---|---|---|---|
| 31 | [Afterhours Bar](https://physbooth.github.io/scenes/#scene/afterhours_bar/authored) | `afterhours_bar` | `default`, `bar_side` | authored |
| 32 | [Bakery Cafe](https://physbooth.github.io/scenes/#scene/bakery_cafe/day) | `bakery_cafe` | `default`, `facing_counter` | day, night |
| 33 | [Record Shop](https://physbooth.github.io/scenes/#scene/record_shop/night) | `record_shop` | `default`, `piano_corner` | day, night |
| 34 | [Attic Art Studio](https://physbooth.github.io/scenes/#scene/attic_art_studio/authored) | `attic_art_studio` | `default` | authored |
| 35 | [Minimalist Lounge](https://physbooth.github.io/scenes/#scene/minimalist_lounge/authored) | `minimalist_lounge` | `default` | authored |
| 36 | [Curved Staircase](https://physbooth.github.io/scenes/#scene/curved_staircase/day) | `curved_staircase` | `default` | day, night |
| 37 | [Rainy Bedroom](https://physbooth.github.io/scenes/#scene/rainy_bedroom/authored) | `rainy_bedroom` | `default` | authored |
| 38 | [Victorian Parlor](https://physbooth.github.io/scenes/#scene/victorian_parlor/authored) | `victorian_parlor` | `default`, `by_coffee_table` | authored |
| 39 | [American Classroom](https://physbooth.github.io/scenes/#scene/american_classroom/day) | `american_classroom` | `default`, `near_windows` | day, night |
| 40 | [Yearbook Studio](https://physbooth.github.io/scenes/#scene/yearbook_studio/authored) | `yearbook_studio` | `default`, `library`, `alpine_lake`, `conservatory`, `terracotta` | authored |

</details>

<details>
<summary>41–50 · Transit and public spaces</summary>

![Cable Car, Subway Platform, Metro Concourse, Violet Car, School Corridor, BeforeShutter Arena, Amusement Park, Aquarium Gallery, Modern Gym, Vintage Natatorium](./media/motion.jpg)

| No. | Scene | SDK ID | Starting viewpoints | Lighting |
|---|---|---|---|---|
| 41 | [Cable Car](https://physbooth.github.io/scenes/#scene/cable_car/authored) | `cable_car` | `default` | authored |
| 42 | [Subway Platform](https://physbooth.github.io/scenes/#scene/subway_platform/authored) | `subway_platform` | `default` | authored |
| 43 | [Metro Concourse](https://physbooth.github.io/scenes/#scene/metro_concourse/authored) | `metro_concourse` | `default` | authored |
| 44 | [Violet Car](https://physbooth.github.io/scenes/#scene/violet_car/authored) | `violet_car` | `default`, `interior` | authored |
| 45 | [School Corridor](https://physbooth.github.io/scenes/#scene/school_corridor/authored) | `school_corridor` | `default` | authored |
| 46 | [BeforeShutter Arena](https://physbooth.github.io/scenes/#scene/beforeshutter_arena/authored) | `beforeshutter_arena` | `default` | authored |
| 47 | [Amusement Park](https://physbooth.github.io/scenes/#scene/amusement_park/day) | `amusement_park` | `default` | day, night |
| 48 | [Aquarium Gallery](https://physbooth.github.io/scenes/#scene/aquarium_gallery/authored) | `aquarium_gallery` | `default` | authored |
| 49 | [Modern Gym](https://physbooth.github.io/scenes/#scene/modern_gym/authored) | `modern_gym` | `default` | authored |
| 50 | [Vintage Natatorium](https://physbooth.github.io/scenes/#scene/vintage_natatorium/day) | `vintage_natatorium` | `default`, `starting_blocks` | day, night |

</details>

## Full library

Install all 50 scenes, the Imaging Lab, poses and props (about 12 GiB).

```bash
python -m physbooth setup scenes --all
```

**Compatibility** · Scene library 1.0.0 · [PhysBooth 0.3.0](https://pypi.org/project/physbooth/0.3.0/) · Blender 4.5.8 LTS

## Photography controls compared

[![Beyond viewpoint selection. All three projects document viewpoint control. PhysBooth also documents subject posing, props, lighting, manual focus, exposure, flash and physical image formation.](./media/comparison.jpg)](./media/comparison.jpg)

[EZCAM-Bench](https://openfly.art/#bench) specifies a 90° horizontal field of view. [PhotoFlow](https://github.com/Visionary-Laboratory/PhotoFlow) documents aperture control for depth of field. A dash means the feature is undocumented. · [Full size](./media/comparison.jpg)

## License and access

PhysBooth’s original scene content, poses, props, anchors and metadata are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), subject to the [per-scene license table and exclusions](./LICENSE.md). Third-party content retains its own terms.

**Pending** · Rainy Alley, Corner Bookstore, Lakeside Cabin, Tokyo Church, Bakery Cafe and Minimalist Lounge. These six `.blend` files are included in the library. The CC BY 4.0 grant does not cover them.

The [PhysBooth software licenses](https://pypi.org/project/physbooth/0.3.0/#user-content-licensing) cover the host SDK (Apache-2.0) and Blender backend (GPL-3.0-or-later). They do not grant rights to dataset assets or third-party characters. The SDK, character rigs and model weights are distributed separately.

## Citation

If you use PhysBooth in research, please cite [Before the Shutter](https://arxiv.org/abs/2605.30318) and record the SDK version, dataset revision and scene IDs used in your experiment.

```bibtex
@article{jiang2026before,
  title   = {Before the Shutter: Aesthetic and Actionable Portrait Photography Planning},
  author  = {Jiang, Ruixiang and Chen, Chang Wen},
  journal = {arXiv preprint arXiv:2605.30318},
  year    = {2026}
}
```
