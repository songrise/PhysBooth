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


def staging_links(base, repo):
    """Optional pose bindings and prop meshes are installed independently."""
    for folder, pattern in (("poses", "*.json"), ("anchors", "*.json"),
                            ("props", "*.json"), ("props", "*.json.gz")):
        source = base / folder
        if not source.exists():
            source = repo / "assets" / folder
        for file in sorted(source.glob(pattern)):
            yield file.resolve(strict=True), Path(folder) / file.name


def plan_links(base, repo):
    """Resolve the entire official library before creating any links."""
    with (repo / "docs/scene-inventory.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            scene = row["scene_id"]
            blend = Path("scenes") / row["blend_filename"]
            yield (base / blend).resolve(strict=True), blend
            for folder, name in (("manifests", scene + ".json"),
                                 ("collision", row["same_name_collision_json"])):
                if not name:
                    continue
                relative = Path("scenes") / folder / name
                source = base / relative
                if not source.exists() and not source.is_symlink():
                    source = repo / "assets" / relative
                yield source.resolve(strict=True), relative
    for file in sorted((base / "human").glob("*.blend")):
        yield file.resolve(strict=True), Path("human") / file.name
    yield from staging_links(base, repo)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "library", type=Path, help="Folder containing scenes/ and human/"
    )
    base = parser.parse_args().library.resolve(strict=True)
    repo = Path(__file__).resolve().parents[1]
    target = repo / "assets-local"
    links = list(plan_links(base, repo))
    for subdir in ("", "scenes", "scenes/collision", "scenes/manifests", "human", "poses", "props", "anchors"):
        path = target / subdir
        if path.is_symlink():
            raise ValueError(f"Refusing a directory symlink: {path}")
        path.mkdir(exist_ok=True)
    for source, relative in links:
        link(source, target / relative)
    print(f"Linked {len(list(target.rglob('*.blend')))} blends in {target}")


if __name__ == "__main__":
    main()
