"""Build local, user-facing PhysBooth archives without packaging the checkout."""

import argparse
import csv
from email.parser import BytesParser
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from physbooth import __version__
from physbooth.catalog import _collision_rules, _manifest

LICENSE_EXPRESSION = "Apache-2.0 AND GPL-3.0-or-later"
LICENSE_FILES = ("LICENSE", "NOTICE", "LICENSES/Apache-2.0.txt", "LICENSES/GPL-3.0-or-later.txt")
KIT = """
README.md PYPI.md pyproject.toml setup.py MANIFEST.in tools/link_assets.py
docs/action-feedback.md docs/scene-catalog.md docs/scene-inventory.csv
docs/staging.md docs/tasks.zh.md services/lifting/README.md
docs/installation.md docs/characters.md docs/camera-simulation.md
docs/task-control.md docs/recording-replay.md examples/subway.json
assets/scenes/manifests/example.json
""".split()
LIFTING = """
scripts/setup_lifting.sh services/__init__.py services/lifting/__init__.py
services/lifting/Dockerfile services/lifting/Dockerfile.dockerignore
services/lifting/model.py services/lifting/multiview.py services/lifting/profiling.py
services/lifting/requirements.txt services/lifting/server.py
""".split()


def scene_files(root):
    """Validate sidecars with the SDK, without its custom-scene fallbacks."""
    with (root / "docs/scene-inventory.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if not rows or len({r["scene_id"] for r in rows}) != len(rows):
        raise ValueError("Expected distinct release scenes")
    files = []
    for row in rows:
        scene = row["scene_id"]
        if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+){1,2}", scene):
            raise ValueError(f"Invalid scene ID: {scene}")
        name = scene + ".json"
        collision = row["same_name_collision_json"]
        if row["blend_filename"] != scene + ".blend" or collision not in ("", name):
            raise ValueError(f"Invalid asset filenames for {scene}")
        for folder, validate in (("manifests", _manifest), ("collision", _collision_rules)):
            rel = Path("assets/scenes") / folder / name
            path = root / rel
            if folder == "collision" and not collision:
                if path.exists():
                    raise ValueError(f"Undeclared collision rules: {rel}")
                continue
            if not path.is_file():
                raise FileNotFoundError(path)
            result = validate(scene, path)
            if folder == "manifests" and result[0].version is None:
                raise ValueError(f"Missing scene_version: {rel}")
            files.append(rel)
    return files


def tracked(*patterns):
    # Select versioned paths, but take the current contents for local candidates.
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--", *patterns], cwd=ROOT
    ).decode().split("\0")
    return [Path(name) for name in names if name]


def archive(target, paths, *, prefix="", strip=None):
    with ZipFile(target, "x", compression=ZIP_DEFLATED) as out:
        for rel in sorted(paths):
            path = ROOT / rel
            if not path.is_file() or path.resolve() != path:
                raise ValueError(f"Expected a regular release file: {rel}")
            name = rel.relative_to(strip) if strip else rel
            out.write(path, Path(prefix) / name)


def build(out, *, native=False):
    metadata = scene_files(ROOT)
    runtime = tracked("src/physbooth/*.py", "src/physbooth/_engine/optics.c", "src/physbooth/profiles/*.json",
                      "src/physbooth/icons/*.png", "src/physbooth/viewer.html")
    guides = tracked("docs/media/*.jpg", "docs/reference/*.md", "docs/reference/*.json", "docs/examples/*.py",
                     "examples/*.py", "examples/*.yaml")
    base = f"physbooth-{__version__}"
    out = out.absolute()
    if out.exists():
        raise FileExistsError(f"Choose a new output directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        products = work / "products"
        products.mkdir()
        kit = products / f"{base}-sdk.zip"
        archive(kit, [*map(Path, LICENSE_FILES), *map(Path, KIT), *runtime, *guides, *metadata],
                prefix=base)
        archive(products / f"{base}-lifting.zip", map(Path, LIFTING), prefix=base)
        archive(products / f"{base}-scene-metadata.zip", metadata, strip="assets")
        # Build from the actual clean kit so local build/ and egg-info cannot leak.
        with ZipFile(kit) as z:
            z.extractall(work)
        subprocess.run(
            [sys.executable, "-c",
             "from setuptools.build_meta import build_wheel; build_wheel('../products')"],
            check=True, cwd=work / base, stdout=subprocess.DEVNULL,
            env=dict(os.environ, PHYSBOOTH_BUILD_NATIVE="1" if native else "0"),
        )
        wheel, = products.glob("*.whl")
        with ZipFile(wheel) as z:
            prefix = f"{base}.dist-info/"
            actual = {n for n in z.namelist() if not n.startswith(prefix)}
            expected = {p.relative_to("src").as_posix() for p in runtime}
            if native:
                suffix = ".dll" if sys.platform == "win32" else ".so"
                expected.add("physbooth/_engine/_optics" + suffix)
            if not wheel.name.startswith(f"{base}-py3-none-") or wheel.name.endswith("-any.whl") == native:
                raise ValueError(f"Unexpected wheel tag: {wheel.name}")
            if actual != expected or prefix + "METADATA" not in z.namelist():
                raise ValueError(f"Unexpected wheel layout: {actual ^ expected}")
            headers = BytesParser().parsebytes(z.read(prefix + "METADATA"), headersonly=True)
            if headers.get("License-Expression") != LICENSE_EXPRESSION:
                raise ValueError("Expected both SDK and Blender backend licenses in the wheel")
            if set(headers.get_all("License-File", [])) != set(LICENSE_FILES):
                raise ValueError("Missing or unexpected license files in wheel metadata")
            for name in LICENSE_FILES:
                if z.read(prefix + "licenses/" + name) != (ROOT / name).read_bytes():
                    raise ValueError(f"Incorrect license text: {name}")
        sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                for p in sorted(products.iterdir())]
        (products / "SHA256SUMS").write_text("".join(sums), encoding="utf-8")
        products.rename(out)
    print(f"Built {out} with {len(runtime)} runtime files and {len(metadata)} scene files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--native", action="store_true", help="Build a platform wheel with C optics")
    args = parser.parse_args()
    build(args.output_dir, native=args.native)
