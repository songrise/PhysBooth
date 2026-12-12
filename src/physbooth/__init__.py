"""PhysBooth. Importing this package never loads Blender."""

from .protocol import action_schemas
from .tasks import Task, ObservationPolicy
from .equipment import Equipment
from .simulation import SimulationConfig

__version__ = "0.1.3"
__all__ = [
    "PhysBooth",
    "Observation",
    "SimulationError",
    "SimulationConfig",
    "action_schemas",
    "Task",
    "Equipment",
    "ObservationPolicy",
]


def __getattr__(name):
    if name in {"PhysBooth", "Observation", "SimulationError"}:
        from . import sdk

        return getattr(sdk, name)
    raise AttributeError(name)
