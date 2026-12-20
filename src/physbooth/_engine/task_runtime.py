"""Bind a task to the realized state of a single private Blender session."""

import math

from . import (
    camera_exposure as exposure,
    camera_flash as flash,
    camera_exposure_motion as motion,
)
from .camera_controls import shutter_seconds, validate_focal
from .lighting_devices import DEVICE_ID, DEVICE_KIND, ENABLED, enumerate_devices
from ..errors import RequestError
from ..permissions import schemas, prepare_action, preset_ids, joint_field
from ..tasks import Task, ObservationPolicy
from ..optics import RX_LENS, aperture_at, linked_aperture
from ..white_balance import neutral


def _same(a, b):
    if a is None or b is None:
        return a is b
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, tuple):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        return math.isclose(a, b, abs_tol=1e-6, rel_tol=1e-6)
    return a == b


def _transform(obj):
    # Local transforms exclude inherited motion. Camera and actor mounts have no parent.
    return (
        tuple(obj.location),
        tuple(obj.matrix_basis.to_quaternion()),
        tuple(obj.scale),
    )


def _in_range(value, bounds):
    return bounds[0] - 1e-5 <= value <= bounds[1] + 1e-5


class TaskRuntime:
    def __init__(self, session):
        self.session = session
        cfg = session.config
        self.retarget = bool(cfg.get("retargeter"))
        self.kit = cfg["equipment"]
        self.obs = ObservationPolicy(cfg["observation"])
        self.usage = dict(
            steps=0, captures=0, metering_queries=0, checkpoints=0, camera_travel_m=0.0
        )
        self.task = Task.parse("joint")
        self.generation = 0
        self.start = self.usage.copy()

    @property
    def manager(self):
        return self.session.manager

    @property
    def scene(self):
        return self.manager.scene_manager.scene

    def devices(self):
        return enumerate_devices(self.manager._get_current_collection())

    def deployed(self):
        return {
            k: dict(
                type=o.data.type.lower()
                if o[DEVICE_KIND] == "emitter"
                else o[DEVICE_KIND],
                enabled=bool(o[ENABLED]),
            )
            for k, o in self.devices().items()
        }

    def context(self):
        actor = self.manager.actor
        return (
            self.task,
            self.obs,
            self.kit,
            actor.kind if actor else None,
            sorted(actor.joints) if actor else [],
            self.deployed(),
        )

    def tools(self):
        return schemas(*self.context(), retarget=self.retarget, placed=self.manager.actor_placed,
                       presets=self.session.config.get("pose_presets"),
                       props=self.session.config.get("prop_bindings"))

    def task_usage(self):
        return {k: v - self.start[k] for k, v in self.usage.items()}

    def record_usage(self, **counts):
        for key, value in counts.items():
            self.usage[key] += value

    def initialize(self):
        scene = self.scene
        init = self.kit["initial"]
        state = exposure.read_state(scene)
        state.update(mode=init["mode"], iso=init["iso"], nd_stops=0, diffusion_filter=None)
        state["white_balance"] = init.get("white_balance", neutral())
        if "aperture" in init:
            state["f_stop"] = init["aperture"]
        if "shutter" in init:
            state["shutter_seconds"] = shutter_seconds(init["shutter"])
        if "focal_length_mm" in init:
            scene.camera.data.lens = init["focal_length_mm"]
        linked = linked_aperture(self.kit["settings"]["lens"], scene.camera.data.lens)
        if linked is not None:
            state["f_stop"] = linked
        exposure.write_state(scene, state)
        self.manager.camera_wrapper.sync()
        self.manager.enforce_zoom_focus_limit()
        self.session.run_actions(self.session.config["initial_state"], setup=True)
        self.activate(Task.parse(self.session.config["task"]), initial=True)

    def activate(self, task, *, initial=False):
        scene = self.scene
        api = self.session.api
        if task.ambient_only and (
            flash.read_state(scene)["enabled"]
            or any(d["enabled"] for d in self.deployed().values())
        ):
            raise ValueError(
                "Turn off portable devices and flash before entering available_light"
            )
        modes = task.modes(self.kit["camera"]["modes"])
        if not modes:
            raise ValueError("No camera mode satisfies this task and equipment")
        state = exposure.read_state(scene)
        # At the first fixed-exposure boundary, freeze an achieved exposure,
        # not the sensor calibration placeholder. Later transitions use the live state.
        if (
            initial
            and state["mode"] not in modes
            and "M" in modes
            and state["metered_ev100"] is None
        ):
            api._refresh_implicit_meter()
        if state["mode"] not in modes:
            exposure.set_mode(scene, "M" if "M" in modes else modes[0])
        if task.auto("exposure.shutter") or task.auto("exposure.aperture"):
            exposure.set_ae_lock(scene, False)
        if task.auto("camera.focus"):
            api.set_auto_focus(True)
        elif task.fields["camera.focus"] == "fixed":
            if initial:
                api._apply_auto_focus()
            api.set_auto_focus(False)
        self.manager.camera_wrapper.sync()
        self.task = task
        self.generation += 1
        self.start = self.usage.copy()
        # A live checkpoint is a resource, independent of the stage that created it.
        self.start["checkpoints"] = 0

    def normalize(self, record, setup=False):
        ctx = self.context()
        if setup:
            ctx = (ctx[0], ObservationPolicy.PHOTOGRAPHIC, *ctx[2:])
        return prepare_action(
            record, *ctx, retarget=self.retarget, placed=self.manager.actor_placed,
            presets=self.session.config.get("pose_presets"),
            props=self.session.config.get("prop_bindings"),
        )

    def reconcile_preset(self, name):
        mapping = preset_ids(name, self.kit["devices"])
        if mapping:
            for role, o in self.devices().items():
                if o[DEVICE_KIND] == "emitter":
                    o[DEVICE_ID] = mapping[role]
            self.manager._refresh_collection_context(
                self.manager._current_collection_name
            )

    def state(self):
        """Observe only fields needed to detect implicit writes and enforce inventory."""
        sc = self.scene
        cam = sc.camera
        c = cam.data
        ae = exposure.read_state(sc)
        pulse = flash.read_state(sc)
        sweep = motion.read_state(sc)
        if sweep["enabled"]:
            motion.validate_path(sweep, c.lens, self.kit["settings"], f_stop=ae["f_stop"])
        else:
            # A stored sweep only constrains the lens when motion is active.
            validate_focal(c.lens, self.kit["settings"])
        data = {
            "camera.position": tuple(cam.location),
            "camera.orientation": tuple(cam.matrix_basis.to_quaternion()),
            "camera.focus": (
                bool(c.get("a3pose_auto_focus_enabled", True)),
                float(c.dof.focus_distance),
            ),
            "camera.focal_length": float(c.lens),
            "exposure.aperture": ae["f_stop"],
            "exposure.shutter": ae["shutter_seconds"],
            "exposure.mode": ae["mode"],
            "exposure.iso": ae["iso"],
            "exposure.nd": ae["nd_stops"],
            "exposure.diffusion": ae["diffusion_filter"],
            "isp.white_balance": ae["white_balance"],
            "exposure.compensation": ae["exposure_compensation_ev"],
            "exposure.metering": (ae["ae_lock_enabled"], ae["locked_ev100"]),
            "flash.power": (pulse["enabled"], pulse["output_level"]),
            "flash.sync": pulse["sync"],
            "flash.ttl": pulse["ttl_enabled"],
        }
        for k in motion.DELTA_KEYS:
            v = sweep[k]
            data["motion." + k.split("_")[0]] = (v, v if sweep["enabled"] else 0.0)
        actor = self.manager.actor
        if actor:
            data["actor.placement"] = {"mount": _transform(actor.mount), "placed": actor.placed}
            for name, joint in actor.joints.items():
                data.setdefault(joint_field(name), {})[name] = tuple(
                    x for row in joint.matrix_basis for x in row
                )
            if actor.kind == "genesis9":
                data["actor.gaze"] = {
                    b.name: tuple(x for row in b.matrix_basis for x in row)
                    for b in actor.rig.pose.bones
                    if "eye" in b.name.lower()
                }
        inventory = self.kit["devices"]
        for key, obj in self.devices().items():
            kind = obj[DEVICE_KIND]
            d = inventory[key] if inventory is not None else None

            def store(field, value):
                data.setdefault("lighting." + field, {})[key] = value

            loc, rot, scale = _transform(obj)
            store("deployment", (kind, bool(obj[ENABLED])))
            store("placement", (loc, rot))
            if kind == "emitter":
                lamp = obj.data
                power = float(lamp.energy)
                temp = obj.get("a3pose_light_temperature")
                size = (
                    (lamp.size, lamp.size_y if lamp.shape == "RECTANGLE" else lamp.size)
                    if lamp.type == "AREA"
                    else (lamp.shadow_soft_size,)
                )
                store("power", power)
                store("temperature", temp)
                store("modifiers", size)
                if d and not _in_range(power, d["power_w"]):
                    lo, hi = d["power_w"]
                    raise RequestError(
                        f"Resulting power for {key} must be in [{lo}, {hi}] W.",
                        code="OUT_OF_RANGE", device_id=key, parameter="energy",
                        value=power, minimum=lo, maximum=hi,
                    )
                if d and (
                    lamp.type.lower() != d["type"]
                    or temp is None
                    or not _in_range(temp, d["cct_k"])
                    or (
                        "size_m" in d
                        and any(not _in_range(s, d["size_m"]) for s in size)
                    )
                ):
                    raise ValueError(
                        f"Resulting emitter {key} exceeds equipment limits"
                    )
            else:
                tint = obj.get("a3pose_reflector_tint")
                store("modifiers", (scale, tint, obj.get("a3pose_reflector_roughness")))
                if d and (
                    kind != d["type"]
                    or not _same((scale[0], scale[2]), tuple(d["size_m"]))
                    or (kind == "reflector" and tint not in d["surfaces"])
                ):
                    raise ValueError(
                        f"Resulting modifier {key} exceeds equipment limits"
                    )
        return data

    def verify(self, before, *, travel=False):
        after = self.state()
        for key, value in before.items():
            if self.task.fields[key] != "fixed":
                continue
            target = after.get(key)
            if key == "exposure.aperture" and self.kit["camera"].get("aperture_coupled_to_zoom"):
                # A framing task can zoom, but cannot change the aperture independently.
                value = linked_aperture(self.kit["settings"]["lens"], after["camera.focal_length"])
            if (key == "exposure.aperture" and self.kit["camera"]["lens_profile"] == RX_LENS
                    and before["camera.focal_length"] != after["camera.focal_length"]):
                # Permit only the mechanical stop imposed by a tighter zoom.
                value = max(value, aperture_at(self.kit["settings"]["lens"], after["camera.focal_length"])[0])
            if key.startswith("lighting.") and self.task.allows("lighting.deployment"):
                # Existing equipment keeps its fixed settings. New equipment is
                # initialized by the inventory, never by undeclared arguments.
                common = value.keys() & (target or {}).keys()
                value = {k: value[k] for k in common}
                target = {k: target[k] for k in common}
            if not _same(value, target):
                raise ValueError(f"Action changed a fixed field: {key}")
        if travel:
            self.record_usage(
                camera_travel_m=math.dist(
                    before["camera.position"], after["camera.position"]
                )
            )
        return after
