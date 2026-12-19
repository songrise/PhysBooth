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

### Visual support fitting

Both entry points accept the same optional hint. Without a hint the simulator uses the lifted pose and local surfaces. The language provider does not need to classify the pose.

```python
env.actor.set_pose(pose, support="auto")
# With a configured Staging provider
env.actor.stage("Sit on the edge of the bench.", target_uv=(0.48, 0.36), support="seated")
```

| `support` | Behaviour |
| --- | --- |
| `auto` | Consider a seat when one thigh is within 35° of horizontal and the same knee bends over 45°. If the seat search fails, try standing placement only when the same surface height is present under both ankles and grounding needs at most 30 cm of vertical travel. |
| `standing` | Ground the lowest evaluated body point on the selected or locally detected surface. |
| `seated` | Try the seat directly. Without a credible patch, retain the input height and report `support_not_found`. Capture remains available. |
| `none` | Keep the supplied pelvis height and skip active fitting. |

The hint belongs to the canonical `set_pose` action under `params.pose.support`. It requires `params.pose.smplx` and full actor permissions. Local joint dictionaries and legacy callbacks retain their old behaviour. The host can disable all active contact fitting with `PoseCorrection(contact=False)`. Anatomical and collision corrections remain independent. An explicit `target_uv` sets the starting horizontal position and must resolve to a visible upward surface. The seat search then considers surfaces within 4 cm of the selected height. An invalid marker fails the action.

The seat search scores whole-body translations on a 2.5 cm horizontal grid within a 20 cm radius. Vertical travel is limited to 30 cm in either direction. It samples up to twelve separated skin vertices per side beneath the pelvis, using pelvis and hip skin weights. A single upward surface must cover at least 16 samples, including at least six per side. Clearance probes check for intervening upholstery, chair backs and obstacles near the shins and torso. The score favours short translations and good coverage. Only the winning translation moves the actor. This step preserves the supplied joint rotations.

With the pelvis fixed, a two-bone leg adjustment tries to close sole gaps or shallow intersections of at most 5 cm. It preserves the knee bend direction and limits added hip, knee and ankle rotation to 5°, 10° and 12°. Crossed legs and clearly hanging feet skip this step. A candidate is discarded if it exceeds these bounds, loses seat contact, misses the foot surface or worsens a detected hard collision. The contact target is 2 mm. Conflicts can leave visible gaps or intersections.

The goal is visual contact. This procedure does not evaluate equilibrium, select furniture, simulate cloth or adjust for the thickness of retargeted shoes. Check the rendered character separately.

The host event log includes `contacts` for canonical poses, with the requested and resolved modes, status, vertical correction and per-foot decisions for seated poses. Successful seat fits include the world XYZ translation after any UV placement (`seat_translation_mm`), the supported sample count (`samples`) and `coverage` (left and right supported counts and total samples tested). Positive gaps mean clearance, negative gaps mean penetration and null indicates no reliable reading. Measurements refer to the SMPL-X source before retargeting. Planner receipts and `StageResult` exclude these details. Live execution and replay use the same contact algorithm. The recorder stores `support_version=3` for validation.

### Planted feet during collision correction

Only the SMPL-X `left_foot` and `right_foot` bones can receive support protection. Before solving, the worker checks each foot independently against upward-facing geometry. It uses the lowest evaluated skin vertex with at least 50% combined foot and ankle weight on that side. Contact requires a gap of at most 1 mm. A planted foot can stay inside the clearance margin of its own supporting surface. Hard intersections and other obstacles still participate in collision detection. Seated pelvis placement continues to use the separate seat fit.

After correcting a leg, the worker rechecks the sole. It can use up to 12 degrees of remaining ankle adjustment to regain contact. If this fails, it restores that leg and logs any residual hard collision. The solver records `support_preserved` and `support_rollback` internally. This check protects existing contacts on the SMPL-X source. It cannot guarantee contact for the shoes of a retargeted character or resolve arbitrary initial mesh penetrations.

Run the no-render checks from the repository root with `PHYSBOOTH_SMPLX_DATA` set.

```bash
"$PHYSBOOTH_BLENDER" --background --factory-startup -Y --python-exit-code 1 --python tests/blender_foot_support.py
```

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
    scene="afterhours_bar",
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

