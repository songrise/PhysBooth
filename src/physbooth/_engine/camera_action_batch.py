"""Coalesce implicit AE only inside host-owned geometry-action segments."""
from contextlib import contextmanager


class CameraActionBatch:
    """Per-API state; explicit meter/AE actions remain outside generated batches."""
    def __init__(self, refresh):
        self.refresh = refresh
        self.depth = 0
        self.dirty = False

    def moved(self):
        if self.depth:
            self.dirty = True
            return True
        self.refresh()
        return False

    @contextmanager
    def scope(self):
        self.depth += 1
        try:
            yield
        except BaseException:
            self.dirty = False  # Failed actions are never certified by a meter.
            raise
        else:
            if self.depth == 1 and self.dirty:
                self.dirty = False
                self.refresh()
        finally:
            self.depth -= 1
