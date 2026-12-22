# Planner controls and permissions

## Task control

Run `python examples/task_switch.py` to try a staged session and a constrained one-light experiment. The [single-light YAML file](../examples/single_light.yaml) specifies the initial pose of the light, its power range and the fixed exposure. Load it with `PhysBooth.from_config("examples/single_light.yaml")`. The [task guide](tasks.zh.md) lists all ten presets, field permissions and usage counters.

```python
from physbooth import PhysBooth, Task

with PhysBooth(task="staging_only", equipment="portrait") as host:
    initial = host.reset()
    planner = host.planner
    planner.actor.set_pose({"yaw_deg": -20})
    host.set_task("composition_only")
    planner.camera.zoom(55)
    composition = planner.observe()
    host.set_task("lighting_only")
    planner.lighting.set_light("key", distance=1.8, azimuth=45, elevation=30, energy=35)
    host.set_task(Task(controllable=["lighting.power"]))
    print(planner.action_schemas()["set_light"])
    planner.lighting.set_light("key", energy=25)
    print(planner.usage)
```

The host owns task switching, equipment, reset and startup actions. Give a cooperating controller `host.planner` or pass only its action schemas and observations to an external process. The Blender worker enforces task permissions and checks for unintended state changes. A checkpoint can only be restored within the task that created it. Restoring a checkpoint preserves cumulative usage. The default `joint` task keeps all supported controls available. Omitting the equipment list retains the original dynamic equipment behavior.

Choose `observation="photographic"` for images, camera readings and receipts or `"rgb_only"` for just RGB. The latter hides explicit metering tools and returns empty camera and result fields. Failure signals, tool descriptions and resource counters remain available.

The camera sweeps a sphere with a 10 cm radius along its path. It can cross pure volume boundaries and slide along solid surfaces. During an `orbit`, it stops at the first obstacle on the arc and turns only through the angle travelled. This keeps the pivot at its original image position.

The photographic receipt includes `"movement_limited": true` when an orbit stops early or the endpoint misses the target by at least 0.1 mm. Only host counters (`env.usage` and `env.task_usage`) include `camera_travel_m`. The `physbooth.camera` logger and recorder events (`camera_movements`) report each move's requested distance, actual displacement and endpoint error in metres. Distances are straight-line displacements even for orbits and slides.

### Portable lighting placement

The worker checks enabled emitters, reflectors and black flags when deployed, moved, resized or re-enabled. It checks each emitter in a preset or group move separately. Power and color changes leave positions alone. The camera flash stays mounted.

- The worker sweeps from the lighting pivot toward the requested position. Reflectors use their saved frame. World-space flags use the subject's head, or the camera in an empty scene. Only the final position must clear the subject.
- An obstacle first shortens the distance along the requested direction. If that leaves less than half the reach or no usable placement, the worker checks up to three nearby directions within 15° azimuth and 10° elevation. It keeps the feasible endpoint closest to the request. Lamp power stays as requested.
- Collision proxies use 90% of panel width and height or 90% of the point/spot radius (minimum nominal housing radius 5 cm), with 3 cm clearance around the proxy. Rendered dimensions stay unchanged. Small edge overlaps are possible. The model omits stands, cables, device-to-device interference and the route a person would take to carry equipment.

A constrained photographic receipt adds `"placement_limited": true`. If no candidate fits, `LIGHT_PLACEMENT_BLOCKED` rolls back the action batch. The host logger `physbooth.lighting` and recorder field `light_placements` include per-device positions, distances, angle changes, obstacle and method. Replay compares these records.

### Experiment limits

The external planner or benchmark runner decides when to stop and which checkpoints to keep. Read `planner.usage` for session totals and `planner.task_usage` for the current task. Both report the number of live checkpoints across the session. A successful nonempty action batch counts as one step, even if the planner made several model calls. Count planner rounds separately when needed.

Starting with 0.1.3, remove `Budget` imports and move any `budget` entries from the simulator and task configurations to the runner. Old entries raise an error to avoid silently running a previously capped experiment without limits.

## SDK contract

- Call `reset()` to start a fresh session and get its first observation. Read `env.capabilities` for Blender version, device, lens limits, actor type and joint names. `observe()` uses preview samples. `shoot()` uses final samples. Both return an `Observation` with a Pillow RGB `image`, a filtered `camera` dictionary and `results`.
- Use `env.camera`, `env.lighting` and `env.actor` for [single commands](../src/physbooth/controls.py). For example, `env.camera.meter_uv((.5, .6), adjust_exposure=False)` reads a spot. `meter_spot(uv)` and `meter_matrix()` request exposure adjustment and lock. Screen UVs use the lower-left origin. Lens lengths are in mm, distances in meters and camera angles in degrees.
- `physbooth.action_schemas()` returns JSON parameter schemas for all supported actions. Send a list of up to 128 action objects via `apply()` for receipts or `step()` for receipts with a preview. The worker checks device and rig constraints. No planner stage, reward, model call or Judge is imposed.
- `PhysBooth(timeout=300)` sets the Blender socket timeout in seconds. Use a positive finite number within the platform limit, or `None` for blocking I/O. The optional SMPLest-X request and startup timeouts require positive finite seconds.
- Pass the opaque string returned by `save_state()` unchanged to `restore_state()` or `release_state()`. A malformed handle raises `RequestError` locally. An already released or unknown handle raises `SimulationError` with `CHECKPOINT_EXPIRED` or `CHECKPOINT_UNKNOWN` before dispatch. Restoring across a task switch raises `CHECKPOINT_TASK_MISMATCH`. Recordings retain public checkpoint IDs and target states so replay can verify skipped requests.
- Use `exc.to_dict()` on `RequestError` (a local `ValueError`) or `SimulationError` (a `RuntimeError`) for [structured action feedback](action-feedback.md). The zero-based `action_index` identifies the failing action in a batch when available.
- Each nonempty batch uses one private rollback file. Invalid schemas fail before execution. On an execution error check `SimulationError.rolled_back`. A lost worker has an unknown action outcome. Call `reset()` to start over. Checkpoints are full Blender snapshots, local to the session and potentially large. Group actions, release unneeded handles and use a context manager. Closing or resetting discards private files. Save photographs separately. Seeded GPU renders can still vary slightly.
- Use trusted assets and callbacks. Pass only actions and observations to an external policy. The local Python client and worker are trusted processes, with no sandbox for arbitrary Python code.
