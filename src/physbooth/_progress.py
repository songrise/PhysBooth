# SPDX-License-Identifier: Apache-2.0
"""Host-only progress for blocking Blender requests. Never forward raw worker text."""

import logging
import re
import threading
import time
from contextlib import contextmanager

_LOG = logging.getLogger("physbooth.blender")
_INTERVAL = 10.0
_OPERATIONS = {
    "initialize": "loading scene and equipment",
    "observe": "preparing preview",
    "shoot": "capturing photograph",
    "step": "applying actions and preparing preview",
    "apply": "applying actions",
    "staging_views": "preparing staging views",
}
_PHASES = {
    b"Loading render kernels": "loading render kernels (first use can take minutes)",
    b"Updating Shaders": "updating shaders",
    b"Updating Geometry BVH": "building geometry BVH",
    b"Updating Scene BVH": "building scene BVH",
    b"Updating Mesh": "updating meshes",
    b"Updating Images": "loading textures",
    b"Synchronizing": "synchronizing scene",
    b"Compositing": "compositing",
    b"Rendering": "rendering",
    b"Denoising": "denoising",
    b"Finished": "render pass finished",
}


def _phase(path, start):
    # A single BVH build can generate megabytes. Ignore previous requests.
    with path.open("rb") as stream:
        end = stream.seek(0, 2)
        stream.seek(max(start, end - 16384))
        lines = stream.read(16384).splitlines()
    for line in reversed(lines):
        if b" | " not in line:
            continue
        status = line.rsplit(b" | ", 1)[1]
        for prefix, label in _PHASES.items():
            if status.startswith(prefix):
                return label
        match = re.match(rb"Sample (\d{1,6}/\d{1,6})\b", status)
        if match:
            return "rendering sample " + match[1].decode("ascii")
    return None


@contextmanager
def blender_progress(folder, scene, device, op, seq):
    """Report long waits without polling the IPC socket or changing its timeout."""
    if op not in _OPERATIONS or not _LOG.isEnabledFor(logging.INFO):
        yield
        return

    path = folder / "worker.log"
    try:
        start = path.stat().st_size
    except OSError:
        start = 0
    began = time.monotonic()
    done = threading.Event()

    def report():
        while not done.wait(_INTERVAL):
            try:
                phase = _phase(path, start)
            except OSError:
                phase = None
            if done.is_set():
                return
            _LOG.info(
                "%s · %s · %s #%d · %s · %.0f s elapsed%s",
                scene, device.upper(), op, seq, _OPERATIONS[op], time.monotonic() - began,
                f" · last Cycles update: {phase}" if phase else "",
            )

    thread = threading.Thread(target=report, name="physbooth-progress", daemon=True)
    try:
        thread.start()
    except RuntimeError:
        # An unavailable logging thread must not prevent a capture.
        yield
        return
    try:
        yield
    finally:
        done.set()
        thread.join(timeout=0.1)
