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
        self._gpu = {}

    def on_event(self, event):
        if event["event"] == "session.started":
            self._reset()
        data = event.get("profile")
        if not data:
            return
        self._requests += 1
        for key, value in data.get("lifting", {}).get("cuda", {}).items():
            if key.startswith("peak_"):
                self._gpu[key] = max(value, self._gpu.get(key, 0))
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
            lifting_cuda=self._gpu or None,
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


# A stage is a host request with nested Blender and HTTP calls. Providers keep
# their original signatures. Concurrent hosts get independent request contexts.
active_stage = ContextVar("physbooth_stage", default=None)


def _insert_children(spans, parent, parts):
    """Attribute measured child time once, leaving transport overhead in parent."""
    if parent not in spans:
        return
    available = spans[parent]["exclusive_ms"]
    used = sum(part["exclusive_ms"] for part in parts.values())
    # Reject implausible timing from an external worker. Allow clock rounding.
    if used > available + 0.001:
        return
    spans[parent]["exclusive_ms"] = max(0.0, available - used)
    for name, part in parts.items():
        stat = spans.setdefault(name, dict(calls=0, inclusive_ms=0.0, exclusive_ms=0.0))
        for key in stat:
            stat[key] += part[key]


class StageTrace:
    def __init__(self, seq, enabled):
        self.seq = seq
        self.enabled = enabled
        self.details = {}
        self.failed_phase = None
        self.fatal = False
        self.workers = []
        self.service = {}
        self.spans = {}

    @contextmanager
    def collect(self):
        token = active_stage.set(self)
        ctx = _current.set((self.spans, []) if self.enabled else None)
        start = perf_counter_ns()
        try:
            with span("actor.stage"):
                yield
        finally:
            self.ms = (perf_counter_ns() - start) / 1e6
            if self.enabled:
                self.ms = self.spans["actor.stage"]["inclusive_ms"]
            _current.reset(ctx)
            active_stage.reset(token)

    @contextmanager
    def phase(self, name):
        try:
            with span(name):
                yield
        except BaseException:
            self.failed_phase = self.failed_phase or name
            raise

    def read_service(self, metadata, token):
        """Only accept named numeric telemetry for our own request."""
        if not isinstance(metadata, dict) or metadata.get("exp_name") != token:
            return
        phases = ("queue", "detection", "inference", "multiview")
        phase = metadata.get("failed_phase")
        if phase in phases:
            self.failed_phase = "lifting." + phase
        data = metadata.get("profile")
        if not self.enabled or not isinstance(data, dict):
            return

        def valid(x):
            return type(x) in (int, float) and 0 <= x < 1e12

        for group, keys in (
            ("ms", phases),
            (
                "cuda",
                (
                    "start_allocated_mib",
                    "peak_allocated_mib",
                    "start_reserved_mib",
                    "peak_reserved_mib",
                ),
            ),
        ):
            values = data.get(group)
            if isinstance(values, dict):
                self.service[group] = {
                    k: values[k] for k in keys if valid(values.get(k))
                }
        error = data.get("mean_ray_error_m")
        if valid(error):
            self.service["mean_ray_error_m"] = error

    def profile(self):
        result = dict(
            spans=self.spans, worker_cpu_ms=0.0, peak_rss_mib=0.0, lifting=self.service
        )
        for parent, worker in self.workers:
            result["worker_cpu_ms"] += worker.get("worker_cpu_ms", 0.0)
            result["peak_rss_mib"] = max(
                result["peak_rss_mib"], worker.get("peak_rss_mib", 0.0)
            )
            parts = dict(worker.get("spans", {}))
            for key, ms in worker.get("host_ms", {}).items():
                parts[key] = dict(calls=1, inclusive_ms=ms, exclusive_ms=ms)
            _insert_children(self.spans, parent, parts)
        if "lifting.request" in self.spans:
            _insert_children(
                self.spans,
                "lifting.request",
                {
                    "lifting." + key: dict(calls=1, inclusive_ms=ms, exclusive_ms=ms)
                    for key, ms in self.service.get("ms", {}).items()
                },
            )
        return result
