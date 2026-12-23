# SPDX-License-Identifier: Apache-2.0
"""Resolve a host's equipment list against the supported camera and light models."""

from copy import deepcopy
from pathlib import Path
import json
import re

from ._legacy import ORIGINAL_EQUIPMENT
from .tasks import config
from . import white_balance
from .protocol import number
from .optics import (BODY_MOUNTS, PHONE_LENS, RX_LENS, aperture_at, lens_profile,
                     linked_limits, normalize_rx_limits, filter_names, filter_options)
from ._engine.camera_controls import (
    MANUAL_ISO_VALUES, capabilities, flash_settings, shutter_settings,
)

PROFILES = tuple(BODY_MOUNTS)
EMITTERS = ("area", "point", "spot")


def _only(obj, fields):
    if not isinstance(obj, dict) or set(obj) - set(fields.split()):
        raise ValueError(f"Expected a mapping with fields from {fields}, got {obj!r}")


def _range(value, bounds):
    if number(value):
        value = [value, value]
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or not all(number(x) for x in value)
        or not bounds[0] <= value[0] <= value[1] <= bounds[1]
    ):
        raise ValueError(f"Expected an interval within {bounds}, got {value}")
    return list(value)


def _choices(values, allowed):
    if (
        not isinstance(values, (list, tuple))
        or not values
        or any(x not in allowed for x in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError(f"Select distinct options from {allowed}")
    return list(values)


def _device(data):
    kind = data.get("type") if isinstance(data, dict) else None
    if kind not in (*EMITTERS, "black_flag", "reflector"):
        raise ValueError(f"Invalid device type: {kind}")
    key = data.get("id")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
        raise ValueError("Invalid equipment ID")
    base = dict(id=key, type=kind)
    if kind in EMITTERS:
        _only(data, "id type power_w cct_k" + (" size_m" if kind != "spot" else ""))
        for field, limits in (
            ("power_w", [1, 200]),
            ("cct_k", [1000, 40000]),
            ("size_m", [0.01, 2.0]),
        ):
            if field == "size_m" and kind == "spot":
                continue
            base[field] = _range(data.get(field, limits), limits)
    else:
        _only(data, "id type size_m" + (" surfaces" if kind == "reflector" else ""))
        size = data.get("size_m", [1, 1])
        if (
            not isinstance(size, (list, tuple))
            or len(size) != 2
            or not all(number(x) and x > 0 for x in size)
        ):
            raise ValueError("Panel size_m must be [width, height] in meters")
        base["size_m"] = list(size)
        if kind == "reflector":
            base["surfaces"] = _choices(
                data.get("surfaces", ["white", "silver", "gold"]),
                ["white", "silver", "gold"],
            )
    return base


KITS = {
    "smartphone": dict(camera="apple_iphone_11", lights=[]),
    "street": dict(lens=dict(focal_length_mm=35), flash=False, lights=[]),
    "tourist": dict(lens=dict(focal_length_mm=[24, 70]), lights=[]),
    "portrait": dict(
        lens=dict(focal_length_mm=[24, 70], aperture=[2.8, 22]),
        lights=[
            dict(id="key", type="area"),
            dict(id="fill", type="area", power_w=[1, 60]),
            dict(id="bounce", type="reflector", size_m=[1.2, 1.2]),
        ],
    ),
    "studio": dict(
        lights=[
            dict(id=name, type="area") for name in ("key", "fill", "rim", "background")
        ]
        + [dict(id="bounce", type="reflector"), dict(id="flag", type="black_flag")]
    ),
}


class Equipment:
    """An explicit kit has no off-camera devices until they are listed."""

    def __init__(
        self, *, camera=None, lens=None, filters=None, flash=None, lights=None, lighting=None
    ):
        if lighting is not None:
            _only(lighting, "devices")
            if lights is not None or "devices" not in lighting:
                raise ValueError("Pass lights or lighting.devices once")
            lights = lighting["devices"]
        self.camera = camera
        self.lens = lens
        self.filters = filter_names(filters)
        self.flash = flash
        if lights is not None and not isinstance(lights, (list, tuple)):
            raise ValueError("Expected a list of devices")
        self._lights = [_device(d) for d in (lights or [])]
        if len({d["id"] for d in self._lights}) != len(self._lights):
            raise ValueError("Duplicate device ID")
        self.unrestricted = False

    def inventory(self):
        return None if self.unrestricted else deepcopy(self._lights)

    @classmethod
    def parse(cls, value):
        if value is None or (isinstance(value, str) and value == ORIGINAL_EQUIPMENT):
            kit = cls()
            kit.unrestricted = True
            return kit
        if isinstance(value, cls):
            return deepcopy(value)
        if isinstance(value, str) and value in KITS:
            return cls(**deepcopy(KITS[value]))
        return cls(**config(value, "equipment"))

    def resolve(self, fallback):
        c = deepcopy(self.camera) if self.camera is not None else {}
        if isinstance(c, str):
            c = {"body": c}
        _only(c, "body iso shutter shutter_speeds modes metering initial")
        body = c.get("body", fallback)
        if body not in PROFILES:
            raise ValueError(f"Unknown camera body {body!r}. Choose from {PROFILES}")
        props = json.loads(
            (Path(__file__).parent / "profiles" / (body + ".json")).read_text()
        )
        lens = {} if self.lens is None else self.lens
        if isinstance(lens, str):
            lens = {"profile": lens}
        _only(lens, "profile focal_length_mm aperture")
        props["lens"] = lens_profile(lens.get("profile"), props["profile"])
        props["filters"] = list(self.filters)
        for key, target in (
            ("focal_length_mm", "focal_length_mm"),
            ("aperture", "aperture_range"),
        ):
            if key in lens:
                props["lens"][target] = _range(lens[key], props["lens"][target])
        coupled = props["lens"]["profile"] == PHONE_LENS
        if coupled:
            if "aperture" in lens:
                raise ValueError("Phone aperture follows focal length. Restrict focal_length_mm instead.")
            props["lens"]["aperture_range"] = linked_limits(props["lens"])
        compact = props["lens"]["profile"] == RX_LENS
        if compact:
            normalize_rx_limits(props["lens"])
        levels = list(MANUAL_ISO_VALUES)
        if "iso" in c:
            limits = c["iso"]
            if isinstance(limits, dict):
                _only(limits, "min max step_ev")
                span = _range(
                    [limits.get("min", 100), limits.get("max", 12800)], [100, 12800]
                )
                step = limits.get("step_ev", 1 / 3)
                if not number(step) or min(abs(step - v) for v in (1 / 3, 1)) > 0.0001:
                    raise ValueError("ISO step_ev must be 1/3 or 1")
                levels = [
                    n for n in levels[:: round(step * 3)] if span[0] <= n <= span[1]
                ]
            else:
                levels = _choices(limits, levels)
            if not levels or any(type(x) != int for x in levels):
                raise ValueError("Invalid ISO selection")
        speeds = props["shutter_speeds"]
        if "shutter" in c:
            if "shutter_speeds" in c:
                raise ValueError("Choose shutter or shutter_speeds")
            shutter = c["shutter"]
            _only(shutter, "fastest slowest")
            speeds = speeds[
                speeds.index(shutter.get("fastest", speeds[0])) : speeds.index(
                    shutter.get("slowest", speeds[-1])
                )
                + 1
            ]
        props["shutter_speeds"] = shutter_settings(
            _choices(c.get("shutter_speeds", speeds), speeds)
        )
        cap = capabilities(props)
        modes = _choices(c.get("modes", cap["modes"]), cap["modes"])
        initial = c.get("initial", {})
        _only(initial, "mode iso aperture focal_length_mm shutter white_balance")
        if coupled and "aperture" in initial:
            raise ValueError("Phone aperture follows focal length. Set initial focal_length_mm instead.")
        init = dict(
            mode=initial.get("mode", modes[0]), iso=initial.get("iso", levels[0])
        )
        if (
            init["mode"] not in modes
            or type(init["iso"]) != int
            or init["iso"] not in levels
        ):
            raise ValueError("Initial mode or ISO outside kit")
        for key, field in (
            ("aperture", "aperture_range"),
            ("focal_length_mm", "focal_length_mm"),
        ):
            if key in initial:
                if not number(initial[key]):
                    raise ValueError(f"Invalid initial {key}")
                init[key] = _range(initial[key], cap[field])[0]
        if "white_balance" in initial:
            init["white_balance"] = white_balance.setting(initial["white_balance"])
        if coupled:
            init.setdefault("focal_length_mm", cap["focal_length_mm"][1])
        if compact:
            focal = init.setdefault("focal_length_mm", cap["focal_length_mm"][0])
            if "aperture" in init:
                _range(init["aperture"], aperture_at(props["lens"], focal))
        if "shutter" in initial:
            init["shutter"] = _choices([initial["shutter"]], props["shutter_speeds"])[0]
        props["mode"] = init["mode"]
        # Keep the initial method first in the planner's allowed choices.
        defaults = (["multi", "spot"] if props["auto_exposure_metering"] == "matrix"
                    else ["spot", "multi"])
        metering = _choices(c.get("metering", defaults), defaults)
        props["auto_exposure_metering"] = {"spot": "center", "multi": "matrix"}[metering[0]]
        f = deepcopy(self.flash)
        if f is False:
            f = {"available": False}
        elif f is None or f is True:
            f = {}
        if not isinstance(f, dict):
            raise ValueError("flash must be a mapping or boolean")
        sync = _choices(f.pop("sync", ["front", "rear"]), ["front", "rear"])
        ttl = f.pop("ttl", True)
        if type(ttl) is not bool:
            raise ValueError("ttl must be boolean")
        base = props.get("flash", {"available": False})
        if f.get("profile") == "speedlight_10j":
            f["profile"] = "generic_manual_on_camera"
        if f.get("profile", base.get("profile")) != base.get("profile"):
            raise ValueError("Unknown flash profile")
        if "output_levels" in f:
            _choices(f["output_levels"], base["output_levels"])
            f.setdefault("default_output_level", f["output_levels"][0])
        flash = flash_settings({**base, "default_sync": sync[0], **f})
        if flash["default_sync"] not in sync:
            raise ValueError("Initial sync outside kit")
        props["flash"] = flash
        cap.update(
            body=body,
            white_balance=white_balance.capabilities(),
            lens_profile=props["lens"]["profile"],
            filters=filter_options(self.filters),
            modes=modes,
            iso=levels,
            metering=metering,
            flash=dict(
                available=flash["available"],
                sync=sync,
                ttl=ttl,
                output_levels=flash["output_levels"],
            ),
        )
        devices = self.inventory()
        return dict(
            settings=props,
            camera=cap,
            initial=init,
            devices=None if devices is None else {d["id"]: d for d in devices},
        )
