"""Capture simulation switches, set only at session creation by the host."""

from dataclasses import asdict, dataclass

from .tasks import config


@dataclass(frozen=True, kw_only=True)
class SimulationConfig:
    """Choose a capture model. Unspecified noise and ISP follow the sensor switch."""

    sensor: bool = True
    noise: bool | None = None
    isp: bool | None = None
    handheld_blur: bool = True
    motion_blur: bool = False

    def __post_init__(self):
        for key, value in asdict(self).items():
            if key in ("noise", "isp") and value is None:
                object.__setattr__(self, key, self.sensor)
            elif type(value) is not bool:
                raise ValueError(f"simulation.{key} must be boolean")
        if not self.sensor and (self.noise or self.isp):
            raise ValueError("Sensor noise and ISP require simulation.sensor=true")

    @classmethod
    def parse(cls, value=None, *, handheld_blur=None, motion_blur=None):
        if isinstance(value, cls):
            options = asdict(value)
        elif value is None:
            options = {}
        else:
            options = dict(config(value, "simulation"))
        unknown = set(options) - cls.__dataclass_fields__.keys()
        if unknown:
            raise ValueError(f"Unknown simulation settings: {unknown}")
        for key, flag in (
            ("handheld_blur", handheld_blur),
            ("motion_blur", motion_blur),
        ):
            if flag is not None:
                if key in options and options[key] is not flag:
                    raise ValueError(f"Conflicting {key} and simulation.{key}")
                options[key] = flag
        return cls(**options)

    def capture_settings(self, profile):
        """Preserve profile-specific ISP calibration even when bypassing the ISP."""
        return {
            **profile,
            **asdict(self),
            "noise": self.noise and profile.get("profile") != "oracle",
            "isp": {**profile.get("isp", {}), "enabled": self.isp},
        }
