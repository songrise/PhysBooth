"""Bind a paired environment on a fresh private scene, before metering."""

import bpy

from physbooth.catalog import SceneError


def bind_lighting(scene, condition, default):
    """Switch emitters, World and the shared day factor without touching exposure."""
    def require(valid, detail):
        if not valid:
            raise SceneError("INVALID_LIGHTING_BINDING", detail)

    root = scene.collection.children.get("PB_Lighting")
    require(root and root.get("pb_binding") == "pb_collections_v1", "Missing PB_Lighting binding")
    require(default == root.get("pb_default") and condition in ("day", "night"),
            "Manifest and authored lighting disagree")
    common = root.children.get("PB_Common")
    require(common and not root.hide_render and not root.hide_viewport,
            "Expected accessible PB_Lighting with PB_Common")
    variants = {}
    for name in ("day", "night"):
        group = root.children.get("PB_" + name.title())
        require(group and isinstance(group.get("pb_world"), bpy.types.World),
                f"Missing {name} collection or World")
        variants[name] = group
    require(scene.world == variants[default]["pb_world"], "Unexpected saved default World")
    tree = root.get("pb_shader")
    require(isinstance(tree, bpy.types.ShaderNodeTree), "Missing shared lighting shader")
    factor = tree.nodes.get("PB_DayFactor")
    require(factor and factor.type == "VALUE", "Missing PB_DayFactor")
    for name, group in variants.items():
        group.hide_render = group.hide_viewport = name != condition
    scene.world = variants[condition]["pb_world"]
    factor.outputs[0].default_value = float(condition == "day")
    bpy.context.view_layer.update()
