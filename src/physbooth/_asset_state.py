# SPDX-License-Identifier: Apache-2.0
"""Local library metadata. Ordinary camera sessions never contact the Hub."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from ._asset_manifest import REPO, check_files, revision_id

STATE = ".physbooth/asset-lock.json"
JOURNAL = ".physbooth/pending.json"


def safe(root, name):
    path = root / name
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError(f"Refusing redirected asset path: {path}")
    return path


def checksum(path):
    if not path.exists():
        return None
    digest = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sync(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def store(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
            sync(path.parent)
        finally:
            tmp.unlink(missing_ok=True)


def state(root):
    path = safe(root, STATE)
    if not path.is_file():
        return None
    data = json.loads(path.read_bytes())
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 1
        or data.get("repository") != REPO
        or not isinstance(data.get("scenes"), dict)
        or not isinstance(data.get("presets"), bool)
    ):
        raise ValueError(f"Invalid asset lock: {path}")
    revision_id(data.get("revision"))
    check_files(data.get("files"))
    return data


@contextmanager
def library_lock(root, *, writer=False):
    """Serialize publication and protect readers while they snapshot scene files."""
    if not root.is_dir() or os.name != "posix":
        yield
        return
    import fcntl

    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if writer else fcntl.LOCK_SH)
        if not writer and (root / JOURNAL).exists():
            raise RuntimeError(
                "Interrupted asset update. Rerun setup scenes before using this library."
            )
        yield
    finally:
        os.close(fd)


def provenance(root, key, hashes):
    """Describe managed inputs only when they still match the installed release."""
    if "input.blend" not in hashes or not (root / STATE).is_file():
        return None
    root = root.resolve()
    lock = state(root)
    if key not in lock["scenes"]:
        return None
    scene = lock["scenes"][key]
    for name in scene["files"]:
        if name.endswith(".blend"):
            actual = hashes["input.blend"]
        elif name.startswith("props/") and name.endswith(".json.gz"):
            actual = hashes.get("prop-" + Path(name).name)
            if not actual:
                actual = checksum(safe(root, name))
        else:
            actual = checksum(safe(root, name))
        if actual != lock["files"][name]:
            return None
    return dict(
        repository=REPO, revision=lock["revision"], scene_version=scene["version"]
    )
