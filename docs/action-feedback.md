# Action feedback

The SDK exposes JSON-compatible feedback for action and checkpoint failures. A planner can branch on the code and use the constraints in `details` without parsing the message.

```python
from physbooth import RequestError, SimulationError

def try_zoom(env, focal_mm):
    try:
        env.camera.zoom(focal_mm)
    except (RequestError, SimulationError) as exc:
        return exc.to_dict()
    return None
```

For a 200 mm request with a 24–70 mm lens, the worker returns `OUT_OF_RANGE`. The exception's `details` contain the following values.

```json
{"action": "zoom", "parameter": "focal_length", "value": 200, "minimum": 24, "maximum": 70}
```

The outer fields are `code`, `message`, `seq`, `action_index`, `rolled_back` and `details`. Indices start at zero. A null index indicates that no individual action was identified. The message is for display. Constraints depend on the current task, equipment and actor.

| Code | Planner response |
| --- | --- |
| `INVALID_REQUEST`, `INVALID_PARAMETER` | Review the named action and fields against `env.action_schemas()`. |
| `UNSUPPORTED_VALUE`, `UNSUPPORTED_SHUTTER_SPEED` | Choose a value from `allowed`. ISO and shutter speeds are discrete. |
| `OUT_OF_RANGE` | Check `minimum` and `maximum` for the parameter, including the selected emitter's power limits. |
| `EXPOSURE_MODE_CONFLICT` | Use an allowed mode before the action. Check that the task permits a mode change. |
| `FILTER_UNAVAILABLE`, `FLASH_UNAVAILABLE`, `LIGHT_DEVICE_UNAVAILABLE` | Omit the device or use an available alternative. Equipment is configured by the host. |
| `MISSING_LIGHT_PLACEMENT` | Provide the fields in `missing` when deploying a new emitter. Existing emitters accept partial updates. |
| `ACTOR_NOT_PLACED`, `ACTOR_UNAVAILABLE`, `UNKNOWN_JOINT` | Stage the actor first when permitted, check actor availability or choose from the allowed joint names. |
| `TASK_PERMISSION_DENIED`, `ACTION_UNAVAILABLE` | Inspect `required_permissions` when present and select a currently permitted action. |
| `CHECKPOINT_EXPIRED`, `CHECKPOINT_UNKNOWN`, `CHECKPOINT_TASK_MISMATCH` | Use a live handle from the current session and task generation. |

A local `RequestError` leaves the batch unexecuted. A `SimulationError` with `rolled_back=true` means the entire batch was restored. When retrying, include any earlier actions that are still needed. A false flag alone cannot establish whether a request ran. Unknown session outcomes must never be retried blindly. The recorder distinguishes pre-dispatch rejections from worker failures. Unclassified engine errors remain generic to avoid exposing scene internals.
