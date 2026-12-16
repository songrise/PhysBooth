<!-- status: ready -->
<!-- camera/set_exposure_motion -->

Zoom or rotate the camera while the shutter is open. Use this control for a deliberate camera movement such as a [rear-sync zoom burst](#manual-flash).

## Example

Both shots zoom from 40 to 52 mm over 1/8 s. Watch the lanterns stretch out from the centre. The second shot uses a rear-curtain flash to light the face at 52 mm.

{{comparison}}

{{example}}

## Calling the action

{{signature}}

The current framing sets the end of the movement. Set `enabled=True` and supply at least one nonzero change to see motion.

## Parameters

{{parameters}}

Subtract the signed zoom change from the current focal length to get the starting focal length. Both ends must fit the lens. A negative change zooms out. For a rotational effect, specify local pan, tilt or roll in degrees from −180 to 180. The camera applies them in that order.

## Results and side effects

{{returns}}

The motion repeats on subsequent exposures. Call `cam.set_exposure_motion(enabled=False)` to pause it. Omitted deltas keep their values. Set an old delta to zero when changing effects.

The camera returns to the chosen framing after each exposure. Intentional motion is independent of the [handheld and scene motion settings](#ref-simulation/handheld_blur).

## Availability

{{permissions}}

Each component requires its own [motion permission](#ref-task/motion.zoom). Fixed focal length lenses and the smartphone support rotation only during an exposure. Use a zoom lens with independent aperture control for a zoom burst.

{{related}}
