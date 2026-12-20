Define the camera body, lens, on-camera flash and portable devices available to a session. The [task](#ref-task) determines which controls the planner can use within these limits.

@signature

## Parameters

@params
camera | str or dict | Profile name or mapping of [camera restrictions](#ref-equipment/camera-settings). An omitted body inherits the session camera.
lens | str or dict | Choose a lens profile or give a mapping with optional `profile`, `focal_length_mm` and `aperture`. Each numerical restriction accepts a fixed number or an inclusive range inside the lens limits. A fixed focal length removes zoom. A fixed aperture removes aperture control and S mode.
filters | str or list | None by default. Choose `"all"` or a list containing any of `nd`, `black_mist` and `white_mist`. All start off. Inspect `env.capabilities["camera"]["filters"]` after reset.
flash | bool or dict | Inherit the body flash with `True` or `None`, disable it with `False`, or specify [flash limits](#ref-equipment/on-camera-flash). Availability alone does not fire it.
lights | list or tuple | [Portable device definitions](#ref-equipment/portable-devices). Each ID must be unique. The empty list provides no off-camera devices.
lighting | dict | Alternate form `{"devices": [...]}`. Supply either this mapping or `lights`, never both.

**Inventory matters.** `PhysBooth(equipment=None)` and `equipment="a3pose_original"` leave the portable inventory unrestricted. `PhysBooth(equipment=Equipment())` declares an empty inventory. A kit lists available devices. The planner must still deploy them.

## Camera profiles

@profiles

The session defaults to `sony_a7`. The table shows each body's default lens and initial metering method. Select a starting position separately with [initial viewport](#ref-session/initial_viewport).

All eight bodies support MULTI and SPOT. For example, `Equipment(camera={"body": "sony_a7", "metering": ["spot", "multi"]})` starts with a centered spot and also permits MULTI. After reset, `env.capabilities["camera"]["body"]` identifies the active body. Photographic observations report the same identifier in `obs.camera["profile"]`.

Sensor profiles cover the Sony A7, A6000 and RX100 VII (13.2 × 8.8 mm), Canon EOS R5 (36 × 24 mm) and R7 (22.3 × 14.8 mm), Fujifilm GFX100S II (43.8 × 32.9 mm), and iPhone 11 main camera. Each model approximates sensor response and uses the simulator's common ISP.

## Oracle controls

Use `Equipment(camera="oracle")` for an ideal body and lens. Select either independently for controlled comparisons. Both are synthetic profiles.

| Kit | Effect |
|---|---|
| `Equipment(camera="oracle", lens="prime_50_f14")` | The 36 × 24 mm detector preserves linear exposure and ISO gain without noise, saturation or ADC quantization. The real lens profile still shapes the image. |
| `Equipment(camera="sony_a7", lens="oracle")` | The real sensor model remains active. The ideal lens gives continuous 1–2000 mm zoom and f/0.1–128 with a circular aperture. |

The Oracle lens preserves perspective, focus and geometric defocus. It adds no PSF, diffraction, scatter or vignetting. Filters and motion remain available. The Oracle body accepts all interchangeable and virtual lenses. Every interchangeable body accepts the Oracle lens. Compact and phone optics remain integrated.

## Lens profiles

The `sony_a7` and `sony_a6000` bodies accept the E-mount and virtual profiles below. Select one at initialization with `Equipment(lens="prime_85_f14")`.

| Lens family | Profiles |
|---|---|
| Virtual zoom | `generic_zoom` (E-mount default) |
| Constant maximum aperture zooms | `ultrawide_16_35_f28`, `standard_24_70_f28`, `telephoto_70_200_f28` |
| Fixed focal length | `prime_24_f14`, `prime_35_f18`, `prime_50_f14`, `prime_85_f14`, `prime_135_f18` |
| Virtual close focus | `macro_100_f28` |

The `canon_r5` and `canon_r7` bodies accept the same two virtual profiles and these RF lenses. Both default to `rf_24_70_f28`. Cross-mount combinations raise `ValueError` at session construction.

| Profile | Focal length | Aperture | Blades |
|---|---|---|---|
| `rf_15_35_f28` | 15–35 mm | f/2.8–22 | 9 |
| `rf_24_70_f28` | 24–70 mm | f/2.8–22 | 9 |
| `rf_70_200_f28` | 70–200 mm | f/2.8–32 | 9 |
| `rf_28_70_f2` | 28–70 mm | f/2–22 | 9 |
| `rf_50_f12` | 50 mm | f/1.2–16 | 10 |
| `rf_85_f12` | 85 mm | f/1.2–16 | 9 |

Use `Equipment(camera="canon_r7", lens="rf_50_f12")` for the APS-C crop of the 50 mm prime. Its focal length stays at 50 mm. For the RF 24–70, the simulator interpolates the near focus limit from 0.21 m to 0.38 m as the lens zooms in.

The `fuji_gfx100s_ii` body accepts four G-mount primes. Use `Equipment(camera="fuji_gfx100s_ii", lens="gf_80_f17")` for an 80 mm portrait lens. The default is `gf_55_f17`. All four have fixed focal length, so zoom actions are unavailable. GFX also accepts the Oracle lens. E, RF, generic zoom, macro and phone lenses are excluded.

| Profile | Focal length | Aperture | Blades |
|---|---|---|---|
| `gf_23_f4` | 23 mm | f/4–32 | 9 |
| `gf_55_f17` | 55 mm | f/1.7–22 | 11 |
| `gf_80_f17` | 80 mm | f/1.7–22 | 9 |
| `gf_110_f2` | 110 mm | f/2–22 | 9 |

Lens profiles apply a near focus limit and optical vignetting automatically. Stopping down reduces corner falloff. APS-C captures the central region of the lens image circle. The macro profile models closer focusing without specifying a reproduction ratio.

For nineteen prime and zoom profiles, PhysBooth fits the core of the point spread function (PSF) to published sharpness measurements across the frame and aperture range. The `generic_zoom`, `macro_100_f28` and `phone_dual_zoom` profiles use a generic PSF core. PhysBooth models weak scatter separately for these three profiles and the nineteen calibrated lenses. The [Oracle lens](#ref-equipment/oracle-controls) preserves geometric defocus without adding a lens PSF or scatter. An optional diffusion filter can still spread light. See [imaging calibration](#ref-simulation/imaging-calibration) for the measurements and assumptions.

The RX100 VII compact has a built-in `rx100_9_72` lens. Choose `Equipment(camera="sony_rx100_vii")`. It starts at the widest allowed focal length. Zoom in physical millimetres from 9 to 72. The nominal 24–200 mm equivalent is read-only.

The maximum aperture changes in steps from f/2.8 at 9 mm to f/4.5 at 72 mm. The smallest aperture is f/11. Read `env.capabilities["camera"]["min_f_stop_by_focal_mm"]` for the lower f-number bound at each zoom breakpoint. Zooming preserves the current f-number when possible and raises it when required, including in composition-only tasks. Zooming back out does not reopen the lens. Explicit aperture requests outside the current interval fail. A zoom exposure uses one f-number valid for the entire sweep.

The `smartphone` equipment kit selects the `apple_iphone_11` body with its integrated `phone_dual_zoom` lens. The simulator approximates the two rear cameras with one sensor. Focal length and aperture vary continuously between the two endpoints. This model omits sensor switching, parallax and digital cropping.

Pass physical millimetres to `env.camera.zoom()` and `dolly_zoom`. The 0.5× end is 2.125 mm at f/2.4, 0.75× is 3.1875 mm at f/2.1 and 1× is 4.25 mm at f/1.8. The phone starts at the longest permitted focal length unless you set `camera.initial.focal_length_mm`. The read-only `equivalent_focal_length_mm` reports the nominal 13–26 mm equivalent range in capabilities and the current equivalent focal length in photographic observations.

With `aperture_coupled_to_zoom`, a composition task can zoom while independent aperture control stays disabled. Restrict the phone lens by focal length alone. A mode sets the shutter automatically. M mode holds the selected shutter as the aperture follows zoom. S mode and zoom during exposure are unavailable. Exposure-time rotation remains available.

A kit can supply both an ND and a diffusion filter. See [ND](#ref-camera-set-nd-filter) and [diffusion](#ref-camera-set-diffusion-filter) for the controls.

## Preset kits

Pass a kit name to `PhysBooth(equipment=...)`. The portrait fill is limited to 1–60 W and the bounce panel measures 1.2 × 1.2 m. Restrictions must fit the selected lens.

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
| `initial` | Mapping of `mode`, `iso`, `shutter`, `focal_length_mm`, `aperture` and `white_balance`. With the ISP enabled, set `white_balance` to `{"kelvin": 4500}` or `{"mode": "auto"}`. Default is manual 6500 K. Each value must be inside the kit. ISO starts at the first permitted value by default. |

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

For a new `set_light` ID, place the subject first and supply `distance`, `azimuth` and `elevation`. A missing placement field triggers `MISSING_LIGHT_PLACEMENT`. To change an existing light, pass its ID and only the fields to update.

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
