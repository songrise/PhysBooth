"""Per-request timings. Only exclusive times are additive."""

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter_ns, process_time_ns

_current = ContextVar("physbooth_profile", default=None)


@contextmanager
def span(name):
    ctx = _current.get()
    if ctx is None:
        yield
        return
    totals, children = ctx
    children.append(0)
    start = perf_counter_ns()
    try:
        yield
    finally:
        ns = perf_counter_ns() - start
        own = ns - children.pop()
        if children:
            children[-1] += ns
        stat = totals.setdefault(
            name, dict(calls=0, inclusive_ms=0.0, exclusive_ms=0.0)
        )
        stat["calls"] += 1
        stat["inclusive_ms"] += ns / 1e6
        stat["exclusive_ms"] += own / 1e6


@contextmanager
def profile_request(response, enabled):
    if not enabled:
        yield
        return
    spans = {}
    token = _current.set((spans, []))
    start = process_time_ns()
    try:
        with span("worker"):
            yield
    finally:
        _current.reset(token)
        info = dict(spans=spans, worker_cpu_ms=(process_time_ns() - start) / 1e6)
        try:
            import resource
            import sys

            if sys.platform.startswith("linux"):
                info["peak_rss_mib"] = (
                    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                )
        except (ImportError, OSError):
            pass
        response["profile"] = info


class Profiler:
    """Host listener for in-memory totals. Reset with each new session."""

    def __init__(self):
        self._reset()

    def _reset(self):
        self._own = Counter()
        self._total = Counter()
        self._calls = Counter()
        self._cpu = self._wall = self._peak = 0.0
        self._requests = 0

    def on_event(self, event):
        if event["event"] == "session.started":
            self._reset()
        data = event.get("profile")
        if not data:
            return
        self._requests += 1
        self._wall += event["duration_ms"]
        self._cpu += data.get("worker_cpu_ms", 0)
        self._peak = max(self._peak, data.get("peak_rss_mib", 0))
        for name, span_data in data.get("spans", {}).items():
            self._own[name] += span_data["exclusive_ms"]
            self._total[name] += span_data["inclusive_ms"]
            self._calls[name] += span_data["calls"]
        for key, value in data.get("host_ms", {}).items():
            self._own[key] += value
            self._total[key] += value
            self._calls[key] += 1

    @property
    def summary(self):
        return dict(
            requests=self._requests,
            request_ms=self._wall,
            worker_cpu_ms=self._cpu,
            peak_worker_rss_mib=self._peak or None,
            exclusive_ms=dict(self._own),
            inclusive_ms=dict(self._total),
            calls=dict(self._calls),
        )


def request_stats(worker, elapsed_ms, transport_ms, image_ms):
    """Wait includes worker startup on initialize and any private diagnostic export."""
    worker_ms = worker.get("spans", {}).get("worker", {}).get("inclusive_ms", 0.0)
    host = {"sdk.processing": max(0, elapsed_ms - transport_ms - image_ms)}
    if image_ms:
        host["sdk.image"] = image_ms
    if transport_ms:
        host["sdk.ipc_wait"] = max(0, transport_ms - worker_ms)
    return dict(worker, host_ms=host)
