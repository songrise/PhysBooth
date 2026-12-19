"""Generate portable copies. The build tree is private and never shipped."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from scripts.build_release import ROOT, scene_files
from .portable import encode

WORKER = Path(__file__).with_name("worker.py")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024**2), b""):
            sha.update(block)
    return sha.hexdigest()


def run_blender(args, mode, source, target, report, tmp):
    log = args.work / f"{source.stem}.{mode}.log"
    cmd = [args.blender, "-b", "--factory-startup", "-Y", "-t", "4",
           "--python-exit-code", "1", "--python", WORKER, "--",
           mode, source, target, report]
    env = dict(os.environ, HOME=str(tmp), TMPDIR=str(tmp), BLENDER_USER_CONFIG=str(tmp/"config"),
               XDG_CACHE_HOME=str(tmp/"cache"), PYTHONDONTWRITEBYTECODE="1")
    with log.open("w") as output:
        proc = subprocess.run(cmd, cwd=tmp, env=env, stdout=output, stderr=subprocess.STDOUT)
    text = log.read_text(errors="replace")
    if proc.returncode or (mode == "verify" and
                           ("VERIFIED " not in text or "Warning: Path " in text)):
        raise RuntimeError(f"Inspect {log}")


def process(args, row):
    name = row["scene_id"]
    src = (args.assets / "scenes" / row["blend_filename"]).resolve(strict=True)
    out = args.work / "package/scenes" / row["blend_filename"]
    report = args.work / (name + ".json")
    manifest = json.loads((out.parent / "manifests" / (name + ".json")).read_text())
    if src.stem != name or src == out.resolve() or out.is_symlink():
        raise ValueError("Invalid scene source or destination")
    original = digest(src)
    if out.exists():
        prior = json.loads(report.read_text())
        if (prior.get("original") != original or prior.get("published") != digest(out)
                or prior["before"]["scene"][5] != manifest["scene_version"]):
            raise ValueError(f"Stale work directory for {name}")
        return
    with tempfile.TemporaryDirectory(dir=args.work) as folder:
        tmp = Path(folder)
        raw = tmp / "raw.blend"
        candidate = tmp / out.name
        run_blender(args, "sanitize", src, raw, report, tmp)
        result = json.loads(report.read_text())
        if result["before"]["scene"][4:] != [name, manifest["scene_version"], 1]:
            raise ValueError("Manifest and Blender identity disagree")
        encode(raw, candidate)
        run_blender(args, "verify", candidate, "-", report, tmp)
        if digest(src) != original:
            raise ValueError("Source changed during export")
        result.update(original=original, published=digest(candidate))
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        candidate.rename(out)


def check_workspace(args):
    """Reject source overlap and aliases before writing any metadata or logs."""
    out = args.output_dir
    if out.exists() or out.is_symlink():
        raise FileExistsError("Use a fresh output directory")
    roots = (args.assets.resolve(), args.work.resolve(), out.resolve())
    if any(a.is_relative_to(b) or b.is_relative_to(a)
           for i, a in enumerate(roots) for b in roots[i+1:]):
        raise ValueError("Keep output, source assets and work files separate")
    work = args.work
    if work.is_symlink():
        raise ValueError("Use a private work directory")
    if work.exists():
        if not args.resume and any(work.iterdir()):
            raise FileExistsError("Use a fresh work directory or --resume")
        for p in work.rglob("*"):
            if p.is_symlink() or (not p.is_dir() and
                                   (not p.is_file() or p.stat().st_nlink != 1)):
                raise ValueError(f"Unexpected link or special file: {p}")
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    if work.stat().st_dev != out.parent.stat().st_dev:
        raise ValueError("Use one filesystem for staging and atomic publication")


def build(args):
    check_workspace(args)
    out = args.output_dir
    package = args.work / "package"
    for rel in scene_files(ROOT):
        path = rel.relative_to("assets")
        original = args.assets / path
        if original.read_bytes() != (ROOT / rel).read_bytes():
            raise ValueError(f"Metadata mismatch: {path}")
        (package/path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, package/path)
    with (ROOT/"docs/scene-inventory.csv").open() as f:
        rows = list(csv.DictReader(f))
    failures = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = {pool.submit(process, args, row): row["scene_id"]
                for row in sorted(rows, key=lambda r: -int(r["file_bytes"]))}
        for job in as_completed(jobs):
            name = jobs[job]
            if job.exception():
                failures.append(name)
                print("FAILED", name, job.exception(), flush=True)
            else:
                print("OK", name, flush=True)
    if failures:
        raise RuntimeError(f"Not published: {failures}")
    wanted = {p.relative_to("assets") for p in scene_files(ROOT)}
    wanted.update(Path("scenes") / row["blend_filename"] for row in rows)
    derived = {package/"catalog.json", package/"SHA256SUMS"} if args.resume else set()
    contents = [p for p in package.rglob("*") if p not in derived]
    if (any(p.is_symlink() for p in contents) or
            {p.relative_to(package) for p in contents if p.is_file()} != wanted):
        raise ValueError("Unexpected package contents")
    hashes = {}
    catalog = []
    for row in rows:
        name = row["scene_id"]
        audit = json.loads((args.work / f"{name}.json").read_text())
        path = Path("scenes") / row["blend_filename"]
        hashes[str(path)] = audit["published"]
        catalog.append(dict(id=name, display_name=row["display_name"],
                            scene_version=audit["before"]["scene"][5],
                            files=[str(p) for p in sorted(wanted) if p.stem == name],
                            blend_bytes=(package/path).stat().st_size))
    for path in sorted(wanted):
        if str(path) not in hashes:
            hashes[str(path)] = digest(package/path)
    (package/"catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2))
    hashes["catalog.json"] = digest(package/"catalog.json")
    (package/"SHA256SUMS").write_text("".join(f"{sha}  {p}\n" for p, sha in sorted(hashes.items())))
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    package.rename(out)
    print("Completed", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=ROOT/"assets-local")
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--blender", default=os.getenv("PHYSBOOTH_BLENDER", "blender"))
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    args.assets, args.work, args.output_dir = (
        path.absolute() for path in (args.assets, args.work, args.output_dir))
    build(args)
