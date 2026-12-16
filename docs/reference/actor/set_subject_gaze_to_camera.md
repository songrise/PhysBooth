<!-- status: ready -->

Aim both eyes at the current camera without moving the head.

<p class="rig-requirement"><strong>Requires Genesis 9 (G9)</strong> Place a <a href="#ref-session/actor">G9 actor</a> with independently controllable eyes and enable <a href="#ref-task/actor.gaze"><code>actor.gaze</code></a>. XBot and YBot do not support this action.</p>

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

## Results and side effects

{{returns}}

This is a one-time adjustment. After moving the camera, call `env.actor.look_at_camera()` again to reestablish eye contact. A turn beyond 30° from either eye’s neutral direction leaves the eyes unchanged. Turn the head closer to the lens before retrying.

## Availability

{{permissions}}

The action is available only for a Genesis 9 (G9) rig. Both eye bones (`l_eye` and `r_eye`) must be independently controllable.

{{related}}
