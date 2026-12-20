# SPDX-License-Identifier: Apache-2.0
"""Pinned HF downloads for the explicit setup CLI only."""

from hashlib import sha256
import json
import logging
import os
from pathlib import Path

from ._runtime import asset_root
from .catalog import _INTERNAL_SCENES

LOG = logging.getLogger("physbooth.setup")
_REPO = "Ruixiang/PhysBooth"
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


def _matches(path, expected):
    if not path.is_file():
        return False
    digest = sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(4 << 20), b""):
            digest.update(block)
    return digest.hexdigest() == expected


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


def setup_assets(
    assets=None, *, scenes=(), all_scenes=False, presets=False, check=False
):
    lock = json.loads(Path(__file__).with_name("_asset_lock.json").read_text())
    files = _select(lock, scenes, all_scenes=all_scenes, presets=presets)
    root = asset_root(assets).resolve()
    LOG.info("Checking %d dataset files in %s…", len(files), root)
    missing = []
    for name, expected in files.items():
        path = root / name
        if not path.parent.resolve().is_relative_to(root):
            raise ValueError(
                f"Asset directory points outside the library: {path.parent}"
            )
        if not os.path.lexists(path):
            missing.append(name)
        elif not _matches(path, expected):
            raise ValueError(
                f"Existing asset differs from the pinned release: {path}. "
                "Nothing overwritten. Choose a clean directory with --assets."
            )
    if missing and check:
        raise FileNotFoundError(
            f"{len(missing)} dataset files missing in {root}. "
            "Run the same setup command without --check."
        )
    if missing:
        _install(root, lock["revision"], files, missing)
    LOG.info(
        "Dataset verified. %d installed, %d reused.",
        len(missing),
        len(files) - len(missing),
    )


def _install(root, revision, files, missing):
    # Keep Hub partials on the target filesystem across interruptions. An
    # installation never needs a second full copy of the 50-scene library.
    import fcntl

    stage = root / ".physbooth-downloads" / revision
    if stage.resolve() != stage:
        raise ValueError(f"Refusing a redirected download directory: {stage}")
    stage.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (stage / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pending = [n for n in missing if not _matches(root / n, files[n])]
        fetch = [n for n in pending if not _matches(stage / n, files[n])]
        if fetch:
            _download(stage, revision, fetch)
        for name in pending:
            src = stage / name
            if src.resolve() != src or not _matches(src, files[name]):
                if src.is_file() and src.resolve() == src:
                    src.unlink()  # Discard only the bad SDK staging copy.
                raise RuntimeError(
                    f"Missing file or SHA-256 mismatch: {name}. No assets installed."
                )
        # Publish metadata before its blend. Never replace an existing file.
        for name in sorted(pending, key=lambda k: k.endswith(".blend")):
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(stage / name, dest)
            except FileExistsError:
                if not _matches(dest, files[name]):
                    raise
            (stage / name).unlink()
