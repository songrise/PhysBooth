"""Build the data-only PhysBooth preset overlay locally. No network or actor assets."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from physbooth import PhysBooth, SceneCatalog, __version__


def check_mesh(path):
    with gzip.open(path, "rb") as stream:
        data = stream.read((16 << 20) + 1)
    if len(data) > 16 << 20:
        raise ValueError(f"{path.name} exceeds the SDK geometry limit")
    obj = json.loads(data)
    if (set(obj) != {"version", "materials", "parts"} or obj["version"] != 1
            or not obj["materials"] or not obj["parts"]
            or any(set(p) != {"vertices", "faces", "material", "smooth"} for p in obj["parts"])):
        raise ValueError(f"Unexpected prop mesh format in {path.name}")


def validate(root, scene_root):
    # The production catalog needs real scene manifests. Keep the read-only
    # scene link outside the upload directory, including during validation.
    with TemporaryDirectory(dir=root.parent) as temp:
        overlay = Path(temp)
        (overlay / "scenes").symlink_to((scene_root / "scenes").resolve(strict=True))
        for folder in ("poses", "props", "anchors"):
            (overlay / folder).symlink_to(root / folder)
        catalog = SceneCatalog(overlay)
        rows, used, anchors, versions = [], set(), set(), set()
        for file in sorted((root / "poses").glob("*.json")):
            scene = file.stem
            versions.add(catalog.get(scene).version)
            shots = catalog.shot_presets(scene)
            opts = catalog.options(scene, actor="XBot")
            if not shots or set(opts.initial_poses) != {shot.initial_pose for shot in shots.values()}:
                raise ValueError(f"Unexpected pose coverage in {scene}")
            for name, shot in sorted(shots.items()):
                # Resolve the initial actions without loading a person or rendering.
                with PhysBooth.from_preset(shot, assets=overlay) as env:
                    if env.scene_info.id != scene:
                        raise ValueError(f"Shot {name} resolved to a different scene")
                used.update(shot.props)
                for prop in shot.props:
                    if json.loads((root / "props" / f"{prop}.json").read_bytes())["kind"] == "environmental":
                        anchors.add(scene)
                props = ", ".join(f"`{p}`" for p in shot.props) or "—"
                rows.append(f"| `{scene}` | `{name}` | `{shot.initial_pose}` | {props} |")
        if used != {p.stem for p in (root / "props").glob("*.json")}:
            raise ValueError("A prop is missing or has no matching shot")
        if anchors != {p.stem for p in (root / "anchors").glob("*.json")}:
            raise ValueError("Unexpected or missing scene anchor file")
        if len(versions) != 1 or None in versions:
            raise ValueError("Expected one compatible scene version")
        return rows, versions.pop()


def build(out, scene_root):
    out = out.absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a fresh output directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as work:
        stage = Path(work) / "upload"
        counts = {}
        entries = []
        for folder in ("props", "poses", "anchors"):
            base = ROOT / "assets" / folder
            files = sorted(base.glob("*.json"))
            counts[folder] = len(files)
            if folder == "props":
                meshes = sorted(base.glob("*.json.gz"))
                if set(meshes) != {p.with_suffix(".json.gz") for p in files}:
                    raise ValueError("Each prop needs one descriptor and one mesh")
                files += meshes
            (stage / folder).mkdir(parents=True)
            for p in files:
                if p.resolve(strict=True) != p or not p.is_file():
                    raise ValueError(f"Expected a regular asset file: {p}")
                dest = stage / folder / p.name
                data = p.read_bytes()
                dest.write_bytes(data)
                if dest.suffix == ".gz":
                    check_mesh(dest)
                else:
                    obj = json.loads(data)
                    if folder in ("poses", "anchors"):
                        keys = {"version", "scene", "scene_version", folder}
                        if folder == "poses":
                            keys.add("shots")
                        if set(obj) != keys:
                            raise ValueError(f"Unexpected fields in {p}")
                entries.append(f"{hashlib.sha256(data).hexdigest()}  {folder}/{p.name}\n")
        rows, version = validate(stage, scene_root)
        template = (ROOT / "docs/templates/hf-presets.md").read_text(encoding="utf-8")
        card = template.replace("@SDK@", __version__).replace("@SCENE_VERSION@", version)
        card = card.replace("@SHOTS@", str(len(rows))).replace("@TABLE@", "\n".join(rows))
        for name, count in counts.items():
            card = card.replace(f"@{name.upper()}@", str(count))
        (stage / "README.md").write_text(card, encoding="utf-8")
        (stage / "SHA256SUMS.presets").write_text("".join(sorted(entries)), encoding="ascii")
        stage.rename(out)
    print(f"{out}  {counts}  shots={len(rows)}  payload_files={len(entries)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--scene-root", type=Path, default=ROOT / "dist/physbooth-scenes-1.0.0")
    args = parser.parse_args()
    build(args.output_dir, args.scene_root)
