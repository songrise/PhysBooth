# SPDX-License-Identifier: Apache-2.0
"""Versioned HF downloads for the explicit setup CLI only."""

from contextlib import contextmanager
import json
import logging
import re
import shutil
from pathlib import Path

from ._runtime import asset_root
from ._asset_manifest import (
    ID,
    LEGACY,
    REPO as _REPO,
    check_files,
    resolve,
    revision_id,
)
from ._asset_state import checksum, library_lock, safe, state, store
from ._asset_update import compare, publish, recover
from .catalog import _INTERNAL_SCENES, _manifest, _collision_rules

LOG = logging.getLogger("physbooth.setup")
_DEFAULT = ("subway_platform", *_INTERNAL_SCENES)


def _select(lock, scenes, *, all_scenes=False, presets=False):
    files = lock["files"]
    if presets:
        return {
            k: v
            for k, v in files.items()
            if k.startswith(("props/", "anchors/", "poses/"))
        }
    if all_scenes:
        return files
    chosen = set(scenes or _DEFAULT)
    names = set()
    for scene in chosen:
        base = "internal/scenes" if scene in _INTERNAL_SCENES else "scenes"
        blend = f"{base}/{scene}.blend"
        if blend not in files:
            raise ValueError(f"Unknown scene ID: {scene!r}. Use a PhysBooth scene ID.")
        names.update((blend, f"{base}/manifests/{scene}.json"))
        for extra in (f"{base}/collision", "poses", "anchors"):
            path = f"{extra}/{scene}.json"
            if path in files:
                names.add(path)
        for prop in lock["props"].get(scene, ()):
            names.update((f"props/{prop}.json", f"props/{prop}.json.gz"))
    return {k: files[k] for k in sorted(names)}


def _download(stage, revision, paths):
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise RuntimeError(
            "Could not load huggingface_hub. To repair the installation, run "
            "python -m pip install 'huggingface_hub>=0.32,<2'."
        ) from exc
    LOG.info("Fetching %d files from %s at %s…", len(paths), _REPO, revision[:12])
    try:
        snapshot_download(
            repo_id=_REPO,
            repo_type="dataset",
            revision=revision,
            local_dir=stage,
            allow_patterns=paths,
            max_workers=4,
        )
    except Exception as exc:
        # Never echo an authenticated URL, request header or token.
        raise RuntimeError(
            f"HF download failed for {_REPO} ({type(exc).__name__}). "
            "Check network and disk space. For private access, sign in with "
            "hf auth login or set HF_TOKEN, then retry setup."
        ) from exc


def _snapshot(root, revision, *, offline=False):
    if revision:
        revision_id(revision)
        path = safe(root, f".physbooth/manifests/{revision}.json")
        if path.is_file():
            snapshot = json.loads(path.read_bytes())
            if snapshot["revision"] != revision:
                raise ValueError("Mismatched cached snapshot")
            check_files(snapshot["files"])
            return snapshot
    if offline:
        raise FileNotFoundError("Missing local manifest. Run setup scenes online once.")
    LOG.info("Resolving %s at %s…", _REPO, revision or "main")
    return resolve(revision)


def _legacy(root):
    """Only adopt files from a known release. Never infer ownership from a name."""
    if not any(
        (root / d).exists()
        for d in ("scenes", "internal/scenes", "poses", "props", "anchors")
    ):
        return None
    manifest = _snapshot(root, LEGACY)
    files = {}
    for name, expected in manifest["files"].items():
        path = root / name
        if path.is_file() and path.resolve() == path:
            if checksum(path) == expected:
                files[name] = expected
            else:
                LOG.warning("Unmanaged file preserved: %s", path)
    if not files:
        return None
    LOG.info("Recognized %d files from SDK 0.3.0", len(files))
    scenes = {Path(k).stem for k in files if k.endswith(".blend")}
    presets = all(k in files for k in _select(manifest, (), presets=True))
    return dict(files=files, revision=LEGACY, scenes=scenes, presets=presets)


def _wanted(snapshot, ids, presets):
    groups, files = {}, {}
    for key in sorted(ids):
        paths = _select(snapshot, [key])
        files.update(paths)
        groups[key] = dict(version=snapshot["versions"][key], files=sorted(paths))
    if presets:
        files.update(_select(snapshot, (), presets=True))
    check_files(files)
    return dict(
        schema_version=1,
        repository=_REPO,
        revision=snapshot["revision"],
        files=files,
        scenes=groups,
        presets=presets,
    )


def _check(root, lock, ids, presets, all_scenes):
    if not lock:
        raise FileNotFoundError(
            "No managed assets. Run setup scenes online once to install or migrate."
        )
    snapshot = _snapshot(root, lock["revision"], offline=True)
    keys = snapshot["versions"] if all_scenes else ids
    if keys or presets:
        files = _wanted(snapshot, keys, presets or all_scenes)["files"]
    else:
        files = lock["files"]
    for name, value in files.items():
        path = safe(root, name)
        if not path.is_file():
            raise FileNotFoundError(f"Missing {name}. Run setup scenes to repair.")
        if checksum(path) != value or lock["files"].get(name) != value:
            raise ValueError(
                f"SHA-256 mismatch or unmanaged file: {path}. Nothing overwritten."
            )
    _validate_sidecars(root, root, snapshot, files, set())
    LOG.info("Verified %d files offline at %s.", len(files), lock["revision"][:12])


