"""Pin an audited HF dataset revision for offline verification and selective setup."""

import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def build(revision, scenes, presets, internal):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Use a full dataset commit SHA")
    files = {}
    for base, name, prefix in (
        (scenes, "SHA256SUMS.scenes", ""),
        (presets, "SHA256SUMS.presets", ""),
        (internal, "SHA256SUMS", "internal/"),
    ):
        checks = base / name
        if base == scenes and not checks.exists():
            checks = base / "SHA256SUMS"
        for line in checks.read_text().splitlines():
            digest, path = line.split("  ", 1)
            if not re.fullmatch(
                r"(?:[a-z_]+/)*[a-z0-9_]+\.(?:blend|json(?:\.gz)?)", path
            ):
                raise ValueError(path)
            if not re.fullmatch("[0-9a-f]{64}", digest) or prefix + path in files:
                raise ValueError(line)
            files[prefix + path] = digest
    catalog = (scenes / "catalog.json").read_bytes()
    if hashlib.sha256(catalog).hexdigest() != files.pop("catalog.json"):
        raise ValueError("Invalid catalog")
    rows = json.loads(catalog)
    public = {p for row in rows for p in row["files"]}
    if len(rows) != 50 or public != {p for p in files if p.startswith("scenes/")}:
        raise ValueError("Unexpected public release")
    props = {}
    for name in files:
        if not name.startswith("poses/"):
            continue
        data = (presets / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != files[name]:
            raise ValueError(name)
        shots = json.loads(data)["shots"]
        ids = sorted({k for shot in shots.values() for k in shot.get("props", [])})
        if ids:
            props[Path(name).stem] = ids
            for key in ids:
                for ext in (".json", ".json.gz"):
                    if f"props/{key}{ext}" not in files:
                        raise ValueError(key)
    return dict(revision=revision, props=props, files=files)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("revision")
    cli.add_argument("scenes", type=Path)
    cli.add_argument("presets", type=Path)
    cli.add_argument("internal", type=Path)
    data = build(**vars(cli.parse_args()))
    (ROOT / "src/physbooth/_asset_lock.json").write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n"
    )
