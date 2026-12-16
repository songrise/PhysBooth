<!-- status: ready -->
<!-- errors/request_error -->

Catch `RequestError` (a `ValueError`) when the SDK rejects an action batch or malformed checkpoint handle before sending it to Blender. No action in that batch ran.

## Python interface

{{signature}}

{{parameters}}

## Example

The second action omits `focal_length`. Correct it and submit the whole batch again if you still want both actions.

{{example}}

## Behavior

{{returns}}

Call `exc.to_dict()` for the same JSON-compatible fields on both `RequestError` and [SimulationError](#ref-errors-simulation-error).

| Field | Meaning |
| --- | --- |
| `code` | Machine-readable reason. Use it to decide what to do next. |
| `message` | Text to display to the user. |
| `seq` | Session request number when assigned. |
| `action_index` | Zero-based position in the batch, or `None` if no individual action was identified. |
| `rolled_back` | Whether the worker confirmed a rollback. Local rejections have this set to `False`. |
| `details` | Available constraints, such as `parameter`, `missing`, `allowed`, `minimum` or `maximum`. |

For `INVALID_REQUEST` or `INVALID_PARAMETER`, check the action name and fields against `planner.action_schemas()`. For `UNSUPPORTED_VALUE` or `OUT_OF_RANGE`, use the allowed choices or bounds in `details` when present. A request that passes these checks can still fail against the live scene or kit.

{{related}}
