# SPDX-License-Identifier: Apache-2.0
"""
Portrait photography lighting presets.

Each preset is a dictionary containing a list of light definitions.
Every light definition specifies:
    - name_suffix : str   – appended to generate the Blender object name
    - light_type  : str   – 'POINT', 'AREA', or 'SPOT'
    - offset      : tuple – (x, y, z) position offset relative to the target
    - orientation : tuple – (rx, ry, rz) Euler rotation in degrees (XYZ order,
                             world space). If None the light will be aimed at the
                             target automatically via look_at.
    - energy_scale: float – multiplier applied to the caller-supplied *energy*
                             (watts). A key light typically has 1.0; fill and rim
                             lights use lower fractions.
    - temp_offset : float – Kelvin offset added to the caller-supplied
                             *color_temperature*. Allows slight warm/cool
                             variation between lights in the same rig.
    - radius      : float – shadow soft size in meters.
    - spot_size   : float – cone angle in degrees (only used when light_type is
                             'SPOT'; ignored otherwise).
    - spot_blend  : float – edge softness [0, 1] (SPOT only).
    - area_size   : tuple – (size_x, size_y) in meters (AREA only).

Offsets are expressed in a *right-handed subject-centric frame*:
    +X = subject's right (camera left)
    +Y = behind the subject (away from camera)
    +Z = up
All distances are in meters.

The two variable parameters that callers pass at load-time are:
    energy           – base power in watts
    color_temperature – base colour temperature in Kelvin
"""

# ---------------------------------------------------------------------------
# Rembrandt Lighting
# ---------------------------------------------------------------------------
# Classic 45°-45° key light creating the signature triangle of light on the
# shadow side of the face. A subtle fill prevents the shadows from going
# completely black.
REMBRANDT = {
    "description": (
        "Rembrandt lighting — key at ~45° horizontal / 45° vertical, "
        "soft fill on the opposite side."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (-1.5, -1.0, 1.5),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 1.0),
        },
        {
            "name_suffix": "fill",
            "light_type": "AREA",
            "offset": (1.2, -1.0, 1.0),
            "orientation": None,
            "energy_scale": 0.3,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.2, 1.2),
        },
    ],
}

# ---------------------------------------------------------------------------
# Butterfly (Paramount) Lighting
# ---------------------------------------------------------------------------
# Key light placed directly above and in front of the subject, creating a
# butterfly-shaped shadow under the nose. Often paired with a reflector/fill
# from below.
BUTTERFLY = {
    "description": (
        "Butterfly / Paramount lighting — key centered above, "
        "fill from below for soft shadow lift."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (0.0, -0.8, 2.0),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (0.8, 0.8),
        },
        {
            "name_suffix": "fill",
            "light_type": "AREA",
            "offset": (0.0, -0.8, -0.3),
            "orientation": None,
            "energy_scale": 0.25,
            "temp_offset": 0,
            "radius": 0.3,
            "area_size": (1.0, 0.5),
        },
    ],
}

# ---------------------------------------------------------------------------
# Loop Lighting
# ---------------------------------------------------------------------------
# A softer variant of Rembrandt — key light at ~30° from centre, producing
# a small looped shadow beside the nose.
LOOP = {
    "description": (
        "Loop lighting — key at ~30° off-center, gentle fill opposite."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (-1.0, -1.2, 1.5),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 1.0),
        },
        {
            "name_suffix": "fill",
            "light_type": "AREA",
            "offset": (1.0, -1.0, 1.0),
            "orientation": None,
            "energy_scale": 0.35,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.2, 1.2),
        },
    ],
}

# ---------------------------------------------------------------------------
# Split Lighting
# ---------------------------------------------------------------------------
# Key light at 90° to one side, illuminating exactly half of the face. No
# dedicated fill — the other half falls into shadow for dramatic effect.
SPLIT = {
    "description": (
        "Split lighting — key at 90° to one side, dramatic half-face shadow."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (-2.0, 0.0, 1.2),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.4,
            "area_size": (0.8, 0.8),
        },
    ],
}

# ---------------------------------------------------------------------------
# Three-Point Lighting
# ---------------------------------------------------------------------------
# Industry-standard key + fill + back/rim configuration.
THREE_POINT = {
    "description": (
        "Classic three-point lighting — key, fill, and rim/back light."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (-1.5, -1.0, 1.5),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 1.0),
        },
        {
            "name_suffix": "fill",
            "light_type": "AREA",
            "offset": (1.2, -1.0, 1.0),
            "orientation": None,
            "energy_scale": 0.35,
            "temp_offset": 200,
            "radius": 0.5,
            "area_size": (1.2, 1.2),
        },
        {
            "name_suffix": "rim",
            "light_type": "SPOT",
            "offset": (1.0, 1.5, 2.0),
            "orientation": None,
            "energy_scale": 0.7,
            "temp_offset": -300,
            "radius": 0.1,
            "spot_size": 45,
            "spot_blend": 0.5,
        },
    ],
}

