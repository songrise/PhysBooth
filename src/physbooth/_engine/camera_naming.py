"""Shared camera naming helpers for static and step-scoped scene state."""

from __future__ import annotations

import re
from typing import Optional


DEFAULT_MAIN_CAMERA_NAME = "MainCamera"
_STEP_COLLECTION_RE = re.compile(r"^Step_(\d+)$")
_STEP_CAMERA_RE = re.compile(r"^(?P<base>.+)_Step_(?P<step>\d+)$")


def canonical_main_camera_base_name(camera_name: str) -> str:
    """Return the non-step-suffixed base camera name."""
    name = str(camera_name or "").strip() or DEFAULT_MAIN_CAMERA_NAME
    match = _STEP_CAMERA_RE.fullmatch(name)
    if match:
        return str(match.group("base"))
    return name


def step_camera_name(step: int, base_camera_name: str = DEFAULT_MAIN_CAMERA_NAME) -> str:
    """Return the deterministic name for a step collection's main camera."""
    base_name = canonical_main_camera_base_name(base_camera_name)
    return f"{base_name}_Step_{int(step)}"


def collection_step_index(collection_name: str) -> Optional[int]:
    """Return the numeric step for ``Step_N`` collections, else ``None``."""
    match = _STEP_COLLECTION_RE.fullmatch(str(collection_name or "").strip())
    if match is None:
        return None
    return int(match.group(1))


def collection_main_camera_name(
    collection_name: str,
    base_camera_name: str = DEFAULT_MAIN_CAMERA_NAME,
) -> str:
    """Return the expected main camera name for a collection."""
    step = collection_step_index(collection_name)
    if step is None:
        return canonical_main_camera_base_name(base_camera_name)
    return step_camera_name(step, base_camera_name)


def main_camera_name_candidates(
    collection_name: str,
    base_camera_name: str = DEFAULT_MAIN_CAMERA_NAME,
) -> list[str]:
    """Return preferred exact-name candidates before falling back to non-aux lookup."""
    base_name = canonical_main_camera_base_name(base_camera_name)
    exact_name = collection_main_camera_name(collection_name, base_name)
    candidates = [exact_name]
    if exact_name != base_name:
        candidates.append(base_name)
    return candidates
