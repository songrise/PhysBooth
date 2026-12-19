<!-- status: ready -->

Move XBot from the rug to the piano bench with a [saved pose](#ref-actor-apply-pose-preset). To adjust the head afterward without moving either hand, call `env.actor.set_pose({"joints": {"head": [-12, 28, 0]}})`.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

A deferred actor appears on first placement. The first pose can use a visible support point in the current view or the scene’s standing point. Later joint edits can change one part of the pose. Angles depend on the rig.

Use [actor.preset()](#ref-actor-apply-pose-preset) to restore a complete saved pose. For a canonical [SMPLXPose](#ref-staging-smplx-pose), use the SDK’s `support` option when fitting the subject to a surface.

## Availability

{{permissions}}

{{related}}