For a target character, import `Rokoko` from `physbooth` and set `actor="ariel_floral_pixie", retargeter=Rokoko()` on the host. Substitute `"XBot"` or `"YBot"` for the supplied Mixamo rigs. This works with direct poses too. Install the add-on and its dependencies separately and set `PHYSBOOTH_ROKOKO_ADDON` to its directory if it is outside the default Linux Blender add-ons location. The adapter was tested with Blender 4.5.8 and Rokoko 1.4.3. It uses temporary rig copies, aligns the target pelvis and transfers 52 mapped body and finger rotations to a native Genesis 9 or Mixamo rig. The target keeps its authored shape and face. The corrected SMPL-X source remains hidden.

Mixamo support targets the XBot and YBot Blender files with the complete `mixamorig:` body and finger mapping. The worker disconnects their animation on the private armature and accounts for the imported axis and unit scale during transfer. A fitted standing pose receives a final vertical correction on the visible Bot to account for leg length. Its signed shift appears in the contact diagnostics as `retarget_offset_mm`. Seated, unsupported and contact-disabled poses keep pelvis alignment. PhysBooth gives the stock YBot shell a light blue finish and the joints a darker blue tint with XBot’s metallic and roughness settings on the session copy. The Bots have no eye-gaze control. Other Mixamo exports may need a different mapping or import transforms.

## First placement

The default `initial_placement="deferred"` keeps the rig hidden from rendering and scene rays until the first successful placement. The first freely lifted pose uses its recovered pelvis translation directly. With no explicit target or previous subject, auxiliary proposal views orbit a virtual point 3 m ahead of the camera. This pivot never sets the subject location. An explicit marker takes priority for the view pivot and horizontal placement.

A local pose without a marker or translation uses the standing fallback on first use. For tasks where placement is fixed, set `initial_placement="standing"` or supply an initial pose through host `initial_state`. Checkpoints and replay preserve which side of the first placement the session is on.

## Execution and replay

- `stage(instruction, target_uv=None)` requires control of actor pose, placement, hands and gaze. `staging_only` and `joint` allow this. `pose_only` allows the narrower pose dictionary operations. The host checks permissions before calling a provider.
- UV coordinates start at the lower left. An explicit target identifies a visible upward support, such as the seat surface. It overrides lifted horizontal placement. Omit it for inferred placement.
- The worker renders one to three temporary views, starting with the current camera and optionally orbiting by +18 and −18 degrees. It restores a private scene copy before generation. The first proposal supplies articulation. Auxiliary detections support depth estimation. The service selects the largest detected person and can be ambiguous in crowds.
- To use local models, implement the [two provider protocols](../src/physbooth/staging.py). The proposal provider returns a Pillow image of the same size. The lifting provider returns one `SMPLXPose`. The SDK never composites proposal pixels into the photograph.
- A successful attempt commits one `set_pose` action. Internal reference renders are outside public capture counts. `StageResult` reports application and view count. Call `observe()` to inspect the result. Failed proposal or lifting attempts leave the actor unchanged. Blender rolls back failed pose applications. No automatic judge, selection loop or retry runs.
- Recording stores the canonical input and correction settings. Replay re-executes the local actor operation and needs the same rig data and any selected retargeter. It needs no staging provider, image API or lifting service. With `Recorder(..., diagnostics=True)`, the host can inspect instructions, per-view calibration, recovered pose or failure type under `diagnostics/staging/` after closing. Use `images="all"` as well to retain the source and proposal images. Keep these files private.

## Staging logs and profiling (0.2.1)

Attach listeners before reset. The recording directory belongs to the host.

```python
from physbooth import Profiler, Recorder

profiler = host.attach(Profiler())
rec = host.attach(Recorder("runs/staging", profiling=True))
host.reset()
# Run the configured planner or call host.actor.stage(...) here.
print(profiler.summary["lifting_cuda"])
# After host.close(), read rec.path / "summary.json".
```

Each authorized, validated call emits `staging.started` followed by `staging.completed` or `staging.failed` in `events.jsonl`. Match them by session ID and `seq`. For success, `apply_seq` identifies the nested pose action. Only that action changes the state and is replayed. A failed provider preflight or proposal consumes no step. A failed Blender action retains its own rollback record. The session error count counts that failure once. The staging summary reports attempts, failed attempts and cumulative elapsed milliseconds.

