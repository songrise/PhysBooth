"""CPU quotas and child-only thread limits shared by both Blender backends."""
from __future__ import annotations

import math
import os
from pathlib import Path

THREAD_VARIABLES = (
    "OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS", "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS",
)


def _read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def effective_cpu_count():
    """Respect affinity and the tightest visible ancestor cgroup CPU quota."""
    try:
        affinity = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        affinity = os.cpu_count() or 1
    limits = [float(max(1, affinity))]
    root = Path("/sys/fs/cgroup")
    memberships = _read(Path("/proc/self/cgroup")).splitlines()
    unified = next((line.split(":", 2)[2] for line in memberships
                    if line.startswith("0::")), "/")
    current = root / unified.lstrip("/")
    if not current.is_dir():
        current = root  # A cgroup namespace can expose its own root here.
    for directory in (current, *current.parents):
        if directory != root and root not in directory.parents:
            break
        values = _read(directory / "cpu.max").split()
        if len(values) == 2 and values[0] != "max":
            try:
                quota, period = map(int, values)
                if quota > 0 and period > 0:
                    limits.append(quota / period)
            except ValueError:
                pass
    # Legacy CPU-controller mounts; affinity already covers cpuset restrictions.
    for line in memberships:
        parts = line.split(":", 2)
        if len(parts) != 3 or "cpu" not in parts[1].split(","):
            continue
        for mount in (root / "cpu", root / "cpu,cpuacct"):
            current = mount / parts[2].lstrip("/")
            if not current.is_dir():
                current = mount
            for directory in (current, *current.parents):
                if directory != mount and mount not in directory.parents:
                    break
                try:
                    quota = int(_read(directory / "cpu.cfs_quota_us"))
                    period = int(_read(directory / "cpu.cfs_period_us"))
                    if quota > 0 and period > 0:
                        limits.append(quota / period)
                except ValueError:
                    pass
    return min(limits)


def _positive_integer(value, name):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a positive integer") from None
    if number < 1 or str(number) != str(value).strip():
        raise ValueError(f"{name} must be a positive integer")
    return number


def child_thread_environment(environment):
    """Do not mutate the planner, lifting service, or explicit lower library caps."""
    env = dict(environment)
    workers = _positive_integer(env.get("PHYSBOOTH_BLENDER_WORKERS", "1"),
                                "PHYSBOOTH_BLENDER_WORKERS")
    cpus = effective_cpu_count()
    threads = max(1, math.floor(cpus / workers))
    if env.get("PHYSBOOTH_BLENDER_THREADS"):
        threads = min(threads, _positive_integer(env["PHYSBOOTH_BLENDER_THREADS"],
                                                "PHYSBOOTH_BLENDER_THREADS"))
    mode = env.get("PHYSBOOTH_BLENDER_DEVICE", "gpu").strip().lower()
    if mode not in {"gpu", "hybrid", "cpu"}:
        raise ValueError("PHYSBOOTH_BLENDER_DEVICE must be gpu, hybrid, or cpu")
    env.update(PHYSBOOTH_BLENDER_CPU_CAPACITY=str(cpus), PHYSBOOTH_BLENDER_THREADS=str(threads),
               PHYSBOOTH_BLENDER_WORKERS=str(workers), PHYSBOOTH_BLENDER_DEVICE=mode)
    for name in THREAD_VARIABLES:
        try:
            requested = int(env.get(name, threads))
        except ValueError:
            requested = threads
        env[name] = str(min(threads, requested) if requested > 0 else threads)
    return env


def apply_blender_threads(scene):
    """Apply the launch budget after loading a blend and before rendering."""
    value = os.environ.get("PHYSBOOTH_BLENDER_THREADS")
    if not value:
        return
    threads = _positive_integer(value, "PHYSBOOTH_BLENDER_THREADS")
    for field, desired in (("threads_mode", "FIXED"), ("threads", threads)):
        if getattr(scene.render, field) != desired:
            setattr(scene.render, field, desired)
