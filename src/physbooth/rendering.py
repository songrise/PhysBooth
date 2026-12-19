# SPDX-License-Identifier: Apache-2.0
"""Host and worker share the Cycles definitions without importing Blender."""

from ._engine.utils.configs import RENDER_PRESET_CYCLES_DRAFT, RENDER_PRESET_CYCLES_HQ

# Draft uses the scene render settings with a short time limit.
PRESETS = {
    "draft": None,
    "standard": RENDER_PRESET_CYCLES_DRAFT,
    "high": RENDER_PRESET_CYCLES_HQ,
}


def resolve_samples(name, override, *, final):
    if not isinstance(name, str) or name not in PRESETS:
        field = "final_preset" if final else "preview_preset"
        raise ValueError(f"{field} must be draft, standard or high")
    if override is not None:
        return override
    preset = PRESETS[name]
    if preset is None:
        return 32 if final else 8
    return preset.cycles_samples
