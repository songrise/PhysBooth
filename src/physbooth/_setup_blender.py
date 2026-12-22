# SPDX-License-Identifier: Apache-2.0
"""Opt-in Blender bootstrap. Only the setup CLI imports this module."""

import hashlib
import http.client
import logging
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

from ._runtime import BLENDER_VERSION, blender_executable, managed_blender

LOG = logging.getLogger("physbooth.setup")
_FOLDER = f"blender-{BLENDER_VERSION}-linux-x64"
_URL = f"https://download.blender.org/release/Blender4.5/{_FOLDER}.tar.xz"
# https://download.blender.org/release/Blender4.5/blender-4.5.18.sha256
_SHA256 = "1109ac2261edee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad"
_BYTES = 377791068


def _probe(binary):
    """Test background startup and Cycles registration without rendering."""
    expr = (
        "import bpy; "
        "bpy.context.scene.render.engine='CYCLES'; "
        "print('PHYSBOOTH_CYCLES', bpy.app.version_string)"
    )
    try:
        result = subprocess.run(
            [
                binary,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python-expr",
                expr,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Timed out checking Blender at {binary}") from exc
    version = next(
        (
            line.removeprefix("PHYSBOOTH_CYCLES ")
            for line in result.stdout.splitlines()
            if line.startswith("PHYSBOOTH_CYCLES ")
        ),
        "",
    )
    if result.returncode or not version.startswith("4.5."):
        detail = version or result.stdout.strip()[-400:] or "background startup failed"
        raise RuntimeError(
            f"Expected Blender 4.5 LTS with Cycles at {binary}. Got {detail}"
        )
    LOG.info("Blender %s with Cycles verified.", version)


def _download(archive):
    LOG.info(
        "Downloading Blender %s LTS from %s (%.0f MB)",
        BLENDER_VERSION,
        _URL,
        _BYTES / 1e6,
    )
    digest = hashlib.sha256()
    size = 0
    milestone = 5
    try:
        with (
            urllib.request.urlopen(_URL, timeout=60) as response,
            archive.open("xb") as out,
        ):
            while chunk := response.read(1 << 20):
                size += len(chunk)
                if size > _BYTES:
                    raise RuntimeError(
                        "Unexpected Blender archive size. Installation stopped."
                    )
                digest.update(chunk)
                out.write(chunk)
                percent = size * 100 // _BYTES
                if percent >= milestone:
                    LOG.info(
                        "Blender download %d%% (%.1f / %.1f MB)",
                        percent,
                        size / 1e6,
                        _BYTES / 1e6,
                    )
                    milestone = percent + 5
    except (OSError, http.client.HTTPException) as exc:
        raise RuntimeError(
            f"Could not download Blender: {exc}. Retry setup or set PHYSBOOTH_BLENDER."
        ) from exc
    if size != _BYTES or digest.hexdigest() != _SHA256:
        raise RuntimeError(
            "Blender archive size or SHA-256 mismatch. Nothing was installed."
        )
    LOG.info("Blender SHA-256 verified.")


def _install():
    if platform.system() != "Linux" or platform.machine().lower() not in {
        "x86_64",
        "amd64",
    }:
        raise RuntimeError(
            "Automatic installation requires Linux x86_64. Set PHYSBOOTH_BLENDER manually."
        )
    if not hasattr(tarfile, "data_filter"):
        raise RuntimeError(
            "Update Python for secure tar extraction or set PHYSBOOTH_BLENDER manually."
        )
    target = managed_blender()
    parent = target.parent.parent
    parent.mkdir(parents=True, exist_ok=True)
    import fcntl

    # Concurrent setup commands share the download and only see a verified runtime.
    with (parent / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(target.parent):
            _probe(str(target))
        else:
            _unpack(target)
    return str(target)


def _unpack(target):
    parent = target.parent.parent
    if shutil.disk_usage(parent).free < 2_500_000_000:
        raise OSError(f"Blender installation needs 2.5 GB of free space in {parent}.")
    with tempfile.TemporaryDirectory(dir=parent, prefix=".install-") as work:
        archive = Path(work) / "blender.tar.xz"
        _download(archive)
        LOG.info("Extracting Blender into %s…", parent)
        try:
            with tarfile.open(archive, "r:xz") as tar:
                tar.extractall(work, filter="data")
        except (tarfile.TarError, EOFError) as exc:
            raise RuntimeError(f"Cannot unpack Blender: {exc}") from exc
        staged = Path(work) / _FOLDER
        _probe(str(staged / "blender"))
        staged.rename(target.parent)


def prepare_blender(blender=None, *, install=False):
    LOG.info("Checking Blender and Cycles…")
    try:
        binary = blender_executable(blender, allow_previous=not install)
        _probe(binary)
    except (OSError, RuntimeError) as exc:
        if (
            not install
            or blender
            or os.getenv("PHYSBOOTH_BLENDER")
            or os.path.lexists(managed_blender().parent)
        ):
            raise
        if not isinstance(exc, FileNotFoundError):
            LOG.warning("Cannot use Blender from PATH: %s", exc)
        LOG.info("Installing Blender in the PhysBooth user directory…")
        binary = _install()
    LOG.info("Blender ready at %s", binary)
    return binary
