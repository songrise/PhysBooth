# SPDX-License-Identifier: Apache-2.0
"""Plan changes against installed hashes and publish a whole batch with rollback."""

import json
import os
import shutil
import uuid

from ._asset_manifest import check_files
from ._asset_state import JOURNAL, STATE, checksum, safe, state, store, sync


def compare(root, previous, wanted):
    """Missing files are repairable. Never replace an unrecognized local edit."""
    changes, conflicts = {}, []
    for name in sorted(previous.keys() | wanted.keys()):
        actual = checksum(safe(root, name))
        if actual == wanted.get(name):
            continue
        if actual is not None and actual != previous.get(name):
            conflicts.append(name)
        else:
            changes[name] = actual
    return changes, conflicts


def recover(root):
    journal = safe(root, JOURNAL)
    if not journal.exists():
        return
    data = json.loads(journal.read_bytes())
    token = data["transaction"]
    if uuid.UUID(hex=token).hex != token:
        raise ValueError("Invalid transaction ID")
    old, new = data["old"], data["new"]
    check_files(old)
    check_files(new)
    backup = safe(root, ".physbooth/backup/" + token)
    if (state(root) or {}).get("transaction") != token:
        for name in old.keys() | new.keys():
            dest = safe(root, name)
            actual = checksum(dest)
            if actual == old.get(name):
                continue
            if actual != new.get(name):
                raise ValueError(f"Local changes during recovery. Preserved {dest}")
            if name in old:
                original = safe(backup, name)
                if checksum(original) != old[name]:
                    raise RuntimeError(f"Invalid asset backup: {name}")
                os.replace(original, dest)
            else:
                dest.unlink()
            sync(dest.parent)
    journal.unlink()
    sync(journal.parent)
    if backup.exists():
        shutil.rmtree(backup)


def publish(root, stage, changes, lock):
    """Caller holds the library lock. The atomic state replacement commits the update."""
    token = uuid.uuid4().hex
    backup = safe(root, ".physbooth/backup/" + token)
    old = {k: v for k, v in changes.items() if v is not None}
    new = {k: lock["files"][k] for k in changes if k in lock["files"]}
    try:
        for name in old:
            saved = safe(backup, name)
            saved.parent.mkdir(parents=True, exist_ok=True)
            os.link(safe(root, name), saved)
            sync(saved.parent)
        store(safe(root, JOURNAL), dict(transaction=token, old=old, new=new))
        for name in changes:
            dest = safe(root, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if name not in new:
                dest.unlink()
            else:
                source = safe(stage, name)
                with source.open("rb") as f:
                    os.fsync(f.fileno())
                if name in old:
                    os.replace(source, dest)
                else:
                    os.link(source, dest)
                    source.unlink()
            sync(dest.parent)
        store(safe(root, STATE), dict(lock, transaction=token))
    finally:
        recover(root)
        if backup.exists():
            shutil.rmtree(backup)
