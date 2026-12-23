"""Session-owned subject. No model loading or prompting outside declared assets."""

from physbooth.profiling import span as _timed
import json
import math
import os
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector
import numpy as np

from ..catalog import SceneError
from ..protocol import number
from ..pose import BODY
from .rig_profiles import MIXAMO_BONES, rig_components, rig_kind
from .lighting_devices import DEVICE_ID
from .scene_geometry import SceneGeometry
from .studio import mannequin

ANCHORS = dict(head="head", chest="spine3", waist="pelvis")
for side in ("left_", "right_"):
    for key, joint in (
        ("shoulder", "shoulder"),
        ("knee", "knee"),
        ("hand", "wrist"),
        ("foot", "ankle"),
    ):
        ANCHORS[side + key] = side + joint


def _blue_ybot(components):
    # Match XBot's darker joint tint and polished finish on the private copy.
    colors = {"Alpha_Surface": (0.32, 0.68, 0.95), "Alpha_Joints": (0.128, 0.272, 0.38)}
    for obj in components:
        part = obj.name.split(".")[0]
        if obj.type != "MESH" or part not in colors:
            continue
        for material in obj.data.materials:
            if not material or not material.use_nodes:
                continue
            for node in material.node_tree.nodes:
                if node.type != "BSDF_PRINCIPLED":
                    continue
                base = node.inputs["Base Color"]
                if not base.is_linked:
                    color = (*colors[part], base.default_value[3])
                    base.default_value = color
                    material.diffuse_color = color
                if part == "Alpha_Joints":
                    node.inputs["Metallic"].default_value = 0.6
                    node.inputs["Roughness"].default_value = 0.2


@_timed("actor.load")
def _import_rig(owner, config):
    smpl = config["actor"] == "smplx"
    if smpl:
        directory = os.environ.get("PHYSBOOTH_SMPLX_DATA")
        if not directory:
            raise ValueError(
                "Set PHYSBOOTH_SMPLX_DATA to the SMPL-X add-on data directory"
            )
        file = Path(directory) / "smplx_model_20230302.blend"
    else:
        file = Path(config["actor_file"])
    before = set(bpy.data.objects)
    with bpy.data.libraries.load(str(file), link=False) as (source, dest):
        dest.objects = ["SMPLX-mesh-neutral"] if smpl else list(source.objects)
    objects = [obj for obj in bpy.data.objects if obj not in before]
    rigs = [
        obj
        for obj in objects
        if obj.type == "ARMATURE" and (smpl or rig_kind(obj) in ("genesis9", "mixamo"))
    ]
    if len(rigs) != 1:
        raise ValueError(
            "Expected one supported rig (Genesis 9, Mixamo or canonical SMPL-X)"
        )
    rig = rigs[0]
    kind = "smplx" if smpl else rig_kind(rig)
    components = objects if smpl else rig_components(objects, rig)
    if kind == "mixamo":
        # The Bot assets ship with a keyed Mixamo clip. Disconnect it only on
        # the appended armature so frame changes cannot overwrite SDK poses.
        rig.animation_data_clear()
        if config["actor"] == "YBot":
            _blue_ybot(components)
        for bone in rig.pose.bones:
            bone.matrix_basis = Matrix.Identity(4)
    for obj in components:
        if obj.type in {"MESH", "ARMATURE", "CURVES", "EMPTY", "CURVE"}:
            owner.objects.link(obj)
    if rig.parent or (
        rig.animation_data
        and (rig.animation_data.action or rig.animation_data.nla_tracks)
    ):
        raise ValueError("Expected an unparented static armature")
    rig["pb_kind"] = kind
    return rig


def _vec(values, n=3):
    if (
        not isinstance(values, (tuple, list))
        or len(values) != n
        or not all(map(number, values))
    ):
        raise ValueError(f"Expected {n} finite coordinates")
    return Vector(values)


