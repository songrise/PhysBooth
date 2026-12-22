# SPDX-License-Identifier: Apache-2.0
"""Local path resolution shared by setup and the offline host SDK."""

import os
from pathlib import Path
import shutil

BLENDER_VERSION = "4.5.18"


def data_home():
    base = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not base.is_absolute():
        base = Path.home() / ".local" / "share"
    return base / "physbooth"


def asset_root(assets=None):
    explicit = assets or os.getenv("PHYSBOOTH_ASSETS")
    if explicit:
        return Path(explicit).expanduser().absolute()
    local = Path.cwd() / "assets-local"
    return local if local.is_dir() else data_home() / "assets"


def managed_blender():
    return data_home() / "runtimes" / f"blender-{BLENDER_VERSION}" / "blender"


def blender_executable(override=None, *, allow_previous=True):
    """Resolve without installing, probing subprocesses or modifying PATH."""
    explicit = override or os.getenv("PHYSBOOTH_BLENDER")
    if explicit:
        binary = shutil.which(os.path.expanduser(str(explicit)))
        if not binary:
            raise FileNotFoundError(
                f"Cannot run Blender at {explicit}. Check the Blender path or PHYSBOOTH_BLENDER."
            )
        return os.path.abspath(binary)
    managed = managed_blender()
    if managed.parent.exists():
        if not shutil.which(str(managed)):
            raise FileNotFoundError(
                f"Incomplete Blender installation at {managed.parent}. "
                "Move it aside and run python -m physbooth setup blender."
            )
        return str(managed)
    # An SDK-only upgrade must not strand an offline 0.3.0 installation.
    previous = managed.parent.parent / "blender-4.5.8" / "blender"
    if allow_previous and shutil.which(str(previous)):
        return str(previous)
    binary = shutil.which("blender")
    if not binary:
        raise FileNotFoundError(
            "Blender is missing. Run python -m physbooth setup blender "
            "or set PHYSBOOTH_BLENDER to Blender 4.5 LTS."
        )
    return os.path.abspath(binary)
