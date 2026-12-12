"""Conservative primary-camera surface policy, separate from physical collisions.

No shader/scene caches: material and ray visibility edits take effect immediately.
Unknown shaders retain legacy blocking; known transmission is explicitly uncertain.
"""


def _output(material):
    tree = getattr(material, "node_tree", None)
    if not getattr(material, "use_nodes", False) or tree is None:
        return None
    candidates = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"
                  and getattr(n, "is_active_output", True)
                  and getattr(n, "target", "ALL") in {"ALL", "CYCLES"}]
    candidates.sort(key=lambda n: getattr(n, "target", "ALL") != "CYCLES")
    return candidates[0] if candidates else None


def _surface_kind(node, seen):
    if node is None or id(node) in seen:
        return "opaque"  # unknown/recursive graph: retain conservative legacy policy
    seen = seen | {id(node)}
    if node.type == "BSDF_TRANSPARENT":
        return "transparent"
    if node.type in {"BSDF_GLASS", "BSDF_REFRACTION"}:
        return "uncertain"
    if node.type == "BSDF_PRINCIPLED":
        for key, default, compare in (("Transmission Weight", 0.0, lambda v: v > 0),
                                       ("Alpha", 1.0, lambda v: v < 1)):
            socket = node.inputs.get(key)
            if socket is not None and (socket.is_linked or compare(socket.default_value)):
                return "uncertain"
        return "opaque"
    if node.type in {"MIX_SHADER", "ADD_SHADER"}:
        sockets = list(node.inputs)[1:] if node.type == "MIX_SHADER" else list(node.inputs)
        if node.type == "MIX_SHADER":
            fac = node.inputs[0]
            if not fac.is_linked and fac.default_value in (0, 1):
                sockets = [sockets[int(fac.default_value)]]
        kinds = [_surface_kind(link.from_node, seen)
                 for socket in sockets for link in socket.links]
        if kinds and all(k == "transparent" for k in kinds):
            return "transparent"
        if "transparent" in kinds or "uncertain" in kinds:
            return "uncertain"
    return "opaque"


def camera_surface_kind(obj):
    """Return ignored, opaque or uncertain; don't reinterpret physical obstacle roles."""
    if not getattr(obj, "visible_camera", True):
        return "ignored"
    materials = list(getattr(getattr(obj, "data", None), "materials", ()) or ())
    if not materials:
        return "opaque"
    kinds = []
    for material in materials:
        output = _output(material)
        if output is None:
            kinds.append("opaque")
            continue
        surface = output.inputs.get("Surface")
        volume = output.inputs.get("Volume")
        if surface is not None and not surface.is_linked and volume is not None and volume.is_linked:
            kinds.append("transparent")  # a medium boundary is not an opaque surface
        elif surface is not None and surface.is_linked:
            kinds.append(_surface_kind(surface.links[0].from_node, set()))
        else:
            kinds.append("opaque")
    if kinds and all(k == "transparent" for k in kinds):
        return "ignored"
    if any(k in {"transparent", "uncertain"} for k in kinds):
        return "uncertain"
    return "opaque"
