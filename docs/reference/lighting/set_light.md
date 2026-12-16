<!-- status: ready -->
<!-- lighting/set_light -->

Add a light or adjust one you already placed. In the Record Shop, look at the highlight on XBot’s cheek and the shadow behind the floor lamp. Both frames use 50 mm, f/4, 1/8 s and ISO 100.

{{comparison}}

{{example}}

## Hard and soft light

Increasing the size of the area light softens the shadow under the nose. Position and power stay fixed.

{{softness}}

Explore [ten lighting setups](#ref-lighting-apply-lighting-preset) to see where the key, fill and rim lights sit.

## Calling the action

{{signature}}

Use `env.lighting.set_light("key", energy=25)` to change the power of an existing key light. For a new light, also supply `distance`, `azimuth` and `elevation`.

## Parameters

{{parameters}}

Distances and sizes are in metres. The first independent light uses the subject’s head as its pivot. Positive azimuth turns toward the lighting frame’s right axis. Positive elevation raises the light. Both angles use degrees.

Choose `AREA`, `POINT` or `SPOT` within the host’s [portable light inventory](#ref-equipment/portable-devices). An unrestricted kit defaults to an area light. Energy is in watts and color temperature is in kelvin. Size sets the side length for an area light or radius for a point light. A spot light has no size control.

## Results and side effects

{{returns}}

A device ID identifies one light across shots. Reuse the ID for partial updates, or pass `enabled=False` to switch it off. To change its type, remove it first and check the kit for compatible devices.

Check `placement_limited` in photographic feedback if the light had to move. If no valid placement fits, handle [LIGHT_PLACEMENT_BLOCKED](#ref-errors-simulation-error) and try a different size or direction.

## Availability

{{permissions}}

Creating a new light requires deployment and placement permissions. For changes to an existing light, check the permitted fields for that device.

{{related}}
