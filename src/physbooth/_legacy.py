# SPDX-License-Identifier: Apache-2.0
"""Read compatibility for older equipment configs and authored Blender assets."""

ORIGINAL_EQUIPMENT = "a3pose_original"


def read_property(owner, key, default=None):
    """Prefer the current value, including explicit False, zero and empty strings."""
    value = owner.get(key)
    if value is not None:
        return value
    return owner.get("a3pose_" + key.removeprefix("pb_"), default)


def import_properties(owner, keys):
    """Initialize mutable state once on the worker's private scene copy."""
    for key in keys:
        if key not in owner:
            value = read_property(owner, key)
            if value is not None:
                owner[key] = value
