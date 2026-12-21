# [![PhysBooth — A simulator for agentic photography](docs/media/cover.jpg)](https://physbooth.github.io/)

<p align="center">
  <a href="https://physbooth.github.io/"><strong>Website</strong></a> ·
  <a href="https://physbooth.github.io/quickstart/"><strong>Quick Start</strong></a> ·
  <a href="https://physbooth.github.io/docs/"><strong>Documentation</strong></a> ·
  <a href="https://pypi.org/project/physbooth/"><strong>PyPI</strong></a> ·
  <a href="https://huggingface.co/datasets/Ruixiang/PhysBooth"><strong>Hugging Face</strong></a> ·
  <a href="https://physbooth.github.io/scenes/"><strong>360° Viewer</strong></a> ·
  <a href="https://arxiv.org/abs/2605.30318"><strong>Paper</strong></a>
</p>

**PhysBooth is a physically based simulator for agentic photography.** A Python agent can direct a subject, move the camera, place lights and set exposure across 50 radiometrically calibrated 3D scenes. The viewfinder and light meter show the agent how each choice changes the shot.

## Freeze the wave, blur the train

The agent frames a farewell from a low angle and adds two lights. At **1/507 s**, even the train doors look still. The agent slows the shutter to **1/8 s** and lowers the ISO. The subject holds the pose as the train streaks past.

[![The agent poses the subject, moves to a low side view, adds two lights and adjusts exposure. Each step pairs an action with the resulting viewfinder image.](docs/media/agent-loop.jpg)](examples/subway.py)

```python
view = p.step(plan["light"])
if view.camera["shutter_seconds"] < 1/60:
    p.camera.set_mode("M")
    p.camera.set_iso(100)
    p.camera.set_aperture(2.2)
    p.camera.set_shutter_speed("1/8")

photo = p.shoot()
```

| Auto preview · 1/507 s · ISO 3200 | Final shot · 1/8 s · ISO 100 |
| :---: | :---: |
| ![The train doors and route sign are clearly visible behind the raised hand.](docs/media/subway-auto.jpg) | ![The hand stays sharp as the train windows turn into bands of light.](docs/media/subway-final.jpg) |

**[Reproduce the shot](docs/installation.md#subway-platform)** · [Python script](examples/subway.py) · [Camera and light settings](examples/subway.json)

## What happens while the shutter is open?

All three frames use **1/8 s, f/4 and ISO 100**. Zooming from 40 to 52 mm stretches the lights into trails and blurs the fingers. A rear-curtain flash catches the fingertips just before the shutter closes.

![Boutique Street with a fixed focal length, a zoom burst, and the same zoom burst with rear-curtain flash.](docs/media/zoom-flash.jpg)

## From scene light to a photograph

In Hong Kong, the road receives **29×** as much light as the covered sidewalk by day. At night the pattern reverses. The sidewalk receives nearly **5×** as much light as the road.

[![Hong Kong by day and night with illuminance in lux at four matching locations.](docs/media/illuminance.jpg)](https://physbooth.github.io/scenes/)

Camera and lens profiles span **five sensor formats**, from smartphone to medium format. Their calibration draws on measured sensor and lens performance.

[![Camera bodies and lenses above a scale comparison of smartphone, one-inch, APS-C, full-frame and medium-format sensors.](docs/media/camera-family.jpg)](docs/camera-simulation.md)

PhysBooth traces light through the scene with Cycles, models how the lens spreads light across the frame, then simulates Bayer sampling, sensor noise and image processing. The [Imaging Lab](https://physbooth.github.io/docs/#ref-simulation/imaging-calibration) isolates the effects on highlights, shadow detail and color.

![Matched crops with lens effects, sensor noise and image processing switched off and on independently. Expected green-channel sensor SNR on the grey sphere from light to shade is 21.3, 15.0 and 10.3 dB.](docs/media/imaging.jpg)

## Experiments from the same starting point

A checkpoint lets two policies start from the same pose, framing and light. A recording preserves the actions, images and camera readings behind each result.

| Research question | Example |
| --- | --- |
| How would a different framing change this portrait? | [Branch a session and restore a checkpoint](examples/branches.py) |
| What changes when the agent can only adjust lighting? | [Switch between task policies](examples/task_switch.py) |
| How does a prop change the subject’s grip? | [Compare a pose with and without an umbrella](examples/shot_preset.py) |
| Can a written direction become a 3D pose? | [Natural language staging with external models](examples/language_staging.py) |

[Task controls](docs/task-control.md) · [Recording and replay](docs/recording-replay.md) · [Staging](docs/staging.md)

## Explore the scenes

[![A selection from the 50-scene PhysBooth library. Open the interactive panorama viewer.](docs/media/featured.jpg)](https://physbooth.github.io/scenes/)

**[Explore in 360°](https://physbooth.github.io/scenes/)** · [Scene library on Hugging Face](https://huggingface.co/datasets/Ruixiang/PhysBooth) · [Scene catalog](docs/scene-catalog.md)

## Citation

[Before the Shutter](https://arxiv.org/abs/2605.30318) introduces PhysBooth for portrait photography planning.

```bibtex
@article{jiang2026before,
  title   = {Before the Shutter: Aesthetic and Actionable Portrait Photography Planning},
  author  = {Jiang, Ruixiang and Chen, Chang Wen},
  journal = {arXiv preprint arXiv:2605.30318},
  year    = {2026}
}
```

## Licenses

The Python SDK and shared settings use [Apache-2.0](LICENSES/Apache-2.0.txt). The Blender worker and backend use [GPL-3.0-or-later](LICENSES/GPL-3.0-or-later.txt). [License boundaries](LICENSE) · [Notices](NOTICE)

[Scene and preset licenses](https://huggingface.co/datasets/Ruixiang/PhysBooth/blob/main/LICENSE.md) apply separately. Third-party characters and model weights retain their own terms.