The event includes the providers, number of requested views, managed or external mode for SMPLest-X and, when available, cold start flag, HTTP status and lifting request ID. Use that ID to correlate the worker log. Failure fields report the phase and exception class. Provider exception text, service URLs, images and instructions are excluded from these stage events. Enabling diagnostics saves private instructions and pose evidence separately.

A profiled attempt generates one row in `profiling.jsonl`, including failed attempts. Its `actor.stage` span covers preflight through pose application. The nested apply event still has a wall duration. Its profiling costs are already included in the stage row. Sum exclusive times only.

| Span | What is measured |
| --- | --- |
| `lifting.preflight`, `lifting.startup` | Readiness checks, with a nested native launch on first use |
| `staging.render_views` | Preparing, rendering and restoring calibrated views in Blender |
| `proposal.generate`, `proposal.view_0` etc. | All proposal generation calls and each individual view |
| `lifting.request` | End-to-end lifting provider call |
| `lifting.encode`, `lifting.decode` | PNG and calibration encoding, response unpacking and world pose conversion |
| `lifting.queue`, `lifting.detection`, `lifting.inference`, `lifting.multiview` | Worker lock wait, detector, pose inference and depth correction. Each timing is a batch total across views |
| `staging.apply`, `actor.realize` | Pose transaction and canonical pose execution |
| `actor.anatomical_correction`, `actor.support_contact`, `actor.collision_resolution`, `actor.retargeting` | Configured steps of pose execution |
| `actor.support_inference`, `actor.seat_fit`, `actor.leg_ik`, `actor.contact_verify` | Automatic classification, local seat placement, optional leg adjustment and final verification. Leg fitting shares collision geometry when collision correction is enabled. |

The lifting worker returns optional measurements. Its per-request `lifting.cuda` object gives PyTorch allocated and reserved memory at batch start and peak in MiB, including the resident models. The interval starts after acquiring the inference lock and ends after processing the last image. Model startup, Blender, other processes, driver allocations and allocations outside PyTorch are excluded. Reserved memory includes the allocator cache. Never add it to allocated memory. The session aggregate `profiling.lifting_cuda` reports the maximum of each peak across requests, or null if unavailable.

For multiple views, `lifting.mean_ray_error_m` is the mean perpendicular distance in metres from the triangulated pelvis to the calibrated viewing rays. This measures consistency across views. It does not establish ground-truth accuracy. Single views omit this value. Older and custom providers can omit all internal metrics. The SDK still records their wall time.

## Live validation

Run [the standalone example](../examples/language_staging.py) from the checkout with the SDK staging extra installed. Complete the service and actor setup above and set `OPENAI_API_KEY` in the launching shell. Use a fresh output directory. The example uses the built-in Studio and a fixed camera. It exposes only staging controls to the planner.

```sh
python examples/language_staging.py runs/wave --live --actor ariel_floral_pixie
```

Omit `--actor` for the canonical SMPL-X rig. The Genesis 9 example needs the named local asset and Rokoko. Use `--endpoint` to select a trusted external lifting worker or `--device cpu` to render on CPU. The bundled lifting worker still requires CUDA. Use `--intent` for a different mood within the standing, one-hand-raised studio exercise.

The explicit `--live` flag authorizes one OpenAI Responses request with `gpt-6.2-sol` and medium reasoning, followed by two image edits with `gpt-image-2.5-flare` at medium quality. Charges may apply. The external planner receives the intent and a short posing brief. The image model receives the posing instruction, synthetic actor-free studio views, support guides and the first generated pose as an identity reference for the second view. No API keys or model credentials are part of a recording. Treat the recording, images and model request IDs as private. The script prewarms lifting before the language request. The measured stage time excludes this startup and the language request. It never retries failed paid requests automatically.

- `brief.json` records the input intent, instruction, model, reasoning effort, usage and timing.
- `source/` holds the normal recording. The example verifies two camera calibrations, image dimensions, the lifting response, one committed SMPL-X action, the selected retargeting path and a final capture.
- `comparison.jpg` shows the two views alongside their proposals and the initial and final actors. Check the auxiliary background and body orientation visually. A low pelvis ray error alone cannot establish correct viewpoint or hand pose. Genesis 9 retains its authored facial expression.
- `replay/replay.json` and `verification.json` report agreement across the initial, staged and final captures. Metadata mismatches fail the check. RGB differences are reported separately because GPU captures can vary. After a completed recording, use `python -m physbooth replay runs/wave/source --output-dir runs/wave-recheck` for an offline comparison with no further API calls.
