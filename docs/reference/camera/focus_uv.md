<!-- status: ready -->

Focus on the headphones, then on the piano across the sunlit Record Shop. Both photographs use the same close viewpoint at 52 mm and f/4.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Pass `uv` in Python or `uv_point` in an action record. The image excludes the viewfinder strip. Both coordinates range from 0 to 1, with the origin at bottom left. The centre is `(0.5, 0.5)`. The simulator uses the nominal camera view and the same surface visibility checks as spot metering.

## Results and side effects

{{returns}}

On success the photographic receipt includes `applied=True`. The camera switches to MF at the surface's axial depth if reachable. A surface too close to focus on still selects MF at the nearest achievable plane, with `focus_limited=True` in photographic feedback. It tracks neither the selected object nor its screen position. A miss or uncertain surface returns `applied=False` and `reason="target_unavailable"`, preserving focus. The action leaves exposure metering and AE lock unchanged. Use `set_auto_focus(True)` to resume subject tracking.

## Availability

{{permissions}}

{{related}}