class Actor:
    @_timed("actor.bind")
    def __init__(self, owner, config, *, fresh, geometry=None):
        self.owner = owner
        self.foot_vertices = None
        self.correction = config["correction"]
        self.scene = bpy.context.scene
        self.geometry = geometry or SceneGeometry(self.scene, owner, config.get("collision_rules", []))
        if fresh:
            if config["actor"] == "mannequin":
                self.rig = mannequin(owner)
                self.rig["pb_kind"] = "mannequin"
            else:
                self.rig = _import_rig(owner, config)
            self.mount = bpy.data.objects.new("Subject Placement", None)
            self.mount["pb_mount"] = True
            owner.objects.link(self.mount)
            self.rig.parent = self.mount
        else:
            self.rig = next(obj for obj in owner.objects if obj.get("pb_kind"))
            self.mount = next(obj for obj in owner.objects if obj.get("pb_mount"))
        self.kind = self.rig["pb_kind"]
        if self.kind == "mannequin":
            self.joints = {o["pb_joint"]: o for o in owner.objects if o.get("pb_joint")}
        else:
            mapping = {key: key for key in ["pelvis", *BODY]}
            if self.kind == "genesis9":
                mapping = json.loads(
                    (Path(__file__).parents[1] / "profiles/genesis9.json").read_text()
                )["bone_map"]
            elif self.kind == "mixamo":
                mapping = MIXAMO_BONES
            self.joints = {
                key: self.rig.pose.bones[bone]
                for key, bone in mapping.items()
                if bone in self.rig.pose.bones
            }
        if fresh:
            bpy.context.view_layer.update()
            if self.kind in ("genesis9", "mixamo"):
                # Rotate about the mount's Y axis, even for Y-up imported rigs.
                upstage = self.rig.matrix_local.to_quaternion().inverted() @ Vector(
                    (0, 1, 0)
                )
                for side, sign in (("left_", 1), ("right_", -1)):
                    joint = self.joints[side + "shoulder"]
                    axis = joint.bone.matrix_local.to_quaternion().inverted() @ upstage
                    joint.rotation_mode = "QUATERNION"
                    joint.rotation_quaternion = Quaternion(
                        axis, sign * math.radians(76)
                    )
            if config.get("initial_placement") == "deferred":
                # Keep the rig available for schemas and lifting. Suspend only
                # its geometry, before any lights or retarget proxy are added.
                self.mount["pb_unplaced"] = True
                for obj in owner.objects:
                    if obj.type in {"MESH", "CURVE", "CURVES"}:
                        obj["pb_visibility"] = [int(obj.hide_render), int(obj.hide_viewport)]
                        obj.hide_render = obj.hide_viewport = True
                bpy.context.view_layer.update()
                return
            try:
                self.place_default()
            except (TypeError, ValueError) as exc:
                raise SceneError(
                    "DEFAULT_SUPPORT_FAILED",
                    "Check the camera's support mark and visible floor, or select another camera",
                ) from exc

    @_timed("actor.support")
    def _support(self, uv):
        u, v = _vec(uv, 2)
        if not (0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError("target_uv must lie in [0,1]")
        camera = self.scene.camera
        _, br, bl, tl = camera.data.view_frame(scene=self.scene)
        ray = camera.matrix_world.to_quaternion() @ (bl + (br - bl) * u + (tl - bl) * v)
        ray.normalize()
        return self._upward_hit(camera.matrix_world.translation.copy(), ray)

    def collision_meshes(self, rig=None):
        return self.geometry.obstacles(rig if rig is not None else self.rig)

    def _upward_hit(self, origin, ray):
        hit = self.geometry.support_hit(origin, ray, epsilon=0.001)
        if hit is None:
            raise ValueError("No visible upward support along this ray")
        return hit[1]

    def place_default(self):
        anchor = self.scene.camera.get("pb_default_support_xyz")
        if self.scene.get("pb_studio"):
            point = Vector((0, 0, 0))
        elif anchor is not None:
            # A foreground counter can hide the floor from every viewfinder ray.
            # Verify the authored mark against live geometry, including any
            # obstruction above it. A stale mark must not snap to a different level.
            mark = _vec(tuple(anchor))
            point = self._upward_hit(mark + Vector((0, 0, 1.9)), Vector((0, 0, -1)))
            if abs(point.z - mark.z) > 0.05:
                raise ValueError(
                    "Default support is obstructed or no longer at its marked height"
                )
        else:
            for uv in [
                (0.5, 0.06),
                (0.4, 0.07),
                (0.6, 0.07),
                (0.3, 0.04),
                (0.7, 0.04),
                (0.5, 0.2),
            ]:
                try:
                    point = self._support(uv)
                    break
                except ValueError:
                    continue
            else:
                raise ValueError(
                    "No default support found. Load an empty scene or select another camera."
                )
        delta = self.scene.camera.matrix_world.translation - point
        self.mount.location = point
        self.mount.rotation_euler.z = math.atan2(delta.x, -delta.y)
        self._ground(point.z)

    def _lowest_z(self, rig=None):
        # Evaluated vertices, including shoes, with curve/hair helpers excluded.
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        low = math.inf
        for obj in rig.children if rig is not None else self.owner.objects:
            if (
                obj.type != "MESH"
                or (obj.hide_render and rig is None)
                or obj.get("pb_prop")
                or obj.get(DEVICE_ID)
            ):
                continue
            ev = obj.evaluated_get(graph)
            coords = np.empty((len(ev.data.vertices), 3), dtype=np.float32)
            if len(coords):
                ev.data.vertices.foreach_get("co", coords.ravel())
                axis = np.array(ev.matrix_world[2], dtype=np.float32)
                low = min(low, float((coords @ axis[:3]).min() + axis[3]))
        if not math.isfinite(low):
            raise ValueError("Actor has no visible evaluated mesh")
        return low

    @_timed("actor.ground")
    def _ground(self, z, *, rig=None, max_shift=None):
        low = self._lowest_z(rig)
        if max_shift is not None and abs(z - low) > max_shift:
            return False
        self.mount.location.z += z - low
        self.mount["support_z"] = float(z)
        bpy.context.view_layer.update()
        return True

    @property
    def placed(self):
        return not self.mount.get("pb_unplaced", False)

    def _reveal(self):
        # Executed inside the worker transaction. Rollback and checkpoints
        # restore the visibility flags together with the placement marker.
        for obj in self.owner.objects:
            if "pb_visibility" in obj:
                render, viewport = obj["pb_visibility"]
                obj.hide_render, obj.hide_viewport = bool(render), bool(viewport)
                del obj["pb_visibility"]
        bpy.context.view_layer.update()

    def _begin_placement(self, pose):
        self._reveal()
        if pose.get("smplx", {}).get("translation") is not None:
            # A lifted pelvis is already positioned in world coordinates.
            return
        if "target_uv" not in pose:
            # Local-only poses need a reference, but only on first use.
            self.place_default()
        elif "smplx" in pose:
            # A translation-free canonical pose keeps the previous pelvis
            # height. Establish that height at the requested support instead.
            point = self._support(pose["target_uv"])
            self.mount.location = point
            self._ground(point.z)

    def set_pose(self, pose, *, ground=True):
        first = not self.placed
        if first:
            if not ground:
                raise ValueError("Initial staging requires actor placement permission")
            self._begin_placement(pose)
        result = self._apply_pose(pose, ground=ground, first=first)
        if first:
            if "support_z" not in self.mount:
                # A free pose can intentionally have no nearby support.
                self.mount["support_z"] = self._lowest_z()
            del self.mount["pb_unplaced"]
        return result

    def _apply_pose(self, pose, *, ground, first):
        if "smplx" in pose:
            from .realization import realize

            return realize(self, pose)
        allowed = {
            "target_uv",
            "yaw_deg",
            "joints",
            "body_pose",
            "anatomical",
            "collision",
        }
        if not pose or set(pose) - allowed:
            raise ValueError("Invalid pose fields")
        changes = pose.get("joints", {})
        if not isinstance(changes, dict) or set(changes) - self.joints.keys():
            raise ValueError("Unknown joint for this rig")
        if not number(pose.get("yaw_deg", 0)):
            raise ValueError("Expected yaw_deg in degrees")
        if any(
            type(pose.get(key, False)) is not bool
            for key in ("anatomical", "collision")
        ):
            raise ValueError("Correction flags must be boolean")
        if self.kind != "smplx" and (
            "body_pose" in pose or pose.get("anatomical") or pose.get("collision")
        ):
            raise ValueError("body_pose and solver flags require the SMPL-X adapter")
        if "target_uv" in pose:
            point = self._support(pose["target_uv"])
            self.mount.location = point
            self.mount["support_z"] = point.z
        if "yaw_deg" in pose or (first and "target_uv" in pose):
            delta = self.scene.camera.matrix_world.translation - self.mount.location
            self.mount.rotation_euler.z = math.atan2(delta.x, -delta.y) + math.radians(
                pose.get("yaw_deg", 0)
            )
        if "body_pose" in pose:
            if (
                changes
                or not isinstance(pose["body_pose"], list)
                or len(pose["body_pose"]) != 21
            ):
                raise ValueError(
                    "Expected 21 SMPL-X axis-angle triples and no joint overrides"
                )
            for key, rv in zip(BODY, pose["body_pose"]):
                joint, vec = self.joints[key], _vec(rv)
                joint.rotation_mode = "QUATERNION"
                joint.rotation_quaternion = (
                    Quaternion(vec) if vec.length else Quaternion()
                )
        for key, angles in changes.items():
            joint = self.joints[key]
            joint.rotation_mode = "QUATERNION"
            joint.rotation_quaternion = Euler(
                tuple(math.radians(x) for x in _vec(angles))
            ).to_quaternion()
        if ground:
            self._ground(self.mount["support_z"])
        if pose.get("collision"):
            from .utils.collision_solver import CollisionSolver

            CollisionSolver(self.rig).resolve(scene_meshes=self.collision_meshes())
        if pose.get("anatomical"):
            from .utils.anatomical import GeometricElbowResolver

            GeometricElbowResolver().resolve(self.rig)
        if ground and (pose.get("anatomical") or pose.get("collision")):
            self._ground(self.mount["support_z"])
        return {"applied": True}

    def anchors(self):
        if not self.placed:
            return {}
        bpy.context.view_layer.update()

        def world(key):
            bone = self.joints[key]
            if self.kind == "mannequin":
                return bone.matrix_world.translation.copy()
            return self.rig.matrix_world @ bone.head

        points = {key: world(joint) for key, joint in ANCHORS.items()}
        points["head"].z += 0.095
        points["mesh_centroid"] = points["bbox_centroid"] = points["waist"]
        q = self.mount.matrix_world.to_quaternion()
        if "pb_body_orientation" in self.mount:
            q = q @ Quaternion(Vector(self.mount["pb_body_orientation"]))
        return {
            key: dict(
                position=point,
                armature_world_rot=q,
                gazing_dir_world=q @ Vector((0, -1, 0)),
            )
            for key, point in points.items()
        }
