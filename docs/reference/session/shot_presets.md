<!-- status: ready -->

Look up saved shots by name on the host. The catalog reads the installed pose library without starting Blender.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Returns a dictionary of [ShotPreset](#ref-session-shot-preset) objects, or an empty dictionary if the scene has no shots. Use the shot name here and the pose name with [actor.preset()](#ref-actor-apply-pose-preset). A recipe can name an optional prop that is missing locally. Check `env.validate()` or override with `props=[]` when [loading the shot](#ref-session-from-preset).

## Included shots

| Scene | Shot | Pose | Prop |
| --- | --- | --- | --- |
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

These shots use XBot. Install the matching scene, character and pose files. Use [options()](#ref-session-options) to check individual choices.

The open book, beach ball and binoculars position both hands and follow the right wrist. If you change either arm, adjust the other hand to maintain contact. The graduation cap follows the head and leaves both hands free.

In Chinese Street, select `after_school` for the backpack or `summer_stroll` for the fan. The backpack follows the upper body and positions the right hand on the strap.

The fishing kit, paint box, chess table and leather suitcase use fixed [scene anchors](#ref-actor-set-props), as do the swim ring, soccer ball, rolling suitcase and paper boat. The poses line up with these objects at reset. Moving the actor can break contact.

Use `quiet_cast` to start on the pier with a rod on its stand and a float on the lake. In `color_study`, the painter reaches for a brush in the jar. In `next_move`, the player leans over a chess table beside the sofa. In `road_trip`, the traveler rests against the car with a leather suitcase on the gravel.

{{related}}
