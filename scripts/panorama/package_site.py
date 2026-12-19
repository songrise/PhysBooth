"""Build independent GitHub Pages and Cloudflare Workers Static Assets directories."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil

import build
from PIL import Image

SITE = build.ROOT / "website"
ORIGIN = "https://physbooth-pano.songrise.workers.dev"
HEADERS = """/*
  Access-Control-Allow-Origin: *
  X-Content-Type-Options: nosniff
/panoramas/*.jpg
  Cache-Control: public, max-age=31536000, immutable
/panoramas/index.json
  Cache-Control: public, max-age=0, must-revalidate
"""


def pages(dest, origin=ORIGIN):
    # Keep previews on local files. Only the Pages artifact uses the CDN.
    marker = '<script defer src="panorama.js?'
    html = (SITE / "index.html").read_text()
    if html.count(marker) != 1:
        raise ValueError("Cannot locate panorama script")
    html = html.replace(marker, f'<script data-panorama-root="{origin}/panoramas/" defer src="panorama.js?')
    dest.mkdir(parents=True)
    for name in ("assets", "fonts", "scenes"):
        shutil.copytree(SITE / name, dest / name)
    for path in SITE.iterdir():
        if path.suffix in {".js", ".css", ".json"} and path.is_file():
            shutil.copy2(path, dest / path.name)
    (dest / "index.html").write_text(html)
    (dest / ".nojekyll").touch()


def expected_files():
    sizes = {"thumb.jpg": (256, 160)}
    for face in build.FACES:
        sizes[f"{face}.jpg"] = (256, 256)
        for tag, grid, size in [(1, 1, 512), (2, 2, 512), (4, 4, 512), ("hd", 4, 768)]:
            for x in range(grid):
                for y in range(grid):
                    sizes[f"{face}-{tag}-{x}-{y}.jpg"] = (size, size)
    return sizes


def check_render(folder, cameras, shutter):
    job = json.loads((folder / "job.json").read_text())
    if (job["width"], job["samples"], job["viewports"], job["shutter_seconds"]) != (
            9216, 128, cameras, shutter):
        raise ValueError(f"Stale or incomplete job in {folder}")
    log = (folder / "render.log").read_text(errors="replace")
    match = re.search(r"QUALITY 9216 spp 128 bounces (\d+) adaptive False", log)
    if (not match or int(match[1]) < 10 or log.count("Sample 128/128") < len(cameras)
            or log.count(f"blur {shutter is not None} frames") != len(cameras)):
        raise ValueError(f"Render settings or completion check failed in {folder}")


def pack_scene(work, root, scene):
    manifest = json.loads((build.ROOT / "assets/scenes/manifests" / f"{scene}.json").read_text())
    lighting = manifest.get("lighting", {})
    cameras = manifest["initial_viewports"]
    shutter = json.loads(build.SHUTTERS.read_text()).get(scene)
    conditions = {}
    sizes = expected_files()
    for condition in lighting.get("conditions", ["authored"]):
        folder = work / scene / condition
        check_render(folder, cameras, shutter)
        views = conditions[condition] = {}
        for name in cameras:
            dest = root / scene / condition / name
            src = folder / name
            with Image.open(src.with_suffix(".png")) as png:
                if png.size != (9216, 4608):
                    raise ValueError(f"Wrong source size for {src}")
            meta = build.tiles(src, dest, compact_hd=True)
            if (meta.get("hdTileSize") != 768 or not set(meta["links"]) <= cameras.keys() - {name}
                    or {p.name for p in dest.iterdir()} != sizes.keys()):
                raise ValueError(f"Unexpected tiles or links for {dest}")
            for file, dimensions in sizes.items():
                with Image.open(dest / file) as jpg:
                    if jpg.size != dimensions or jpg.format != "JPEG":
                        raise ValueError(f"Invalid tile {dest / file}")
                    jpg.load()
            views[name] = meta
    return dict(default=lighting.get("default", "authored"), conditions=conditions)


def worker_config(dest, catalog):
    public = dest / "public"
    (public / "panoramas/index.json").write_text(json.dumps(catalog, indent=2, allow_nan=False) + "\n")
    (public / "_headers").write_text(HEADERS)
    config = dict(name="physbooth-pano", workers_dev=True, preview_urls=False,
                  compatibility_date="2026-01-01",
                  assets=dict(directory="./public", html_handling="none", not_found_handling="none"))
    (dest / "wrangler.json").write_text(json.dumps(config, indent=2) + "\n")


def worker(dest, work):
    with (build.ROOT / "docs/scene-inventory.csv").open() as file:
        ids = [row["scene_id"] for row in csv.DictReader(file)]
    if len(ids) != 50 or len(set(ids)) != 50 or any(not re.fullmatch("[a-z0-9_]+", s) for s in ids):
        raise ValueError("Expected the 50 public scene IDs")
    dest.mkdir(parents=True)
    root = dest / "public/panoramas"
    catalog = {}
    build.cv2.setNumThreads(2)
    for i, scene in enumerate(ids, 1):
        catalog[scene] = pack_scene(work, root, scene)
        print(f"{i}/{len(ids)} verified {scene}", flush=True)
    count = sum(len(v) for item in catalog.values() for v in item["conditions"].values())
    if count != 82 or count * len(expected_files()) + 1 > 20_000:
        raise ValueError(f"Unexpected panorama count or asset limit exceeded: {count}")
    worker_config(dest, catalog)
    print(f"Ready: {count} panoramas, {count * len(expected_files())} JPEGs and index.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("pages", "worker"))
    parser.add_argument("output", type=Path, help="New directory outside website/")
    parser.add_argument("--work", type=Path, help="Private 9K render cache, required for worker")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(SITE.resolve()):
        parser.error("Keep release artifacts outside website/")
    if args.target == "pages":
        pages(args.output)
    elif args.work:
        worker(args.output, args.work)
    else:
        parser.error("Missing --work")
