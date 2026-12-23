Choose how PhysBooth converts light into an image. Pass this configuration to [PhysBooth](#ref-session/simulation) before reset. It stays fixed across captures, task changes and checkpoint restores.

@signature

## Parameters

@params
sensor | bool | Enable simulated sensor readout. When disabled, the camera applies exposure without sensor readout, sensor noise or Bayer processing.
noise | bool or None | Add shot noise and read noise. `None` follows `sensor`. Turning it off leaves any noise from finite Cycles sampling.
isp | bool or None | Enable Bayer sampling, RGB reconstruction and profile-specific image processing. `None` follows `sensor`. Turning it off keeps the sensor active when `sensor=True`. It also removes [white balance](#ref-camera-set-white-balance) from the available actions. An initial white balance with the ISP disabled raises `ValueError`.
handheld_blur | bool | Simulate camera shake over the shutter interval. Disable for a steady viewpoint. Deliberate exposure motion has separate [camera controls](#sdk-camera).
motion_blur | bool | Integrate animated scene motion during the exposure. A moving car can leave a trail while a stationary sign stays sharp. [Compare shutter speeds](#manual-exposure).

## Oracle readout

With the [Oracle body](#ref-equipment/oracle-controls), `env.simulation.noise` is always false. The detector retains shutter, aperture and ISO gain without a full well or ADC. Its linear output can exceed display white. The default ISP uses RGGB sampling, zero sensor variance, white balance and the `sony_a7` display curve. With `isp=False`, exposed RGB goes directly to the bounded display. A saved photograph can still clip. Motion and finite render sampling can still reduce image quality.

## Imaging calibration

**Lens.** Nineteen [lens profiles](#ref-equipment/lens-profiles) use sharpness and corner falloff measurements from real lenses. For example, the 50 mm f/1.4 profile uses [LensTip resolution tests](https://www.lenstip.com/645.4-Lens_review-Sony_FE_50_mm_f_1.4_GM_Image_resolution.html) to fit blur across the frame. Its [measured corner loss](https://www.lenstip.com/645.8-Lens_review-__Vignetting.html) drops from 2.89 EV at f/1.4 to 0.72 EV at f/8. The simulator interpolates between measurements and models light scatter separately.

The [RX100 VII](https://www.sony.com/electronics/support/compact-cameras-dsc-rx-series/dsc-rx100m7/specifications) uses [Photo Review Imatest results](https://www.photoreview.com.au/reviews/compact-fixed-lens-cameras/sony-cyber-shot-rx100-vii-dscrx100m7/) at five focal lengths as a sharpness proxy. Its radial falloff uses the [shared Lensfun VI/VII profile](https://github.com/lensfun/lensfun/blob/master/data/db/compact-sony.xml) at the uncropped RAW corner. Distortion correction is omitted. Intermediate aperture limits approximate [RX100 VI measurements](https://www.cameralabs.com/sony-rx100-vi-review/). Near focus interpolates between the lens-front distances of 8 cm and 1 m. The simulation uses a round pupil and the common ISP.

For Canon RF, the fit uses OpticalLimits full-frame measurements at four field positions. The simulator accounts for the test sensor's sampling pitch separately from the selected body. The [28–70 mm f/2](https://opticallimits.com/canon/canon-rf/canon-rf-28-70mm-f-2-usm-l/) uses the 45 MP chart. The other five profiles use 30 MP charts. An APS-C body samples the central part of the same image circle.

Fujinon GF uses the medium-format image circle. The [23 mm](https://blog.kasson.com/the-last-word/off-axis-testing-of-the-fuji-23-4-gf-on-the-gfx-100s/), [80 mm](https://blog.kasson.com/gfx-50s/off-axis-testing-of-the-fuji-80-gf-on-the-gfx-100s-2/) and [110 mm](https://blog.kasson.com/gfx-50s/off-axis-testing-of-the-fuji-110-2-gf-on-the-gfx-100s/) fits combine two edge orientations from raw MTF50 tests. The [55 mm](https://www.photoreview.com.au/reviews/medium_format/fujinon-gf-55mm-f-1-7-r-wr-lens/) uses a downsampled Imatest chart as a proxy. The fit excludes measurements beyond the sampling limit. The 23 mm and 110 mm use corner losses derived from [Lensfun](https://github.com/lensfun/lensfun/blob/master/data/db/mil-fujifilm.xml). The [55 mm](https://www.ephotozine.com/article/fujifilm-fujinon-gf-55mm-f-1-7-r-wr-lens-review-36814) and [80 mm](https://www.ephotozine.com/article/fujifilm-fujinon-gf-80mm-f-1-7-r-wr-lens-review-35460/performance) use reported falloff that may include correction.

**Color fringing.** Look for red and blue fringes along high-contrast edges near the corners. PhysBooth shifts the red and blue channels radially relative to green before lens shading and sensor sampling. The Sony FE 24–70 mm f/2.8 GM II uses a calibrated profile. Other non-ideal lenses use that profile as an estimate at the equivalent focal length.

**Light scatter.** A bright point spreads a small fraction of its light across three scales. Of that scattered light, 55% stays in the narrowest halo, 30% in the middle and 15% in the widest. These weights are estimates shared across lenses. The [Oracle lens](#ref-equipment/oracle-controls) bypasses both scatter and color fringing.

**Sensor.** The Sony-inspired full-frame and APS-C profiles use ISO 100 photon transfer measurements for the Sony A7 and [Sony A6000](https://www.photonstophotos.net/Charts/PTC.htm#Sony%20ILCE-6000). Their modeled read noise is 4.70 and 7.25 electrons respectively. Canon R5 and R7 profiles use [Photons to Photos](https://www.photonstophotos.net/Charts/RN_e.htm#Canon%20EOS%20R5_14,Canon%20EOS%20R7_14) 14-bit ISO 100 input-referred read noise (4.14 and 3.97 electrons) and estimated full-well capacities (49,605 and 25,499 electrons). Both use a nominal 2048 DN pedestal and the common ISP. The [GFX100S II](https://www.fujifilm-x.com/global/products/cameras/gfx100s-ii/specifications/) profile uses the [16-bit ISO 100 series](https://www.photonstophotos.net/Charts/RN_e.htm#FujiFilm%20GFX%20100S%20II_16) with 3.46 electrons read noise, estimated 41,871 electrons full well and an assumed 4096 DN pedestal. It retains the common ISO range, render grid and ISP, including the selected scene aspect ratio. Film simulations are omitted. The RX100 VII uses [14-bit ISO 100 data](https://www.photonstophotos.net/Charts/RN_e.htm#Sony%20DSC-RX100M7_14) with 3.12 electrons of read noise, an estimated 12,338 electrons of full well capacity and an assumed 512 DN pedestal. The phone profile uses [iPhone 11 RAW measurements](https://doi.org/10.1117/1.JBO.28.8.086003) at ISO 400. The simulator approximates the response at other ISO settings.

**Image signal processor.** The shared single-frame ISP corrects 80% of the modeled corner loss in EV, reconstructs RGB from Bayer samples with [Malvar–He–Cutler demosaicing](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/Demosaicing_ICASSP04.pdf) and reduces noise using the sensor model. White balance, color processing and denoising use simulator settings. The profiles do not reproduce a particular manufacturer's JPEG processing.

**Homepage comparison.** [Compare the calibration target](?comparison=optics#comparison) at 50 mm, f/1.4, 1/4000 s and ISO 1600. Both views use the same linear Cycles render and crop. Blender Native uses Blender’s AgX view transform with equivalent exposure. Full pipeline uses the PhysBooth lens, sensor and ISP. The comparison includes differences in tone mapping.

## Visual comparison

<div class="sim-plates">
<figure><img loading="lazy" width="480" height="320" src="assets/reference/full.jpg" alt="XBot under the studio key light with visible grain on the wall."><figcaption>Full simulation</figcaption></figure>
<figure><img loading="lazy" width="480" height="320" src="assets/reference/no-noise.jpg" alt="The wall is smoother without sensor noise."><figcaption>Noise off</figcaption></figure>
<figure><img loading="lazy" width="480" height="320" src="assets/reference/no-isp.jpg" alt="The same view with noise enabled and the ISP bypassed."><figcaption>ISP off</figcaption></figure>
</div>

XBot in the studio at 150 mm, f/4, 1/500 s and ISO 6400. Compare the grain on the grey wall and the transition along the shoulder. The third capture restores noise and bypasses the ISP. All three keep the sensor enabled.

## Dependencies

Omitted `noise` and `isp` resolve to the sensor setting. The table shows explicit values. A conflicting combination raises `ValueError` during construction.

@combinations

```
from physbooth import SimulationConfig

sim = SimulationConfig(sensor=False)
print(sim.noise, sim.isp)  # False False
```

## Reproduce the comparison

Use the [XBot asset setup](#docs). Each pass creates a new session with the same seed and manual exposure.

```
from physbooth import PhysBooth, SimulationConfig

for name, noise, isp in [
    ("full", True, True),
    ("no-noise", False, True),
    ("no-isp", True, False),
]:
    sim = SimulationConfig(noise=noise, isp=isp, handheld_blur=False)
    with PhysBooth(actor="XBot", width=480, seed=42, simulation=sim) as env:
        env.reset()
        env.actor.set_pose({"yaw_deg": 25})
        cam = env.camera
        cam.zoom(150)
        cam.look_at("head", (0.44, 0.65))
        cam.set_mode("M")
        cam.set_aperture(4)
        cam.set_iso(6400)
        cam.set_shutter_speed("1/500")
        env.lighting.set_light("key", distance=1.8, azimuth=45,
                               elevation=30, energy=35)
        env.shoot().image.save(name + ".jpg")
```

## Configuration conflicts

`PhysBooth` also accepts `handheld_blur` and `motion_blur` directly. An explicit value must agree with the corresponding simulation field. A `SimulationConfig` instance carries all defaults, while a dictionary can omit fields. Unknown dictionary keys and non-boolean switches raise `ValueError`.
