# Optional language staging

The core actor accepts a complete SMPL-X pose. A host can add natural language staging to produce the same pose from calibrated images. The planner makes one call per attempt and decides when to try again.

## Direct poses

Set `PHYSBOOTH_SMPLX_DATA` to the trusted, licensed SMPL-X Blender add-on data directory. The neutral rig uses `smplx_model_20230302.blend` and its shape-dependent joint regressor `smplx_betas_to_joints_neutral_300.json`. The built-in studio and mannequin still run without these files.

```python
from physbooth import PhysBooth, SMPLXPose, PoseCorrection

body = [(0., 0., 0.)] * 21
body[15] = (0., 0., -0.9)
body[16] = (0., 0.,  0.9)

with PhysBooth(actor="smplx", correction=PoseCorrection()) as env:
    env.reset()
    env.actor.set_pose(SMPLXPose(body_pose=body))
    photo = env.shoot()
```

The 55 rotations are the pelvis, 21 body joints, jaw, both eyes and 15 joints per hand. Use SMPL-X body order, flat-hand finger angles (index, middle, pinky, ring, thumb, three joints each), and axis-angle radians. The SMPLest-X adapter adds the relaxed-hand mean once. `global_orient` rotates the upright Blender rest pose in world space. `translation` is the world pelvis position in metres. Omitting it preserves the previous pelvis anchor before correction. Shape and expression each have ten coefficients. See [the data contract](../src/physbooth/pose.py).

The host enables anatomical, collision and contact correction independently. Contact uses an explicit support point or a local downward ray. For a seated body near a support, it uses vertices beneath the pelvis. Otherwise it grounds the lowest mesh point. This is approximate and does not guarantee balance, a seat match or collision-free clothing. Disable contact to preserve the supplied pelvis height. Legacy pose dictionaries retain their original per-rig semantics.

## Host configuration

Install host dependencies with `python -m pip install -e '.[staging]'`. For a native worker, follow the [lifting setup](../services/lifting/README.md) and run `bash scripts/setup_lifting.sh`. The SDK shares a local worker on demand. To use an existing service, including Docker or a remote host, supply `SMPLestX(endpoint="http://127.0.0.1:6007")` with the service URL. The SDK leaves that process running. Both modes require a trusted local `smplx_handposes.npz` in `PHYSBOOTH_SMPLX_DATA`.

```python
from physbooth import PhysBooth, PoseCorrection
from physbooth.staging import Staging, OpenAIProposal, SMPLestX

pipeline = Staging(
    proposal=OpenAIProposal(model="gpt-image-2.5-sunburst", quality="medium"),
    lifting=SMPLestX(device="cuda:0"),
    views=2,
)
with PhysBooth(
    scene="afterhours",
    actor="smplx",
    device="gpu",
    staging=pipeline,
    correction=PoseCorrection(anatomical=True, collision=True, contact=True),
) as host:
    agent = host.planner
    host.reset()
    result = agent.actor.stage("Sit on the bar stool and lean slightly forward.")
    preview = agent.observe()
```

The built-in OpenAI adapter reads `OPENAI_API_KEY` on the host. Calling `stage` with this provider can incur charges. It sends the instruction, actor-free scene views, optional support guide and the first proposal as a reference for later views to the OpenAI image edits endpoint. Each view gets one request with client retries disabled. A model must be available to the configured account. The lifting service receives generated images and camera calibrations. Provider-side charges and retained inputs survive a local rollback.

For a dressed character, import `Rokoko` from `physbooth` and set `actor="ariel_floral_pixie", retargeter=Rokoko()` on the host. This works with direct poses too. Install the add-on and its dependencies separately and set `PHYSBOOTH_ROKOKO_ADDON` to its directory if it is outside the default Linux Blender add-ons location. The adapter was tested with Blender 4.5.8 and Rokoko 1.4.3. It uses temporary rig copies, aligns the target pelvis and transfers 52 mapped body and finger rotations to a native Genesis 9 rig. The target keeps its authored shape and face. The corrected SMPL-X source remains hidden. Other target rigs need adapters.

## Execution and replay

- `stage(instruction, target_uv=None)` requires control of actor pose, placement, hands and gaze. `staging_only` and `joint` allow this. `pose_only` allows the narrower pose dictionary operations. The host checks permissions before calling a provider.
- UV coordinates start at the lower left. An explicit target identifies a visible upward support, such as the seat surface. It overrides lifted horizontal placement. Omit it for inferred placement.
- The worker renders one to three temporary views, starting with the current camera and optionally orbiting by +18 and −18 degrees. It restores a private scene copy before generation. The first proposal supplies articulation. Auxiliary detections support depth estimation. The service selects the largest detected person and can be ambiguous in crowds.
- To use local models, implement the [two provider protocols](../src/physbooth/staging.py). The proposal provider returns a Pillow image of the same size. The lifting provider returns one `SMPLXPose`. The SDK never composites proposal pixels into the photograph.
- A successful attempt commits one `set_pose` action. Internal reference renders are outside public capture counts. `StageResult` reports application and view count. Call `observe()` to inspect the result. Failed proposal or lifting attempts leave the actor unchanged. Blender rolls back failed pose applications. No automatic judge, selection loop or retry runs.
- Recording stores the canonical input and correction settings. Replay re-executes the local actor operation and needs the same rig data and any selected retargeter. It needs no staging provider, image API or lifting service. With `Recorder(..., diagnostics=True)`, the host can inspect instructions, per-view calibration, recovered pose or failure type under `diagnostics/staging/` after closing. Use `images="all"` as well to retain the source and proposal images. Keep these files private.
