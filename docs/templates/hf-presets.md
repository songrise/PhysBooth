---
pretty_name: PhysBooth
viewer: false
language:
  - en
tags:
  - 3d
  - blender
  - photography
  - simulation
---

# PhysBooth

This download adds **@SHOTS@ shot presets for @POSES@ scenes** to a local PhysBooth installation. It includes @PROPS@ props and @ANCHORS@ scene anchor files. Each shot selects a pose, an existing viewport and optional props. You can adjust the framing and exposure after setup.

Use [PhysBooth SDK](https://github.com/songrise/PhysBooth) **@SDK@**, Blender **4.5.8 LTS** and the corresponding **@SCENE_VERSION@** scene files. This preset overlay contains no SDK source, character files, scene geometry or model weights. You need the matching scene installed to look up its shots.

## Install the preset overlay

Install the SDK wheel in your Python environment. Set the asset root to the directory **containing** your existing `scenes/` folder. The command below installs the three preset directories alongside it. Use a clean copy if you have edited local presets. For a private repository, run `hf auth login` after installing the CLI and before downloading.

```bash
python -m pip install /path/to/physbooth-@SDK@-py3-none-any.whl huggingface_hub
export PHYSBOOTH_ASSETS="$HOME/PhysBooth-assets"
export PHYSBOOTH_BLENDER=/path/to/blender
python - <<'PYTHON'
import os
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id="Ruixiang/PhysBooth", repo_type="dataset",
    local_dir=os.environ["PHYSBOOTH_ASSETS"],
    allow_patterns=["props/*", "poses/*", "anchors/*", "SHA256SUMS.presets"],
)
PYTHON
(cd "$PHYSBOOTH_ASSETS" && sha256sum -c SHA256SUMS.presets)
```

Pin the dataset commit with `revision="<commit SHA>"` in `snapshot_download()` for reproducible installations.

## Install XBot locally

All listed shots use XBot. You can inspect shot metadata without the character. To render the shots, obtain your own authorized copy from [Adobe Mixamo](https://www.mixamo.com/).

1. Sign in, open **Characters**, search for **X Bot** and download the character as FBX with skin. No animation is needed.
2. Start an empty Blender file. Import the FBX at its default scale with animation disabled. Keep the original bone names, transforms and rig. The SDK expects one unparented Mixamo armature.
3. Pack any external resources and save the file locally as `$PHYSBOOTH_ASSETS/human/XBot.blend`. Create the `human` directory if needed. Renaming an FBX file will not convert it. Never upload that character file with the dataset.

Adobe's terms apply independently. In particular, the [Mixamo Additional Terms](https://wwwimages2.adobe.com/content/dam/cc/en/legal/servicetou/Mixamo-Addl-Terms-en_US-20210623.pdf) and [Adobe General Terms §17](https://www.adobe.com/legal/terms.html) restrict AI/ML uses, including testing. A personal download does not grant permission for those uses. Use an independently authorized character and compatible presets for any use outside those permissions.

## Check the installation

With `neon_convenience_store` installed, inspect the preset and check the local files. This example uses no model service.

```python
from physbooth import PhysBooth, SceneCatalog

catalog = SceneCatalog()
shot = catalog.shot_presets("neon_convenience_store")["rain_portrait"]
print(shot.initial_pose, shot.props)
with PhysBooth.from_preset(shot, task="composition_only") as session:
    session.validate()
    view = session.reset()
    view.image.save("rain_portrait.jpg", quality=94)
```

An empty preset list for a listed scene usually means the asset root lacks `poses/<scene>.json`. Each prop needs both its `.json` binding and its `.json.gz` mesh. Leave the mesh compressed. Environmental props also need the matching `anchors/<scene>.json`. A scene revision mismatch requires a matching preset release.

## Shot index

| Scene | Shot | Pose | Props |
|---|---|---|---|
@TABLE@

## Rights

The SDK software licenses do not cover these assets. No license to third-party characters or scenes is granted by this repository. Asset redistribution terms for this review snapshot are pending confirmation.
