# Camera and rendering

## Render quality

The host selects two independent Cycles presets. `reset()`, `observe()` and `step()` use `preview_preset="standard"`. Only `shoot()` uses `final_preset="high"`. Both accept all three choices.

| Preset | Default SPP limit | Internal width and height | Max bounces | Cycles time limit |
| --- | ---: | --- | ---: | --- |
| `draft` | 8 preview, 32 final | 100% | Scene settings | 10 s |
| `standard` | 64 | 80%, then bilinear upscale | 12 | 30 s |
| `high` | 256 | 100% | 18 | 60 s |

All presets return the requested output dimensions and honor the host device. The Cycles limits apply to rendering, so early termination can reduce actual samples and a full capture can take longer. The `draft` preset changes only the sample budget and the Cycles time limit.

```python
# Keep the default standard and high settings, lowering only the preview SPP limit.
with PhysBooth(device="gpu", width=1152, samples=48) as env:
    preview = env.reset()
    photo = env.shoot()
```

Set `samples` and `final_samples` independently (1–4096). Omitting either uses its preset limit. These four options also work in experiment JSON or YAML. Recordings store both preset names and resolved sample limits. Replay requires both preset names and rejects unknown presets.

## Viewing camera status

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

Choose `sony_a7` (default), `sony_a6000`, `canon_r5`, `canon_r7`, `fuji_gfx100s_ii`, `sony_rx100_vii`, `apple_iphone_11` or `oracle`.
All support MULTI and SPOT. The two Canon bodies, GFX, RX100 VII, Oracle and `sony_a7` start with
MULTI. The other two start with SPOT. Pass a `metering` list to choose the initial method first
and limit the available methods. After reset, inspect
`env.capabilities["camera"]["body"]` for the active body.

For controlled comparisons, select the ideal body and lens independently.

```python
Equipment(camera="oracle")                          # Both ideal
Equipment(camera="sony_a7", lens="oracle")          # Realistic sensor, ideal lens
Equipment(camera="oracle", lens="prime_50_f14")     # Ideal sensor, modeled lens
```

The 36 × 24 mm Oracle body preserves linear exposure and ISO gain without
shot noise, read noise, charge saturation or ADC quantization. The default
ISP still samples Bayer data and maps it for display. The Oracle lens
supports continuous 1–2000 mm and f/0.1–128 with a circular pupil. It
retains perspective and geometric depth of field while omitting lens
blur, diffraction, falloff and scatter. Filters and camera motion remain
independent. Integrated phone and compact lenses stay paired to their bodies.

Choose a compatible lens at session creation. The Sony-inspired interchangeable-lens bodies
(`sony_a7` and `sony_a6000`) default to the virtual `generic_zoom` (10–200 mm,
f/1.4–22) and support these E-mount profiles

- Zooms — `ultrawide_16_35_f28`, `standard_24_70_f28`, `telephoto_70_200_f28`
- Primes — `prime_24_f14`, `prime_35_f18`, `prime_50_f14`, `prime_85_f14`, `prime_135_f18`

The EOS R5 and R7 profiles default to `rf_24_70_f28`. Both accept all six RF
profiles. For example, `Equipment(camera="canon_r5", lens="rf_50_f12")`
selects a full-frame camera with a 50 mm f/1.2 prime. Changing the body to
`canon_r7` crops the field of view while retaining the physical focal length.

| RF zooms | RF primes |
|---|---|
| `rf_15_35_f28`, `rf_24_70_f28`, `rf_70_200_f28`, `rf_28_70_f2` | `rf_50_f12`, `rf_85_f12` |

For the Sony RX100 VII compact use `Equipment(camera="sony_rx100_vii")`.
Its integrated `rx100_9_72` zoom starts at 9 mm. Use `env.camera.zoom(72)`
for the telephoto end. The nominal 24–200 mm equivalent range is read-only.
The fastest available aperture changes from f/2.8 to f/4.5. Stop down
to f/4.5 or narrower for a sweep across the full zoom range.

For medium format use `Equipment(camera="fuji_gfx100s_ii", lens="gf_80_f17")`.
The GFX100S II profile accepts four GF primes, `gf_23_f4`, `gf_55_f17`
(default), `gf_80_f17` and `gf_110_f2`. It uses a 43.8 × 32.9 mm sensor,
16-bit readout and the same ISO controls as the other bodies. The selected
scene keeps its output aspect ratio. Focal lengths remain physical millimetres.

