"""Typed entry points for common operations, implemented via the same JSON actions."""

from fractions import Fraction
from .pose import SMPLXPose
from .protocol import SUPPORT_MODES


class Controls:
    def __init__(self, env):
        self._env = env

    def _run(self, name, **params):
        results = self._env.apply([{"action": name, "params": params}])
        return results[0] if results else None


class Camera(Controls):
    def zoom(self, focal_length):
        return self._run("zoom", focal_length=focal_length)

    def orbit(self, direction, degree, subject="full_body"):
        return self._run("orbit", direction=direction, degree=degree, subject=subject)

    def look_at(self, subject, uv=(0.5, 0.5)):
        return self._run("look_at_body_part", subject=subject, screen_pos_2d=uv)

    def pan(self, direction, degree):
        return self._run("pan", direction=direction, degree=degree)

    def tilt(self, direction, degree):
        return self._run("tilt", direction=direction, degree=degree)

    def roll(self, direction, degree):
        return self._run("roll", direction=direction, degree=degree)

    def dolly(self, distance):
        return self._run("dolly", distance=distance)

    def truck(self, distance):
        return self._run("truck", distance=distance)

    def pedestal(self, distance):
        return self._run("pedestal", distance=distance)

    def set_mode(self, mode):
        return self._run("set_camera_mode", mode=mode)

    def set_iso(self, iso):
        return self._run("set_iso", iso=iso)

    def set_aperture(self, f_stop):
        return self._run("set_aperture", f_stop=f_stop)

    def set_shutter_speed(self, speed):
        if type(speed) in (int, float):
            speed = str(Fraction(speed).limit_denominator(1000000))
        return self._run("set_shutter_speed", speed=speed)

    def set_white_balance(self, *, kelvin: int | None = None, mode: str | None = None):
        """Set a manual temperature in K or enable automatic WB with mode="auto"."""
        params = {k: v for k, v in (("mode", mode), ("kelvin", kelvin)) if v is not None}
        return self._run("set_white_balance", **params)

    def set_nd_filter(self, stops: int):
        """Fit ND in whole stops. Zero removes it."""
        return self._run("set_nd_filter", stops=stops)

    def set_diffusion_filter(self, kind: str, strength: str | None = None):
        """Fit black_mist or white_mist. Use "off" without a strength to remove."""
        params = {} if strength is None else {"strength": strength}
        return self._run("set_diffusion_filter", kind=kind, **params)

    def set_flash(self, **settings):
        return self._run("set_camera_flash", **settings)

    def set_exposure_motion(self, **settings):
        return self._run("set_exposure_motion", **settings)

    def set_ae_lock(self, locked):
        return self._run("set_ae_lock", locked=locked)

    def set_auto_focus(self, enabled):
        return self._run("set_auto_focus", enabled=enabled)

    def set_focus_distance(self, distance_m: float):
        """Switch to MF at a positive optical-axis distance in metres."""
        return self._run("set_focus_distance", distance_m=distance_m)

    def focus_uv(self, uv):
        """Focus once at bottom-left image UV. Keep current focus on a miss."""
        return self._run("focus_uv", uv_point=uv)

    def meter_uv(self, uv, **options):
        return self._run("camera_meter_uv", uv_point=uv, **options)

    def meter_spot(self, uv):
        """Meter, adjust and lock. Use meter_uv for a diagnostic reading."""
        return self._run("camera_meter_spot", uv_point=uv)

    def meter_matrix(self):
        return self._run("camera_meter_matrix")

    def meter_human(self, subject="head", adjust_exposure=False):
        return self._run(
            "camera_meter_human", subject=subject, adjust_exposure=adjust_exposure
        )


class Lighting(Controls):
    def set_light(self, device_id, **settings):
        return self._run("set_light", device_id=device_id, **settings)

    def set_reflector(self, device_id, **settings):
        return self._run("set_reflector", device_id=device_id, **settings)

    def set_black_flag(self, device_id, **settings):
        return self._run("set_black_flag", device_id=device_id, **settings)

    def preset(self, preset, **settings):
        return self._run("apply_lighting_preset", preset=preset, **settings)

    def adjust_group(self, **settings):
        return self._run("control_light_group", **settings)

    def remove(self, device_id):
        return self._run("remove_lighting_device", device_id=device_id)


class Actor(Controls):
    def preset(self, preset, *, props=None):
        """Replace actor pose and placement. Omitted props keep the current selection."""
        params = {} if props is None else {"props": props}
        return self._run("apply_pose_preset", preset=preset, **params)

    def set_props(self, props):
        """Replace only props and their associated grip. Pass [] to clear."""
        return self._run("set_props", props=props)

    def set_pose(self, pose, *, support="auto"):
        """Apply a pose with optional visual support fitting for SMPL-X."""
        if isinstance(pose, SMPLXPose):
            pose = {"smplx": pose.to_dict()}
        if support != "auto":
            if not isinstance(pose, dict) or "smplx" not in pose or "support" in pose:
                raise ValueError("Supply support once, with a canonical SMPL-X pose")
            pose = dict(pose, support=support)
        return self._run("set_pose", pose=pose)

    def look_at_camera(self):
        return self._run("set_subject_gaze_to_camera")

    def _provider_fields(self):
        spec = self._env.action_schemas().get("set_pose")
        if spec is None:
            raise ValueError("Staging is unavailable in this task")
        return spec["properties"]["pose"]["properties"]

    def stage(self, instruction, target_uv=None, *, support="auto"):
        """Stage one instruction through an explicitly configured host backend."""
        if support not in SUPPORT_MODES:
            raise ValueError("Unknown support mode")
        if self._env._staging is not None:
            with self._env._lock:
                if "smplx" not in self._provider_fields():
                    raise ValueError("Staging requires control of the complete actor")
                return self._env._staging._execute(
                    self._env, instruction, target_uv, support
                )
        if support != "auto":
            raise ValueError("Support hints require canonical Staging")
        if target_uv is None:
            target_uv = (0.5, 0.15)
        if self._env.stage_provider is None:
            raise RuntimeError("Set stage_provider or supply an explicit pose")
        fields = self._provider_fields()
        obs = self._env.observe()
        pose = self._env.stage_provider(
            instruction=instruction, observation=obs, target_uv=target_uv
        )
        if "target_uv" in fields:
            pose = {"target_uv": target_uv, **pose}
        return self.set_pose(pose)

    def from_proposal(self, image, *, target_uv):
        if self._env.pose_provider is None:
            raise RuntimeError("Set pose_provider to convert reference images to poses")
        fields = self._provider_fields()
        pose = self._env.pose_provider(image=image, target_uv=target_uv)
        if "target_uv" in fields:
            pose = {"target_uv": target_uv, **pose}
        return self.set_pose(pose)
