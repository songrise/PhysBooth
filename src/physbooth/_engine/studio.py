"""Small dependency-free Cycles fixture. Units are metres."""

import bpy
from mathutils import Vector


def material(name, rgba, metallic=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = rgba
    shader.inputs["Metallic"].default_value = metallic
    return mat


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Studio world")
    scene.world.color = (0.035, 0.04, 0.05)
    scene.render.resolution_x, scene.render.resolution_y = 960, 640
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new("MainCamera", bpy.data.cameras.new("Portrait"))
    scene.collection.objects.link(camera)
    camera.location = (0, -4.4, 1.3)
    camera.rotation_euler = (
        (Vector((0, 0, 0.94)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    )
    camera.data.lens = 48
    scene.camera = camera
    for name, location, scale, color in [
        ("Floor", (0, 0, -0.02), (7, 7, 0.02), (0.18, 0.19, 0.22, 1)),
        ("Slate", (0, 2.7, 2), (7, 0.05, 3), (0.075, 0.12, 0.17, 1)),
        ("Panel", (-1.6, 2.5, 2), (0.12, 0.09, 2), (0.62, 0.29, 0.12, 1)),
    ]:
        bpy.ops.mesh.primitive_cube_add(location=location, scale=scale)
        obj = bpy.context.object
        obj.name = name
        obj.data.materials.append(material(name, color))
    for name, loc, power, color in [
        ("Window", (-2.5, -2.6, 3.4), 220, (1, 0.82, 0.67)),
        ("Edge", (1.4, 1.5, 2.6), 120, (0.68, 0.84, 1)),
    ]:
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size, data.color = power, 2.5, color
        obj = bpy.data.objects.new(name, data)
        obj.location = loc
        obj.rotation_euler = (
            (Vector((0, 0, 1)) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )
        scene.collection.objects.link(obj)
    return scene


def mannequin(owner):
    """Build an articulated joint hierarchy with ellipsoid links."""
    enamel = material("Teal enamel", (0.045, 0.32, 0.335, 1), 0.28)
    rubber = material("Joint", (0.028, 0.043, 0.059, 1))
    brass = material("Brass", (0.79, 0.35, 0.08, 1), 0.45)
    root = bpy.data.objects.new("Mannequin", None)
    owner.objects.link(root)
    joints = {}

    def link(key, parent, pivot, center, radius, surface=enamel):
        joint = bpy.data.objects.new(key, None)
        owner.objects.link(joint)
        joint.parent = joints[parent] if parent else root
        joint.location = pivot
        joint["pb_joint"] = key
        joints[key] = joint
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=18)
        obj = bpy.context.object
        for coll in list(obj.users_collection):
            coll.objects.unlink(obj)
        owner.objects.link(obj)
        obj.parent, obj.location, obj.scale = joint, center, radius
        obj.data.materials.append(surface)
        for face in obj.data.polygons:
            face.use_smooth = True

    link("pelvis", None, (0, 0, 0.90), (0, 0, 0.01), (0.167, 0.112, 0.125))
    link("spine1", "pelvis", (0, 0, 0.09), (0, 0, 0.06), (0.135, 0.09, 0.12), rubber)
    link("spine3", "spine1", (0, 0, 0.13), (0, 0, 0.12), (0.204, 0.118, 0.21))
    link("neck", "spine3", (0, 0, 0.28), (0, 0, 0.045), (0.065, 0.065, 0.095), rubber)
    link("head", "neck", (0, 0, 0.085), (0, -0.02, 0.105), (0.115, 0.114, 0.152))
    link("visor", "head", (0, -0.112, 0.12), (0, 0, 0), (0.095, 0.033, 0.037), brass)
    for prefix, d in (("left_", 1), ("right_", -1)):
        link(
            prefix + "hip",
            "pelvis",
            (d * 0.092, 0, 0),
            (0, 0, -0.201),
            (0.084, 0.092, 0.23),
        )
        link(
            prefix + "knee",
            prefix + "hip",
            (0, 0, -0.42),
            (0, 0, -0.18),
            (0.064, 0.072, 0.21),
        )
        link(
            prefix + "ankle",
            prefix + "knee",
            (0, 0, -0.39),
            (0, -0.058, -0.025),
            (0.072, 0.139, 0.065),
            rubber,
        )
        link(
            prefix + "shoulder",
            "spine3",
            (d * 0.218, 0, 0.2),
            (0, 0, -0.14),
            (0.061, 0.066, 0.174),
        )
        link(
            prefix + "elbow",
            prefix + "shoulder",
            (0, 0, -0.29),
            (0, 0, -0.115),
            (0.052, 0.056, 0.154),
        )
        link(
            prefix + "wrist",
            prefix + "elbow",
            (0, 0, -0.26),
            (0, 0, -0.07),
            (0.047, 0.044, 0.099),
            rubber,
        )
    return root
