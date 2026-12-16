<!-- status: draft -->
<!-- camera/orbit -->

Move the camera around a subject to change the background while keeping a chosen body region at the same place in the frame.

## Calling the action

{{signature}}

## Parameters

{{parameters}}

Use `left`, `right`, `up` or `down` for `direction`. The axes follow the camera at the start of the move. If the camera is rolled, `up` follows the tilted frame. Give `degree` a nonnegative angle in degrees.

The `subject` sets the pivot. Choose `head` to keep the head in place during a portrait, or leave the default for a full-body view. An off-center pivot stays off-center along an unobstructed path.

{{diagram}}

## Example

After `env.reset()`, try a 30° move to the right in a scene with an actor and space beside the camera. Compare the background behind the head in the two observations.

{{example}}

{{comparison}}

## Results and side effects

{{returns}}

The action changes both camera position and orientation. An obstacle can shorten or redirect the move. Check the next viewfinder image to see the framing the camera reached.

## Availability

{{permissions}}

{{related}}
