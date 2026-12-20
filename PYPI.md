# PhysBooth

PhysBooth is a Python simulation environment for photography agents. Stage a subject, move the camera, set up lights and take a photograph. Each session runs Blender in the background and returns viewfinder images, camera readings and action results.

[Website](https://physbooth.github.io/) · [Quick start](https://physbooth.github.io/quickstart/) · [Python reference](https://physbooth.github.io/docs/) · [Explore scenes](https://physbooth.github.io/scenes/)

## Take a first photograph

Use Linux x86-64 and Python 3.10 or later. The built-in studio and mannequin work without a Hugging Face account, character downloads or API keys.

```sh
python -m pip install physbooth
python -m physbooth setup blender
```

Setup looks for a compatible Blender 4.5 LTS installation. If needed, it downloads and verifies Blender 4.5.8. Allow about 2.5 GB of free space for installation.

```python
from physbooth import PhysBooth

with PhysBooth() as studio:
    studio.reset()
    studio.actor.set_pose({"yaw_deg": -15})
    studio.shoot().image.save("portrait.jpg", quality=95)
```

## Install starter scenes and characters

For the Subway Platform example, install the Hugging Face extra. You need access to the [scene library](https://huggingface.co/datasets/Ruixiang/PhysBooth). For restricted access, sign in with an authorized account before running setup.

```sh
python -m pip install 'physbooth[hf]'
python -m physbooth setup
```

Setup installs the starter scenes, checks Blender and guides you through converting your own authorized XBot and YBot downloads from [Adobe Mixamo](https://www.mixamo.com/). Character files and scene models are distributed separately from the wheel.

## Licensing

The host SDK and shared settings use Apache-2.0. The Blender worker and backend use GPL-3.0-or-later. The wheel includes both licenses and the file boundaries in LICENSE. Scene and character assets have separate terms.
