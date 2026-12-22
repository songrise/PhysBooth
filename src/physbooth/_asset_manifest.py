# SPDX-License-Identifier: Apache-2.0
"""Resolve one immutable dataset snapshot. No Hub imports during shooting."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import re

from .catalog import _INTERNAL_SCENES, _SCENE_VERSION

REPO = "Ruixiang/PhysBooth"
LEGACY = "264b4c9e3d4690b4aeecd0b8da8bf2e67c246503"  # 0.3.0 migration only
ID = r"[a-z0-9_]+"
FILE = re.compile(
    rf"(?:(?:internal/)?scenes/(?:{ID}\.blend|(?:collision|manifests)/{ID}\.json)"
    rf"|(?:anchors|poses)/{ID}\.json|props/{ID}\.json(?:\.gz)?)"
)


def revision_id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{40}", value):
        raise ValueError("Use a full 40-character HF commit SHA for --revision")
    return value


def check_files(files):
    if not isinstance(files, dict) or not all(
        isinstance(name, str)
        and FILE.fullmatch(name)
        and isinstance(value, str)
        and re.fullmatch("[a-f0-9]{64}", value)
        for name, value in files.items()
    ):
        raise ValueError("Unsafe asset path or invalid SHA-256")


def parse(revision, read, sizes):
    """read(name) supplies bytes from this commit only. Never trust paths from metadata."""
    revision_id(revision)
    files = {}
    for name, prefix, allowed in (
        ("SHA256SUMS.scenes", "", ("scenes/",)),
        ("SHA256SUMS.presets", "", ("poses/", "anchors/", "props/")),
        ("internal/SHA256SUMS", "internal/", ("scenes/",)),
    ):
        for line in read(name).decode().splitlines():
            digest, sep, path = line.partition("  ")
            if (
                not sep
                or prefix + path in files
                or not (
                    path.startswith(allowed)
                    or (name == "SHA256SUMS.scenes" and path == "catalog.json")
                )
            ):
                raise ValueError(f"Invalid or duplicate entry in {name}")
            files[prefix + path] = digest

    def verified(name):
        data = read(name)
        if sha256(data).hexdigest() != files.get(name):
            raise ValueError(f"SHA-256 mismatch in {name}")
        return json.loads(data)

    rows = verified("catalog.json")
    files.pop("catalog.json")
    check_files(files)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Invalid scene catalog")
    versions = {}
    public = set()
    for row in rows:
        key = row["id"]
        if (
            not re.fullmatch(ID, key)
            or key in versions
            or key in _INTERNAL_SCENES
            or key == "studio"
            or not isinstance(row["scene_version"], str)
            or not _SCENE_VERSION.fullmatch(row["scene_version"])
        ):
            raise ValueError("Invalid or duplicate scene in catalog")
        required = {f"scenes/{key}.blend", f"scenes/manifests/{key}.json"}
        if not isinstance(row["files"], list) or len(set(row["files"])) != len(
            row["files"]
        ):
            raise ValueError(f"Expected unique files for {key}")
        group = set(row["files"])
        if not required <= group <= required | {f"scenes/collision/{key}.json"}:
            raise ValueError(f"Inconsistent scene files for {key}")
        public.update(group)
        versions[key] = row["scene_version"]
    if public != {k for k in files if k.startswith("scenes/")}:
        raise ValueError("Catalog and scene checksums disagree")
    for path in files:
        if (
            path.startswith("internal/")
            and path.split("/")[-1].split(".")[0] not in _INTERNAL_SCENES
        ):
            raise ValueError("Unknown internal scene")
        if path not in sizes or not isinstance(sizes[path], int) or sizes[path] < 0:
            raise ValueError(f"Missing HF file metadata for {path}")
    for key in _INTERNAL_SCENES:
        if (
            not {
                f"internal/scenes/{key}.blend",
                f"internal/scenes/manifests/{key}.json",
            }
            <= files.keys()
        ):
            raise ValueError(f"Missing internal scene {key}")
        versions[key] = verified(f"internal/scenes/manifests/{key}.json")[
            "scene_version"
        ]

    for path in files:
        if (
            path.startswith(("poses/", "anchors/"))
            and path.split("/")[-1][:-5] not in versions
        ):
            raise ValueError(f"Unknown scene in {path}")

    def dependencies(path):
        key = path.split("/")[-1][:-5]
        library = verified(path)
        if (
            library["version"] != 1
            or library["scene"] != key
            or library["scene_version"] != versions[key]
        ):
            raise ValueError(f"Incompatible pose library for {key}")
        props = sorted(
            {p for shot in library["shots"].values() for p in shot.get("props", [])}
        )
        for prop in props:
            if not re.fullmatch(ID, prop) or any(
                f"props/{prop}{ext}" not in files for ext in (".json", ".json.gz")
            ):
                raise ValueError(f"Missing or invalid prop for {key}")
        return key, props

    with ThreadPoolExecutor(max_workers=4) as pool:
        props = dict(
            pool.map(dependencies, [k for k in files if k.startswith("poses/")])
        )
    return dict(
        revision=revision,
        files=files,
        versions=versions,
        props=props,
        sizes={k: sizes[k] for k in files},
    )


def resolve(revision=None):
    if revision is not None:
        revision_id(revision)
    from huggingface_hub import HfApi, hf_hub_download
    from pathlib import Path

    try:
        info = HfApi().dataset_info(
            REPO, revision=revision or "main", files_metadata=True
        )
        sha = revision_id(info.sha)
        if revision and revision != sha:
            raise ValueError("HF returned a different revision")
        sizes = {f.rfilename: f.size for f in info.siblings}

        def read(name):
            return Path(
                hf_hub_download(REPO, name, repo_type="dataset", revision=sha)
            ).read_bytes()

        return parse(sha, read, sizes)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("Unsupported PhysBooth asset metadata") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError(
            f"Cannot read {REPO} metadata ({type(exc).__name__}). Check the network and revision."
        ) from exc
