"""Discover documentation contracts without opening a scene or starting Blender."""
import ast
import inspect
import re
import sys
import textwrap
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import physbooth as pb
from physbooth import controls, staging
from physbooth.permissions import DEVICE_KINDS, NEEDS_ACTOR, REQUIRES

# Directory, sidebar heading and related guide are independent of the SDK names.
GROUPS = {
    "camera": ("Camera", "sdk-camera"),
    "actor": ("Actor", "sdk-staging"),
    "lighting": ("Lighting", "sdk-lighting"),
    "session": ("Session controls", "sdk-loop"),
    "observation": ("Observations", "sdk-loop"),
    "checkpoints": ("Checkpoints", "sdk-loop"),
    "replay": ("Recording and replay", "sdk-replay"),
    "staging": ("Optional staging", "sdk-staging"),
    "errors": ("Exceptions", "sdk-loop"),
}
JSON_ONLY = {
    "adjust_exposure_compensation": "camera",
    "dolly_zoom": "camera",
    "place_spherical": "camera",
    "rule_of_thirds": "camera",
}


def annotation(value):
    return None if value is inspect.Signature.empty else inspect.formatannotation(value)


def describe(label, obj):
    if isinstance(obj, property):
        return {"signature": label, "returns": annotation(inspect.signature(obj.fget).return_annotation)}
    if inspect.isclass(obj) and issubclass(obj, Enum):
        return {"signature": label, "choices": {entry.name: entry.value for entry in obj}}
    sig = inspect.signature(obj)
    params = [p for p in sig.parameters.values() if p.name != "self"]
    ret = inspect.Signature.empty if inspect.isclass(obj) else sig.return_annotation
    info = {
        "signature": label + str(sig.replace(parameters=params, return_annotation=ret)),
        "parameters": {
            p.name: {
                "type": annotation(p.annotation),
                "kind": p.kind.name,
                "default": None if p.default is p.empty else repr(p.default),
            } for p in params
        },
        "returns": annotation(ret),
    }
    if is_dataclass(obj):
        info["fields"] = {f.name: annotation(f.type) for f in fields(obj)}
        info["properties"] = [name for name, member in vars(obj).items() if isinstance(member, property)]
    return info


def action_contracts():
    wrappers = {}
    for cls in (controls.Camera, controls.Actor, controls.Lighting):
        group = cls.__name__.lower()
        for name, method in inspect.getmembers(cls, inspect.isfunction):
            if name.startswith("_") or name in {"stage", "from_proposal"}:
                continue
            tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
            calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Attribute) and n.func.attr == "_run"]
            if len(calls) != 1:
                raise ValueError(f"Review the action mapping for {group}.{name}")
            call = calls[0]
            action = ast.literal_eval(call.args[0])
            if action in wrappers:
                raise ValueError(f"Duplicate SDK wrapper for {action}")
            info = describe(f"env.planner.{group}.{name}", method)
            info["aliases"] = {
                kw.value.id: kw.arg for kw in call.keywords
                if kw.arg and isinstance(kw.value, ast.Name) and kw.arg != kw.value.id
            }
            if action == "set_pose":
                info["aliases"]["support"] = "pose.support"
            wrappers[action] = (group, info)

    schemas = pb.action_schemas()
    if set(schemas) != set(REQUIRES) or set(schemas) != wrappers.keys() | JSON_ONLY.keys() or wrappers.keys() & JSON_ONLY.keys():
        raise ValueError("Review SDK actions, permission rules and JSON_ONLY before generating docs")
    for name, schema in schemas.items():
        group, info = wrappers[name] if name in wrappers else (JSON_ONLY[name], {})
        yield f"{group}/{name}", {
            "title": name, "schema": schema, **info,
            "requires": REQUIRES[name].split(), "needs_actor": name in NEEDS_ACTOR,
            "devices": sorted(DEVICE_KINDS.get(name, ())),
        }


def api_contracts():
    # Explicit editorial scope. Public host methods do not imply planner access.
    for group, names in {
        "session": "from_config from_preset validate reset set_task attach close scene_options initial_viewport lighting_condition",
        "observation": "observe apply step shoot action_schemas available_actions usage task_usage deployed_devices",
        "checkpoints": "save_state restore_state release_state",
    }.items():
        for name in names.split():
            prefix = "PhysBooth" if name in {"from_config", "from_preset"} else "env"
            yield group, f"{prefix}.{name}", getattr(pb.PhysBooth, name)
    for group, objects in {
        "observation": [pb.Observation, pb.ObservationPolicy, pb.SceneOptions],
        "replay": [pb.Recorder, pb.Profiler, pb.replay, pb.visualize],
        "staging": [pb.SMPLXPose, pb.PoseCorrection, pb.Rokoko],
        "errors": [pb.SceneError, pb.RequestError, pb.SimulationError],
    }.items():
        for obj in objects:
            yield group, obj.__name__, obj
    yield "session", "ShotPreset", pb.ShotPreset
    for name in ("options", "shot_presets"):
        yield "session", f"SceneCatalog.{name}", getattr(pb.SceneCatalog, name)
    yield "replay", "profiler.summary", pb.Profiler.summary
    for name in ("stage", "from_proposal"):
        yield "staging", f"env.planner.actor.{name}", getattr(controls.Actor, name)
    for obj in (staging.Staging, staging.StageResult, staging.OpenAIProposal, staging.SMPLestX,
                staging.ProposalProvider.generate, staging.LiftingProvider.lift):
        yield "staging", f"physbooth.staging.{obj.__qualname__}", obj


def catalog():
    entries = dict(action_contracts())
    for group, label, obj in api_contracts():
        short = label.rsplit(".", 1)[-1]
        name = {"SMPLXPose": "smplx_pose", "SMPLestX": "smplestx", "OpenAIProposal": "openai_proposal"}.get(
            short, re.sub(r"(?<=[a-z])(?=[A-Z])", "_", short).lower()
        )
        key = f"{group}/{name}"
        if key in entries:
            raise ValueError(f"Duplicate reference path {key}")
        entries[key] = {"title": label.removeprefix("physbooth.staging."), **describe(label, obj)}
    return entries
