<!-- status: ready -->
<!-- session/reset -->

The host calls `reset()` to open a fresh scene and render the first preview. To take another preview of the current scene, call `env.planner.observe()`.

## Python interface

{{signature}}

{{parameters}}

Choose [initial placement](#ref-session/initial_placement) when constructing the session.

| Starting condition | First view |
| --- | --- |
| `actor=None` | The scene has no rig. The planner cannot add a subject. |
| A [shot with an initial pose](#ref-session-from-preset) | The first frame includes the placed subject and the selected props. |
| A rig with `"deferred"` and no starting pose | The subject stays out of view until a successful pose or staging action places it. AF-C has no subject to track yet. |
| A rig with `"standing"` | The subject starts at the scene’s standing point. Use this for portraits with fixed placement. |
| A rig with a `set_pose` action in [initial_state](#ref-session/initial_state) | The host sets the pose before the planner’s task takes effect. |

## Example

With the [XBot asset](#docs) installed, compare the available actions before and after placing XBot. The default joint task permits placement.

{{example}}

## Behavior

{{returns}}

The first pose can specify a visible support with `target_uv` or supply a full SMPL-X pose with translation. A first pose containing just a turn or local joint edits uses the scene’s standing point. The planner needs `actor.placement` for that first placement.

Refresh `planner.action_schemas()` after placement or checkpoint restore. Aiming at a body part, orbiting the subject, subject metering and portrait lights require a placed actor. An earlier checkpoint can return the scene to its empty state.

Calling `reset()` again closes the previous worker and discards its checkpoints. The returned observation uses the configured [preview preset](#ref-session/rendering) and [observation policy](#ref-task/observation-policy).

{{related}}