Real lens mounts must match. The virtual `generic_zoom` and
`macro_100_f28` support E, RF and Oracle bodies. Oracle accepts all
interchangeable lenses and its lens fits every interchangeable body. All bodies use the shared simulation
ISP. Canon sensor profiles use [ISO 100 noise and capacity estimates](https://www.photonstophotos.net/Charts/RN_e.htm#Canon%20EOS%20R5_14,Canon%20EOS%20R7_14).
The simulator approximates gain at higher ISO settings and omits brand-specific color processing.

The `smartphone` equipment kit selects the `apple_iphone_11` body and its
integrated `phone_dual_zoom` lens. A mapping such as
`lens={"profile": "standard_24_70_f28", "focal_length_mm": [35, 50]}`
restricts a lens further. Focal lengths are actual millimetres.

For `Equipment(camera="apple_iphone_11")`, use `env.camera.zoom(2.125)` for 0.5×,
`env.camera.zoom(3.1875)` for 0.75× or `env.camera.zoom(4.25)` for 1× (default).
The phone approximates both cameras with one sensor and a continuous zoom.
The aperture follows the focal length from f/2.4 to f/1.8. The 13–26 mm
equivalent range is read-only.

```python
from physbooth import Equipment, PhysBooth

kit = Equipment(camera={"body": "sony_a7", "metering": ["multi", "spot"]},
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
The [lens manifest and sources](../src/physbooth/_lens_shading.py) give corner
losses in EV for each lens at its native focal lengths and apertures. Nineteen
profiles use published measurements or derived corner losses as proxies. The generic zoom and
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

The RX100 VII, eight Sony FE, six Canon RF and four Fujinon GF profiles use a spatially varying point spread function
(SV-PSF). The [calibration tables and sources](../src/physbooth/_lens_psf.py)
give published MTF50 measurements for the center and outer field. The RX100 VII and GF 55 mm
use Imatest charts as sharpness proxies. The GF chart uses reduced resolution. We fit
an isotropic Gaussian core after approximately removing the test camera's
pixel aperture. We interpolate residual variance over log f-number, focal
length and image radius, then include diffraction at 550 nm once. Missing
or physically inconsistent samples use neighboring valid anchors, with
constant residual variance beyond the measured range. APS-C uses the
central part of the full-frame image circle.

MTF50 constrains sharpness but cannot recover a full 2D kernel, coma or
color fringing. The generic zoom, 100 mm macro and phone retain the
spatially invariant core estimate.

Lateral chromatic aberration shifts red and blue radially relative to green
before shading and sensor sampling. The Sony FE 24–70 mm F2.8 GM II uses
[Lensfun poly3 data](https://github.com/lensfun/lensfun/blob/master/data/db/mil-sony.xml)
(`optics.tca_source = "calibrated"`). Other non-ideal lenses borrow this
profile (`"estimated"`). The simulation interpolates coefficients by
full-frame equivalent focal length for the lens design format, holding
the 24 and 70 mm endpoints outside that range. A crop body samples a
smaller part of the same image circle. The Oracle lens bypasses both
lateral color and lens scatter (`"ideal"`).

Each non-ideal lens distributes its existing illustrative scatter fraction
across three blur scales. The weights are 55%, 30% and 15% at standard
deviations of 0.15%, 0.75% and 2.5% of frame width, respectively. These
weights are shared estimates. Mist adds a separate normalized scatter
kernel at 1/8, 1/4, 1/2 or 1 strength.
White mist spreads more light into distant shadows than black mist.

Cycles handles geometric defocus. The PSF acts on scene-linear light before
clipping, sensor noise and Bayer sampling, including with the sensor or ISP
disabled. Its pixel scale follows the internal render grid, so differences
can be subtle in low-resolution previews. No planner setting is required.

ND transmits `2**(-stops)` of ambient and flash light for 1–10 whole stops.
Both filters affect spot, multi and TTL metering. Unlocked automatic exposure
can compensate within the lens and shutter limits. AE lock retains the stored
meter reference. Removing filters restores the bare lens PSF.
