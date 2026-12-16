"""Public, JSON-safe feedback. Never include worker exceptions or scene data."""

from copy import deepcopy


class _Feedback:
    def __init__(
        self, message, *, code, seq=None, action_index=None, rolled_back=False, details=None
    ):
        super().__init__(message)
        self.code = code
        self.seq = seq
        self.action_index = action_index
        self.rolled_back = rolled_back
        self.details = details or {}

    def to_dict(self):
        """Stable fields for planners. A missing index means no individual action failed."""
        return dict(
            code=self.code, message=str(self), seq=self.seq, action_index=self.action_index,
            rolled_back=self.rolled_back, details=deepcopy(self.details),
        )


class SimulationError(_Feedback, RuntimeError):
    def __init__(self, message, *, code="SESSION_CLOSED", **kwargs):
        super().__init__(message, code=code, **kwargs)


class RequestError(_Feedback, ValueError):
    """A validation failure, also used for safe diagnostics across the worker boundary."""

    def __init__(self, message, *, code="INVALID_REQUEST", action_index=None, **details):
        super().__init__(message, code=code, action_index=action_index, details=details)
