<!-- status: ready -->

Load the [piano_recital shot](#ref-session-from-preset) with its pose disabled, then place XBot at the keyboard with `playing_piano`.

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

The action replaces the actor’s placement, orientation and joint rotations. A deferred actor appears in the saved pose. The camera, exposure and lights stay as they were. To adjust a single joint afterward, use [set_pose](#ref-actor-set-pose).

Omitting `props` keeps the current selection and reapplies any grip to the new pose. To restore the saved pose and remove attachments in one call, use `env.actor.preset("playing_piano", props=[])`.

With photographic feedback, the receipt includes `applied`, `preset` and `props`. If the pose is unavailable, check the scene and rig against [SceneOptions](#ref-observation-scene-options).

## Availability

{{permissions}}

{{related}}
