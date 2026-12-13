"""Host and worker share the Cycles definitions without importing Blender."""

from ._engine.utils.configs import RENDER_PRESET_CYCLES_DRAFT, RENDER_PRESET_CYCLES_HQ

# None preserves the original scene-based render path for lightweight sessions
# and recordings made before preset selection was exposed.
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


def render_capture(manager, path, *, name, samples):
    """Apply the draft time limit only while rendering this capture."""
    preset = PRESETS[name]
    if preset is not None:
        return manager.render_image(path, preset=preset, samples=samples)

    cycles = manager.scene.cycles
    previous = cycles.time_limit
    try:
        cycles.time_limit = 10.0
        return manager.render_image(path, samples=samples)
    finally:
        cycles.time_limit = previous
