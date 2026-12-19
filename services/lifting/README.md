# Optional SMPLest-X service

PhysBooth runs the same HTTP worker in all deployments. The planner supplies one staging instruction. The optional Actor adapter handles image generation and lifting. The core Actor applies the resulting SMPL-X pose, including configured corrections and optional retargeting. A planner can supply the pose directly and omit this service entirely.

## Source and files

Use a PhysBooth Git checkout or extract the matching lifting extension over the SDK kit. For a non-editable SDK installation set `export PHYSBOOTH_ROOT="$PWD"` from this root before starting a managed worker. Run commands below from its root. The Git submodule at `third_party/SMPLest-X` pins [SMPLest-X](https://github.com/MotrixLab/SMPLest-X) at `fdebd887a317f9004b435c57812d1a8936295360`. Review its [S-Lab license](https://github.com/MotrixLab/SMPLest-X/blob/fdebd887a317f9004b435c57812d1a8936295360/LICENSE.txt) and the terms of the models, detector and other dependencies before use or redistribution.

Supply these files under `assets/weights/` or set `PHYSBOOTH_LIFTING_WEIGHTS` to an absolute directory with this layout. The service loads Python configuration and serialized model data. Use only trusted files.

```text
smplest_x_h/
  config_base.py
  smplest_x_h.pth.tar
yolov8x.pt
smplx/
  SMPLX_NEUTRAL.npz
  SMPLX_MALE.npz
  SMPLX_FEMALE.npz
  SMPLX_to_J14.pkl
  MANO_SMPLX_vertex_ids.pkl
  SMPL-X__FLAME_vertex_ids.npy
```

Use the matching checkpoint and configuration from [SMPLest-X Huge](https://huggingface.co/waanqii/SMPLest-X/tree/78d2992e71c639b0ef319e0e53bc254f36398d70), the [Ultralytics detector](https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8x.pt) and the SMPL-X files described by upstream. The reference checkpoint SHA-256 is `80f8273ccf287b537c116d5169d3b1728342b500e14c2837eb31599ddef59c6f`. Model files are excluded from Git. Startup never provisions weights.

The **SDK host** separately needs `python -m pip install -e '.[staging]'` and the [SMPL-X Blender add-on data](../../docs/staging.md), including `smplx_handposes.npz`. These are needed even for an external service. The SDK runs on Python 3.10 or newer.

## Native installation

Use Linux x86-64, Conda and an NVIDIA GPU. The packaged setup targets Python 3.9 and PyTorch 1.12.1 with CUDA 11.6 in a separate environment. Run once.

```sh
bash scripts/setup_lifting.sh
```

The script initializes the pinned submodule (or fetches the same revision in an extracted kit), installs worker dependencies in `.lifting-env` and checks the local files. To use a preconfigured worker environment, set `PHYSBOOTH_LIFTING_PYTHON` to its absolute Python executable before setup and SDK use. Setup verifies that environment without installing into it. An existing non-Conda `.lifting-env` also runs in verification mode. To use a wheel-installed SDK, set `PHYSBOOTH_ROOT` to the trusted checkout containing this service.

### SDK-managed native worker

```python
from physbooth.staging import SMPLestX

lifting = SMPLestX(device="cuda:0")
```

Pass it to [Staging](../../docs/staging.md). The first permitted staging request starts a local worker on an OS-assigned loopback port. The SDK waits for model readiness before sending any paid generation request. Startup and HTTP timeouts default to 180 seconds each and can be set with `startup_timeout` and `timeout`. Device indices respect the host's `CUDA_VISIBLE_DEVICES` mapping.

Environments in one Python process with the same checkout, worker interpreter, weights and GPU share a single worker once they request lifting. Inference is serialized. Use a context manager or call `close()` on each PhysBooth instance. Closing the last active client stops the worker. If using the adapter directly, use `with SMPLestX() as lifting:`. A failed worker raises an error. Close its clients before starting a fresh session. Replay does not start lifting.

### User-managed native worker

For sharing across Python processes, launch one persistent worker yourself.

```sh
CUDA_VISIBLE_DEVICES=0 .lifting-env/bin/python -B -m services.lifting.server --port 6007
```

Use your configured Python in place of `.lifting-env/bin/python` if applicable. The default bind address is loopback. Connect from the SDK using `SMPLestX(endpoint="http://127.0.0.1:6007")`. The SDK leaves any explicitly supplied endpoint running. On a different machine, forward the port over SSH or use a trusted authenticated proxy. This worker has no built-in authentication or TLS. Keep it off public networks.

## Optional Docker deployment

Use Docker with NVIDIA GPU support. Fetch the pinned source and build from the checkout root. Mount the complete weights directory read-only. Symlinks to paths outside the mount require separate mounts or a self-contained directory.

```sh
bash scripts/setup_lifting.sh --source-only
docker build -f services/lifting/Dockerfile -t physbooth-lifting .
docker run --rm --gpus all -p 127.0.0.1:6007:6007 \
  -v "${PHYSBOOTH_LIFTING_WEIGHTS:-$PWD/assets/weights}:/opt/physbooth/assets/weights:ro" \
  physbooth-lifting
```

Use the same explicit endpoint as for the user-managed native worker. There is no Docker dependency in the SDK.

## Contract and checks

- `GET /health` returns `models_loaded` after initialization.
- `POST /process_batch` accepts a multipart request with an `exp_name` request ID, `calibration` JSON containing a `cameras` map, and one PNG or JPEG per camera ID. Use the SDK's effective intrinsics and Blender XYZ Euler extrinsics. Limits are three views, 24 MP per frame and 64 MiB per request.
- The largest person detection in each image supplies a crop. A detection below 50 px wide or 150 px high is rejected. Multiple views triangulate pelvis depth. Parallel rays and behind-camera solutions fail. A single view uses its monocular estimate.
- The gzip tar response contains only `smplx/<view>_0.json` and `meta/<view>_0.json`. The `X-Metadata` header carries the request ID, counts and depth scales. The SDK converts the first view into a world-space pose. The worker never requires the scene or the target character.
- Verify files with `.lifting-env/bin/python -B -m services.lifting.server --check-assets`. Use `curl http://127.0.0.1:6007/health` for a running external worker.

### Optional request profiling

A multipart `profile=1` opts into CUDA synchronization and peak counters for the serialized inference batch. With this flag the response header `X-Metadata` includes `profile.ms` (queue, detection, inference, multiview), `profile.cuda` (allocated and reserved MiB at start and peak) and `profile.mean_ray_error_m` (null for a single view). Detection and inference are synchronized wall times including CPU work. Profiling adds overhead. Without the flag the worker leaves peak counters alone.

Use `exp_name` to correlate worker logs with the SDK's `request_id`. Failed requests can provide partial timing and a `failed_phase`. The [SDK profiling guide](../../docs/staging.md#staging-logs-and-profiling-021) defines timing aggregation and GPU scope. No persistent service log is required for SDK profiling.