def _validate_sidecars(root, stage, snapshot, files, pending):
    """Reject unsupported metadata before replacing any working scene."""
    for name in files:
        if "/manifests/" not in name and "/collision/" not in name:
            continue
        key = Path(name).stem
        path = safe(stage if name in pending else root, name)
        if "/manifests/" in name:
            info = _manifest(key, path)[0]
            if info.version != snapshot["versions"][key]:
                raise ValueError(f"Scene version mismatch in {name}")
        else:
            _collision_rules(key, path)


def _install(root, snapshot, planned, previous, dry_run):
    revision = snapshot["revision"]
    files = planned["files"]
    changes, conflicts = compare(root, previous, files)
    stage = safe(root, ".physbooth/staging/" + revision)
    pending = [k for k in changes if k in files]
    fetch = [k for k in pending if checksum(safe(stage, k)) != files[k]]
    required = sum(snapshot["sizes"][k] for k in fetch)
    LOG.info(
        "%s: %d changed, %d reused, %d downloads (%.2f MiB), %d conflicts",
        revision[:12],
        len(changes),
        len(files) - len(pending) - len(files.keys() & set(conflicts)),
        len(fetch),
        required / 2**20,
        len(conflicts),
    )
    if dry_run:
        for name, old in changes.items():
            kind = (
                "remove obsolete"
                if name not in files
                else ("update" if old else "install")
            )
            LOG.info("%s %s", kind, name)
    if conflicts:
        raise ValueError(
            "Local modifications or unknown files: "
            + ", ".join(conflicts)
            + ". Nothing overwritten. Choose another directory with --assets."
        )
    if dry_run:
        return
    if required > shutil.disk_usage(root).free:
        raise OSError(f"Insufficient disk space. Need {required} bytes on {root}.")
    if fetch:
        stage.mkdir(mode=0o700, parents=True, exist_ok=True)
        for k in fetch:
            safe(stage, k).unlink(missing_ok=True)
        _download(stage, revision, fetch)
    for name in pending:
        path = safe(stage, name)
        if checksum(path) != files[name]:
            path.unlink(missing_ok=True)
            raise RuntimeError(
                f"Missing file or SHA-256 mismatch: {name}. No assets installed."
            )
    _validate_sidecars(root, stage, snapshot, files, set(pending))
    with library_lock(root, writer=True):
        # The setup lock excludes other installers. Recheck destinations for edits made
        # by a user while the download was in progress.
        for name, original in changes.items():
            if checksum(safe(root, name)) != original:
                raise ValueError(
                    f"Concurrent modification: {name}. Nothing overwritten."
                )
        cached = safe(root, f".physbooth/manifests/{revision}.json")
        if not cached.is_file():
            store(cached, snapshot)
        previous_lock = state(root) or {}
        previous_lock.pop("transaction", None)
        if changes or previous_lock != planned:
            publish(root, stage, changes, planned)
    LOG.info(
        "Dataset verified. %d installed, %d reused.",
        len(pending),
        len(files) - len(pending),
    )


def setup_assets(
    assets=None,
    *,
    scenes=(),
    all_scenes=False,
    presets=False,
    check=False,
    update=False,
    dry_run=False,
    revision=None,
    list_scenes=False,
):
    for key in scenes:
        if not re.fullmatch(ID, key) or key == "studio":
            raise ValueError(f"Invalid scene identifier: {key!r}")
    if revision is not None:
        revision_id(revision)
    root = asset_root(assets).resolve()
    LOG.info("Asset library: %s", root)
    if check or dry_run or list_scenes:
        with library_lock(root):
            current = state(root)
            if check:
                return _check(root, current, scenes, presets, all_scenes)
            if list_scenes:
                snap = _snapshot(root, revision)
                LOG.info("%s at %s", _REPO, snap["revision"])
                for key, version in sorted(snap["versions"].items()):
                    status = "available"
                    if current and key in current["scenes"]:
                        group = _select(snap, [key])
                        status = (
                            "installed"
                            if all(
                                current["files"].get(k) == v and (root / k).exists()
                                for k, v in group.items()
                            )
                            else "differs"
                        )
                    LOG.info("%-28s %s  %s", key, version, status)
                return
    with _writer(root, dry_run):
        current = state(root) or _legacy(root)
        if current and revision and revision != current["revision"] and not update:
            raise ValueError(
                "Different revision already installed. Use --assets for a separate "
                "library or --update to switch the whole managed library."
            )
        pinned = revision or (current["revision"] if current and not update else None)
        snapshot = _snapshot(root, pinned)
        ids = set(current["scenes"]) if current else set()
        removed = ids - snapshot["versions"].keys()
        if removed:
            raise ValueError(
                f"Scenes unavailable in target release: {sorted(removed)}. "
                "Use a separate --assets directory. Nothing overwritten."
            )
        if all_scenes:
            ids.update(snapshot["versions"])
        elif scenes:
            ids.update(scenes)
        elif not presets and not (update and current):
            ids.update(_DEFAULT)
        planned = _wanted(
            snapshot, ids, presets or all_scenes or bool(current and current["presets"])
        )
        _install(root, snapshot, planned, current["files"] if current else {}, dry_run)


@contextmanager
def _writer(root, dry_run):
    if dry_run:
        yield
        return
    import fcntl

    safe(root, ".physbooth").mkdir(parents=True, exist_ok=True)
    with safe(root, ".physbooth/setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with library_lock(root, writer=True):
            recover(root)
        yield
