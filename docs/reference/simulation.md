Choose how PhysBooth converts light into an image. Pass this configuration to [PhysBooth](#ref-session/simulation) before reset. It stays fixed across captures, task changes and checkpoint restores.

@signature

## Parameters

@params
sensor | bool | Enable simulated sensor readout. When disabled, the camera applies exposure without sensor readout, sensor noise or Bayer processing.
noise | bool or None | Add shot noise and read noise. `None` follows `sensor`. Turning it off leaves any noise from finite Cycles sampling.
isp | bool or None | Enable Bayer sampling, RGB reconstruction and profile-specific image processing. `None` follows `sensor`. Turning it off keeps the sensor active when `sensor=True`. It also removes [white balance](#ref-camera-set-white-balance) from the available actions. An initial white balance with the ISP disabled raises `ValueError`.
handheld_blur | bool | Simulate camera shake over the shutter interval. Disable for a steady viewpoint. Deliberate exposure motion has separate [camera controls](#sdk-camera).
motion_blur | bool | Integrate animated scene motion during the exposure. A moving car can leave a trail while a stationary sign stays sharp. [Compare shutter speeds](#manual-exposure).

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
    with PhysBooth(actor="XBot", width=480, seed=42, simulation=sim,
                   preview_preset="draft", final_preset="draft") as env:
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