# ---------------------------------------------------------------------------
# Rim / Edge Lighting
# ---------------------------------------------------------------------------
# Two back lights creating a bright rim on both sides of the subject. No
# frontal key — gives a silhouette-with-halo look.
RIM = {
    "description": (
        "Dual rim/edge lighting — back lights on both sides, no frontal key."
    ),
    "lights": [
        {
            "name_suffix": "rim_left",
            "light_type": "SPOT",
            "offset": (-1.5, 1.5, 1.8),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": -200,
            "radius": 0.1,
            "spot_size": 40,
            "spot_blend": 0.4,
        },
        {
            "name_suffix": "rim_right",
            "light_type": "SPOT",
            "offset": (1.5, 1.5, 1.8),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": -200,
            "radius": 0.1,
            "spot_size": 40,
            "spot_blend": 0.4,
        },
    ],
}

# ---------------------------------------------------------------------------
# Broad Lighting
# ---------------------------------------------------------------------------
# Key light illuminates the side of the face closest to the camera, making it
# appear wider — flattering for narrow faces.
BROAD = {
    "description": (
        "Broad lighting — key on the camera-facing side of the subject."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (1.5, -0.5, 1.5),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 1.0),
        },
        {
            "name_suffix": "fill",
            "light_type": "AREA",
            "offset": (-1.0, -1.0, 1.0),
            "orientation": None,
            "energy_scale": 0.25,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.2, 1.2),
        },
    ],
}

# ---------------------------------------------------------------------------
# Short Lighting
# ---------------------------------------------------------------------------
# Opposite of broad — key illuminates the side turned away from camera,
# slimming the face appearance.
SHORT = {
    "description": (
        "Short lighting — key on the far side of the subject from camera."
    ),
    "lights": [
        {
            "name_suffix": "key",
            "light_type": "AREA",
            "offset": (-1.5, -0.5, 1.5),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 1.0),
        },
        {
            "name_suffix": "fill",
            "light_type": "AREA",
            "offset": (1.0, -1.0, 1.0),
            "orientation": None,
            "energy_scale": 0.25,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.2, 1.2),
        },
    ],
}

# ---------------------------------------------------------------------------
# Clamshell Lighting
# ---------------------------------------------------------------------------
# Two area lights sandwiching the subject vertically — very even, flattering
# illumination popular in beauty and fashion photography.
CLAMSHELL = {
    "description": (
        "Clamshell lighting — upper and lower area lights for even beauty fill."
    ),
    "lights": [
        {
            "name_suffix": "upper",
            "light_type": "AREA",
            "offset": (0.0, -1.0, 1.8),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 0.8),
        },
        {
            "name_suffix": "lower",
            "light_type": "AREA",
            "offset": (0.0, -1.0, 0.2),
            "orientation": None,
            "energy_scale": 0.5,
            "temp_offset": 0,
            "radius": 0.5,
            "area_size": (1.0, 0.8),
        },
    ],
}

# ---------------------------------------------------------------------------
# Bottom Lighting
# ---------------------------------------------------------------------------
# Hard under-light aimed upward at the subject, creating dramatic shadows from
# below with a small area emitter.
BOTTOM = {
    "description": (
        "Bottom lighting — hard under-area light pointed upward toward the subject."
    ),
    "lights": [
        {
            "name_suffix": "lower",
            "light_type": "AREA",
            "offset": (0.0, -0.45, -0.75),
            "orientation": None,
            "energy_scale": 1.0,
            "temp_offset": 0,
            "radius": 0.08,
            "area_size": (0.28, 0.28),
        },
    ],
}


# ---------------------------------------------------------------------------
# Registry — maps human-readable names to preset dicts
# ---------------------------------------------------------------------------
PRESET_REGISTRY: dict[str, dict] = {
    "rembrandt": REMBRANDT,
    "butterfly": BUTTERFLY,
    "loop": LOOP,
    "split": SPLIT,
    "three_point": THREE_POINT,
    "rim": RIM,
    "broad": BROAD,
    "short": SHORT,
    "clamshell": CLAMSHELL,
    "bottom": BOTTOM,
}


def available_presets() -> list[str]:
    """Return a sorted list of registered preset names."""
    return sorted(PRESET_REGISTRY.keys())


def get_preset(name: str) -> dict:
    """
    Look up a preset by name (case-insensitive).

    :param name: Preset name (e.g. 'rembrandt', 'three_point', 'bottom')
    :return: The preset dictionary
    :raises KeyError: If the name is not found
    """
    key = name.lower().strip()
    if key not in PRESET_REGISTRY:
        raise KeyError(
            f"Unknown lighting preset '{name}'. "
            f"Available: {available_presets()}"
        )
    return PRESET_REGISTRY[key]
