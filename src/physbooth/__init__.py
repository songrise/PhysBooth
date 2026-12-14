"""PhysBooth. Importing this package never loads Blender."""

from .catalog import SceneCatalog, SceneInfo, SceneOptions, SceneError
from .pose import SMPLXPose, PoseCorrection, Rokoko
from .equipment import Equipment
from .profiling import Profiler
from .protocol import action_schemas
from .simulation import SimulationConfig
from .tasks import ObservationPolicy, Task

__version__ = "0.2.5"
__all__ = [
    "PhysBooth",
    "SceneCatalog",
    "SceneInfo",
    "SceneOptions",
    "SceneError",
    "Recorder",
    "Profiler",
    "replay",
    "visualize",
    "Observation",
    "SimulationError",
    "SimulationConfig",
    "action_schemas",
    "Task",
    "Equipment",
    "SMPLXPose",
    "PoseCorrection",
    "Rokoko",
    "ObservationPolicy",
]


def __getattr__(name):
    if name == "visualize":
        from .viewer import visualize

        return visualize
    if name == "replay":
        from .playback import replay

        return replay
    if name == "Recorder":
        from .recording import Recorder

        return Recorder
    if name in {"PhysBooth", "Observation", "SimulationError"}:
        from . import sdk

        return getattr(sdk, name)
    raise AttributeError(name)
