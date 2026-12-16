"""Resolve requested portable light positions before the worker commits an action."""

import math

import bpy
from mathutils import Vector

from .lighting_collision import CLEARANCE, Obstacles
from .lighting_devices import DEVICE_KIND, ENABLED, enumerate_devices
from .lighting_reflectors import panel_frame, panel_rotation
from .lighting_tools import aim_matrix
from ..profiling import span

ACTIONS = {
    "set_light",
    "set_reflector",
    "set_black_flag",
    "apply_lighting_preset",
    "control_light_group",
}
_FOOTPRINT_SCALE = 0.90  # allow small edge overlaps without altering optics
_MAX_AZ = math.radians(15)
_MAX_EL = math.radians(10)
_SKIN = 0.0001  # keep the accepted transform outside the contact plane


class PlacementBlocked(ValueError):
    pass


def _shape(obj):
    if obj.type != "LIGHT":
        return (
            Vector((obj.scale.x * _FOOTPRINT_SCALE, obj.scale.y, obj.scale.z * _FOOTPRINT_SCALE))
            * 0.5
        )
    lamp = obj.data
    if lamp.type == "AREA":
        height = lamp.size_y if lamp.shape in {"RECTANGLE", "ELLIPSE"} else lamp.size
        return Vector((lamp.size * _FOOTPRINT_SCALE, height * _FOOTPRINT_SCALE, 0.02)) * 0.5
    return max(0.05, lamp.shadow_soft_size) * _FOOTPRINT_SCALE


def _angles(direction, basis):
    right, forward, up = basis
    return (
        math.atan2(direction.dot(right), direction.dot(forward)),
        math.asin(max(-1.0, min(1.0, direction.dot(up)))),
    )


def _direction(az, el, basis):
    right, forward, up = basis
    return (
        (right * math.sin(az) + forward * math.cos(az)) * math.cos(el) + up * math.sin(el)
    ).normalized()


