"""Create only individual, ignored file links. Never write through a link."""

import csv
from pathlib import Path
import argparse


def link(source, destination):
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink() and destination.resolve() == source:
        return
    destination.symlink_to(source)  # fail closed if a different file exists


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "library", type=Path, help="Folder containing scenes/ and human/"
    )
    base = parser.parse_args().library.resolve(strict=True)
    repo = Path(__file__).resolve().parents[1]
    target = repo / "assets-local"
    for subdir in ("", "scenes", "scenes/collision", "scenes/manifests", "human"):
        path = target / subdir
        if path.is_symlink():
            raise ValueError(f"Refusing a directory symlink: {path}")
        path.mkdir(exist_ok=True)
    with (repo / "docs/scene-inventory.csv").open() as f:
        for row in csv.DictReader(f):
            scene = row["scene_id"]
            link(
                base / "scenes" / row["blend_filename"],
                target / "scenes" / (scene + ".blend"),
            )
            manifest = base / "scenes" / "manifests" / (scene + ".json")
            if manifest.is_file():
                link(manifest, target / "scenes" / "manifests" / manifest.name)
            rules = row["same_name_collision_json"]
            if rules:
                link(
                    base / "scenes/collision" / rules,
                    target / "scenes/collision" / (scene + ".json"),
                )
    for file in sorted((base / "human").glob("*.blend")):
        link(file, target / "human" / file.name)
    print(f"Linked {len(list(target.rglob('*.blend')))} blends in {target}")


if __name__ == "__main__":
    main()
