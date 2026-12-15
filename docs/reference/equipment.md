Define the camera body, lens, on-camera flash and portable devices available to a session. The [task](#ref-task) determines which controls the planner can use within these limits.

@signature

## Parameters

@params
camera | str or dict | Profile name or mapping of [camera restrictions](#ref-equipment/camera-settings). An omitted body inherits the session camera.
lens | dict | `focal_length_mm` and `aperture` accept a fixed number or an inclusive `[min, max]` inside the body limits. A fixed focal length removes zoom. A fixed aperture removes aperture control and S mode.
flash | bool or dict | Inherit the body flash with `True` or `None`, disable it with `False`, or specify [flash limits](#ref-equipment/on-camera-flash). Availability alone does not fire it.
lights | list or tuple | [Portable device definitions](#ref-equipment/portable-devices). Each ID must be unique. The empty list provides no off-camera devices.
lighting | dict | Alternate form `{"devices": [...]}`. Supply either this mapping or `lights`, never both.

**Inventory matters.** `PhysBooth(equipment=None)` and `equipment="a3pose_original"` leave the portable inventory unrestricted. `PhysBooth(equipment=Equipment())` declares an empty inventory. A kit lists available devices. The planner must still deploy them.

## Camera profiles

@profiles

These are the simulator's supported configurations. The [initial viewport](#ref-session/initial_viewport) selects a position in the scene. The camera profile sets the lens and capture response. SPOT starts at the frame center.

## Preset kits

Pass a kit name to `PhysBooth(equipment=...)`. The portrait fill is limited to 1–60 W and the bounce panel measures 1.2 × 1.2 m. A kit must fit the selected body's lens limits.

@kits

## Camera settings

Within `Equipment(camera={...})`, a supplied list must be nonempty and contain unique, supported choices.

| Key | Accepted values and effect |
| --- | --- |
| `body` | A [profile name](#ref-equipment/camera-profiles). Overrides the session fallback. |
| `iso` | List of supported integers, or a mapping with `min`, `max` and `step_ev`. Defaults are 100, 12800 and 1/3 stop. Only 1/3 and 1 are valid steps. A one-stop step selects every third level before range filtering. |
| `shutter` | Mapping with `fastest` and/or `slowest`. Use speed strings from the list below. The interval includes both endpoints. |
| `shutter_speeds` | List of supported strings ordered fastest to slowest. Excludes `shutter`. |
| `modes` | Subset of the supported exposure modes. First mode initializes the camera unless overridden. Task activation may change it. |
| `metering` | Choose `"spot"`, `"multi"` or both in a list. The first choice sets the initial method. Omitting the list preserves the profile default. |
| `initial` | Mapping of `mode`, `iso`, `shutter`, `focal_length_mm` and `aperture`. Each value must be inside the kit. ISO starts at the first permitted value by default. |

@levels

## On-camera flash

Flash starts off, with manual output selected. `ttl` controls whether TTL is available. A manual level is a fraction of full pulse energy.

@flash

Use a nonempty subset of levels in descending power order. Changing the list selects its first element unless `default_output_level` is supplied. The first permitted sync is the default unless overridden. Front sync places the pulse at shutter opening and rear sync places it at the end. [See rear sync](#manual-flash).

## Portable devices

Use `id` with 1–64 ASCII letters, digits, hyphens or underscores. The `type` is one of `area`, `point`, `spot`, `reflector` or `black_flag`. For emitters use a fixed number or an inclusive interval.

| Field | Devices | Limits and units |
| --- | --- | --- |
| `power_w` | Emitters | 1–200 W. Maps to `energy`. |
| `cct_k` | Emitters | 1000–40000 K. Maps to `color_temperature`. |
| `size_m` | Area and point lights | 0.01–2 m. Maps to `size`. Spot lights reject this field. |
| `size_m` | Reflector and flag | Fixed positive `[width, height]` in metres. Defaults to `[1, 1]`. |
| `surfaces` | Reflector | Subset of `white`, `silver`, `gold`. Defaults to all three. The first is the starting tint. |

On creation, finite emitters use 200 W, 5500 K and 0.25 m where applicable, each clipped to its allowed range when omitted. A schema can show the combined range across several lights. The chosen device still enforces its own limits.

## Example

```
from physbooth import Equipment, PhysBooth

kit = Equipment(
    camera={"iso": [100, 400, 800], "modes": ["A", "M"]},
    lens={"focal_length_mm": [35, 85]},
    flash=False,
    lights=[{"id": "key", "type": "area", "power_w": [1, 60]}],
)
with PhysBooth(actor="XBot", equipment=kit) as env:
    env.reset()
    print(env.planner.action_schemas()["zoom"])
```

## Validation

`Equipment.parse("portrait").inventory()` returns the device list. An unrestricted kit returns `None`. Device definitions are checked at construction. Camera and lens constraints are resolved against a profile when creating the session. Unknown keys, duplicate IDs and unsupported choices raise `ValueError`. A task without a compatible mode fails at activation.
