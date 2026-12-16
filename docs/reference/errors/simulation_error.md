<!-- status: ready -->
<!-- errors/simulation_error -->

Catch `SimulationError` (a `RuntimeError`) for a rejected operation, invalid checkpoint or interrupted session. Read the [structured fields](#ref-errors-request-error/behavior) with `exc.to_dict()`.

## Python interface

{{signature}}

{{parameters}}

## Example

A 24–70 mm lens cannot reach 200 mm. This example tries the longest permitted focal length after the worker confirms that it restored the previous state.

{{example}}

## Behavior

{{returns}}

When `rolled_back=True`, the worker restored the entire batch. Include earlier actions again if they are still needed. A false flag alone does not tell you whether an action ran. If the worker connection was lost, reset the session before making a new plan.

| Code | Next step |
| --- | --- |
| `ACTOR_NOT_PLACED` | Place the subject if permitted, or have the host [start with a standing subject](#ref-session/initial_placement). |
| `ACTOR_UNAVAILABLE`, `UNKNOWN_JOINT` | Check the selected rig and its available joints. |
| `TASK_PERMISSION_DENIED`, `ACTION_UNAVAILABLE` | Check `required_permissions` when present and refresh `planner.action_schemas()`. |
| `OUT_OF_RANGE`, `UNSUPPORTED_VALUE`, `UNSUPPORTED_SHUTTER_SPEED` | Use the active device’s bounds or allowed values. |
| `EXPOSURE_MODE_CONFLICT` | Choose a compatible mode if the task permits it. |
| `FILTER_UNAVAILABLE`, `FLASH_UNAVAILABLE`, `LIGHT_DEVICE_UNAVAILABLE` | Choose an available device from the [host kit](#ref-equipment). |
| `MISSING_LIGHT_PLACEMENT` | Supply the missing placement fields for the new light. |
| `LIGHT_PLACEMENT_BLOCKED` | Try another angle, distance or size. |

## Checkpoints and replay

Pass the handle from `save_state()` unchanged. A malformed handle raises [RequestError](#ref-errors-request-error). The SDK rejects an already released handle (`CHECKPOINT_EXPIRED`) or an unrecognized handle (`CHECKPOINT_UNKNOWN`) before dispatch. Restoring across a task switch raises `CHECKPOINT_TASK_MISMATCH`.

[Replay](#sdk-replay) checks recorded rejections against the event history. A cross-task restore can be skipped only when the log confirms the checkpoint belongs to an earlier task. Ambiguous outcomes stop replay.

{{related}}