class Request:
    def __init__(self, manager, key, obj):
        self.key, self.obj = key, obj
        self.target = obj.location.copy()
        self.size = _shape(obj)
        self.rotation = obj.matrix_basis.to_quaternion()
        self.orient = lambda d: self.rotation
        lights = manager._light_manager
        if obj[DEVICE_KIND] == "reflector":
            frame, angles = panel_frame(obj)
            self.pivot = Vector(frame["pivot"])
            self.basis = tuple(Vector(frame[k]) for k in ("right", "forward", "up"))
            self.orient = lambda d: panel_rotation(d, *self.basis[1:], angles)
        elif obj[DEVICE_KIND] == "emitter":
            self.pivot = lights.get_effective_group_pivot()
            self.basis = lights._get_active_group_basis()
            if lights.get_light_auto_aim_pivot(obj):
                self.orient = lambda d: aim_matrix(-d).to_quaternion()
        else:
            # A flag is specified in world coordinates, including its orientation.
            # An actor-free session can still deploy flags from the camera.
            if manager.actor_placed:
                manager._update_smpl_joint_cache()
                self.pivot = manager._get_cached_joint_position("head")
            else:
                self.pivot = manager.camera_wrapper.camera_obj.matrix_world.translation
            self.basis = (Vector((1, 0, 0)), Vector((0, -1, 0)), Vector((0, 0, 1)))
        arm = self.target - self.pivot
        self.radius = arm.length
        self.direction = arm.normalized()
        self.az, self.el = _angles(self.direction, self.basis)

    def bounds(self):
        radius = self.size if isinstance(self.size, float) else self.size.length
        # Include every allowed slide and any rotation of the inflated panel.
        margin = radius + 2 * CLEARANCE + self.radius * (_MAX_AZ + _MAX_EL)
        pad = Vector((margin,) * 3)
        low = Vector([min(a, b) for a, b in zip(self.pivot, self.target)])
        high = Vector([max(a, b) for a, b in zip(self.pivot, self.target)])
        return low - pad, high + pad

    def slides(self, normal):
        # Project the remaining radial motion onto the contact plane, as for a
        # camera slide. Recast each candidate from the pivot to avoid tunnelling.
        tangent = self.direction - normal * self.direction.dot(normal)
        if tangent.length > 1e-5:
            az, el = _angles(tangent.normalized(), self.basis)
            da = math.remainder(az - self.az, math.tau)
            da = max(-_MAX_AZ, min(_MAX_AZ, da))
            de = max(-_MAX_EL, min(_MAX_EL, el - self.el))
        else:
            da, de = _MAX_AZ, 0.0
        # An edge can be cleared on either side, or over its top.
        for a, e in ((da, de), (-da, -de), (0.0, _MAX_EL if de <= 0 else -_MAX_EL)):
            el = max(-math.pi / 2, min(math.pi / 2, self.el + e))
            yield _direction(self.az + a, el, self.basis)

    def attempt(self, obstacles, direction, rotation):
        hit = obstacles.sweep(self.pivot, direction, self.radius, rotation, self.size)
        distance = hit.distance - _SKIN if hit else self.radius
        if distance <= CLEARANCE:
            return None, hit
        position = self.pivot + direction * distance
        # The pivot can be inside the subject. Only the final footprint must
        # clear the subject; never disable the actor in the dependency graph.
        body = obstacles.sweep(position, direction, 0.0, rotation, self.size, actor=True)
        if body:
            return None, body
        return (position, rotation, distance), hit

    def solve(self, obstacles, log):
        solution, hit = self.attempt(obstacles, self.direction, self.rotation)
        method = "radial" if hit else "direct"
        if hit and (not solution or solution[2] < self.radius * 0.5):
            for direction in self.slides(hit.normal):
                option, _ = self.attempt(obstacles, direction, self.orient(direction))
                if option and (
                    not solution
                    or (option[0] - self.target).length < (solution[0] - self.target).length - _SKIN
                ):
                    solution, method = option, "slide"
        report = dict(
            device_id=self.key,
            requested_position=list(self.target),
            requested_distance_m=self.radius,
            placement_limited=bool(hit),
            obstacle=hit.name if hit else None,
        )
        if solution is None:
            log.append(dict(report, method="blocked", placement_limited=True))
            raise PlacementBlocked("No clear position for portable lighting")
        position, rotation, distance = solution
        if hit:
            self.obj.location = position
            if method == "slide":
                if self.obj.rotation_mode == "QUATERNION":
                    self.obj.rotation_quaternion = rotation
                else:
                    self.obj.rotation_euler = rotation.to_euler(self.obj.rotation_mode)
        else:
            position = self.target
        az, el = _angles((position - self.pivot).normalized(), self.basis)
        log.append(
            dict(
                report,
                method=method,
                actual_position=list(position),
                actual_distance_m=distance,
                target_error_m=(position - self.target).length,
                azimuth_delta_deg=math.degrees(math.remainder(az - self.az, math.tau)),
                elevation_delta_deg=math.degrees(el - self.el),
            )
        )


@span("lighting.placement")
def resolve(manager, action, args, before, log):
    # Skip purely photometric changes. Only the addressed devices may move.
    if action == "control_light_group" and not any(
        args.get(k)
        for k in ("distance_delta", "horizontal_angle_delta", "vertical_angle_delta", "scale_delta")
    ):
        return
    bpy.context.view_layer.update()
    requests = []
    for key, obj in enumerate_devices(manager._get_current_collection()).items():
        if not obj[ENABLED]:
            continue
        if action in {"apply_lighting_preset", "control_light_group"}:
            if obj[DEVICE_KIND] != "emitter":
                continue
        elif key != args["device_id"]:
            continue
        elif before.get("lighting.deployment", {}).get(key, (None, False))[
            1
        ] and not args.keys() & {
            "size",
            "width",
            "height",
            "position",
            "rotation_euler",
            "distance",
            "azimuth",
            "elevation",
            "yaw",
            "pitch",
            "roll",
            "pivot_point",
        }:
            continue
        requests.append(Request(manager, key, obj))
    if not requests:
        return
    lows, highs = zip(*(r.bounds() for r in requests))
    lo = [min(axis) for axis in zip(*lows)]
    hi = [max(axis) for axis in zip(*highs)]
    obstacles = Obstacles(manager, lo, hi)
    for r in requests:
        r.solve(obstacles, log)
    bpy.context.view_layer.update()
    manager._refresh_collection_context(manager._current_collection_name)
