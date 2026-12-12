"""PhysBooth. Importing this package never loads Blender."""

from .profiling import Profiler
from .protocol import action_schemas
from .tasks import Task, ObservationPolicy
from .equipment import Equipment
from .simulation import SimulationConfig

__version__ = "0.1.5"
__all__ = [
    "PhysBooth",
    "Recorder",
    "Profiler",
    "Observation",
    "SimulationError",
    "SimulationConfig",
    "action_schemas",
    "Task",
    "Equipment",
    "ObservationPolicy",
]


def __getattr__(name):
    if name == "Recorder":
        from .recording import Recorder

        return Recorder
    if name in {"PhysBooth", "Observation", "SimulationError"}:
        from . import sdk

        return getattr(sdk, name)
    raise AttributeError(name)
