"""Realize an authored XBot pose and optional scene or bone attachments.

The session owns all generated objects. The existing full transaction protects
replacements, including transitions from an unplaced actor and checkpoint undo.
"""

import gzip
import json
import math

import bpy
from mathutils import Euler, Matrix, Quaternion

from ..protocol import number


def _geometry(path):
    # Data only. No external references, libraries, drivers or scripts.
    with gzip.open(path, "rb") as stream:
        raw = stream.read((16 << 20) + 1)
    if len(raw) > 16 << 20:
        raise ValueError("Prop exceeds the v1 size limit")
    data = json.loads(raw)
    materials = data["materials"]
    if data["version"] != 1 or not 0 < len(materials) <= 256:
        raise ValueError("Invalid prop version or material count")
    for rgb, metallic, roughness in materials:
        if len(rgb) != 3 or not all(number(x) and 0 <= x <= 1 for x in (*rgb, metallic, roughness)):
            raise ValueError("Invalid prop material")
    vertices, faces, styles = [], [], []
    for part in data["parts"]:
        offset = len(vertices)
        points = part["vertices"]
        index, smooth = part["material"], part["smooth"]
        if type(index) is not int or not 0 <= index < len(materials) or type(smooth) is not bool:
            raise ValueError("Invalid prop surface")
        if not all(len(v) == 3 and all(map(number, v)) for v in points):
            raise ValueError("Invalid prop vertices")
        vertices.extend(points)
        for face in part["faces"]:
            if (len(face) < 3 or not all(type(i) is int and 0 <= i < len(points) for i in face)
                    or len(set(face)) != len(face)):
                raise ValueError("Invalid prop face")
            faces.append([offset + i for i in face])
            styles.append((index, smooth))
    if not faces:
        raise ValueError("Empty prop")
    return vertices, faces, styles, materials


def _remove(actor, obj):
    # Only undo joints still in the supplied grip. Preserve later hand edits.
    for key, (original, applied) in json.loads(obj.get("pb_grip", "{}")).items():
        joint = actor.joints[key]
        if abs(joint.matrix_basis.to_quaternion().dot(Quaternion(applied))) > 1 - 1e-6:
            joint.rotation_mode = "QUATERNION"
            joint.rotation_quaternion = original
    mesh = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if not mesh.users:
        materials = list(mesh.materials)
        bpy.data.meshes.remove(mesh)
        for mat in materials:
            if not mat.users:
                bpy.data.materials.remove(mat)


def _attach(owner, actor, name, binding, geometry):
    vertices, faces, styles, materials = geometry
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    for rgb, metallic, roughness in materials:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.diffuse_color = (*rgb, 1)
        shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = mat.diffuse_color
        shader.inputs["Metallic"].default_value = metallic
        shader.inputs["Roughness"].default_value = roughness
        mesh.materials.append(mat)
    for poly, (index, smooth) in zip(mesh.polygons, styles):
        poly.material_index = index
        poly.use_smooth = smooth
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj["pb_prop"] = name
    owner.objects.link(obj)
    grip = binding.get("joints")
    if grip:
        original = {k: list(actor.joints[k].matrix_basis.to_quaternion()) for k in grip}
        actor._apply_pose({"joints": grip}, ground=False, first=False)
        obj["pb_grip"] = json.dumps({
            k: (original[k], list(actor.joints[k].rotation_quaternion)) for k in grip
        })
    if "location" in binding:
        obj.location = binding["location"]
        return

    bone = actor.joints[binding["joint"]]
    obj.parent = actor.rig
    obj.parent_type = "BONE"
    obj.parent_bone = bone.name
    bpy.context.view_layer.update()
    # Mesh coordinates are in metres relative to the bone head. Blender's
    # default parent is at the tail and can include the imported rig scale.
    transform = actor.rig.matrix_world @ bone.matrix
    head = Matrix.LocRotScale(transform.translation, transform.to_quaternion(), None)
    rotation = Euler(tuple(map(math.radians, binding["rotation_deg"]))).to_matrix().to_4x4()
    local = Matrix.Translation(binding["offset_m"]) @ rotation
    obj.matrix_parent_inverse = obj.matrix_world.inverted() @ head @ local
    # A viewport-hidden mesh has no evaluated parent transform. Hide it last.
    if not actor.placed:
        obj["pb_visibility"] = [0, 0]
        obj.hide_render = obj.hide_viewport = True


def apply_preset(actor, config, preset=None, props=None, *, owner=None):
    """Apply independent pose and prop selections in one actor transaction."""
    if owner is None:
        owner = actor.owner
    current = {obj["pb_prop"]: obj for obj in owner.objects if obj.get("pb_prop")}
    requested = list(current) if props is None else list(props)
    bindings = config["prop_bindings"]
    pose = config["pose_presets"][preset] if preset is not None else None
    attached = [bindings[k] for k in requested if "joint" in bindings[k]]
    if ((pose or attached) and (actor is None or actor.kind != "mixamo")
            or (pose and pose["actor"] != config["actor"])
            or any(b["actor"] != config["actor"] for b in attached)):
        raise ValueError("Preset does not match the installed rig")

    # Rebind after a complete pose replacement so the stored pre-grip joints
    # belong to the new pose. Prop-only changes preserve every other transform.
    rebind = {key for key in current if pose and "joint" in bindings[key]}
    add = [key for key in requested if key in rebind or key not in current]
    geometry = {key: _geometry(config["prop_files"][key]) for key in add}
    for key, obj in current.items():
        if key in rebind or key not in requested:
            _remove(actor, obj)
    if pose:
        if not actor.placed:
            actor._reveal()
            del actor.mount["pb_unplaced"]
        actor.mount.location = pose["location"]
        actor.mount.rotation_euler = (0, 0, math.radians(pose["yaw_deg"]))
        joints = dict.fromkeys(actor.joints, (0, 0, 0))
        joints.update(pose["joints"])
        actor._apply_pose({"joints": joints}, ground=False, first=False)
        actor.mount["support_z"] = actor._lowest_z()
    for key in add:
        _attach(owner, actor, key, bindings[key], geometry[key])
    bpy.context.view_layer.update()
    result = {"applied": True, "props": requested}
    if pose:
        result["preset"] = preset
    return result
