"""Host and worker share the Cycles definitions without importing Blender."""

from ._engine.render_state import QUALITY, RenderStateGuard, set_if_changed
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


def render_capture(manager, path, *, name, samples):
    """Apply the draft time limit only while rendering this capture."""
    preset = PRESETS[name]
    if preset is not None:
        return manager.render_image(path, preset=preset, samples=samples)

    with RenderStateGuard(manager.scene, QUALITY):
        set_if_changed(manager.scene.cycles, "time_limit", 10.0)
        return manager.render_image(path, samples=samples)
