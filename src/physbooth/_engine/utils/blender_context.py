import bpy


def get_scene(preferred_scene=None):
    """Return a usable Blender scene in both UI and headless modes."""
    if preferred_scene is not None:
        return preferred_scene

    try:
        scene = bpy.context.scene
        if scene is not None:
            return scene
    except (AttributeError, RuntimeError):
        pass

    if bpy.data.scenes:
        return bpy.data.scenes[0]
    raise RuntimeError("No scene available")


def get_depsgraph():
    """Return the evaluated depsgraph when available."""
    try:
        return bpy.context.evaluated_depsgraph_get()
    except (AttributeError, RuntimeError) as exc:
        raise RuntimeError("Evaluated depsgraph is unavailable") from exc


def update_view_layer(scene=None) -> None:
    """Refresh the active view layer with headless-safe fallbacks."""
    resolved_scene = get_scene(scene)

    try:
        bpy.context.view_layer.update()
        return
    except (AttributeError, RuntimeError):
        pass

    try:
        depsgraph = get_depsgraph()
        depsgraph.update()
        return
    except RuntimeError:
        pass

    if not resolved_scene.view_layers:
        return


def get_root_collection(scene=None):
    """Return the root collection for the resolved scene."""
    resolved_scene = get_scene(scene)
    return resolved_scene.collection
