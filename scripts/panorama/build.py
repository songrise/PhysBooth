"""Build static panorama tiles. Run with the host Python, not Blender Python."""
import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
import json
import os
from pathlib import Path
import re
import subprocess

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORKER = Path(__file__).with_name("render.py")
EXPOSURES = Path(__file__).with_name('exposures.json')
SHUTTERS = Path(__file__).with_name('motion_shutters.json')
FACES = {
    "front": lambda u, v: (u, 1, -v),
    "right": lambda u, v: (1, -u, -v),
    "back": lambda u, v: (-u, -1, -v),
    "left": lambda u, v: (-1, u, -v),
    "up": lambda u, v: (u, v, 1),
    "down": lambda u, v: (u, -v, -1),
}


def project(source, x, y, z):
    """X east, Y north (longitude zero), Z up. Wrap only at the meridian."""
    h, w = source.shape[:2]
    col = w * (.5 + np.arctan2(x, y) / (2*np.pi)) - .5
    row = h * (.5 - np.arctan2(z, np.hypot(x, y)) / np.pi) - .5
    col, row = np.broadcast_arrays(col, np.clip(row, 1, h-2))
    return cv2.remap(source, col.astype('f'), row.astype('f'), cv2.INTER_CUBIC,
                     borderMode=cv2.BORDER_WRAP)


def tiles(src, dest, tile_width=None, *, compact_hd=False):
    # Version only this view so unchanged panoramas stay in the browser cache.
    revision = hashlib.blake2s(digest_size=8)

    def jpg(path, image, quality):
        ok, data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality,
                                                 cv2.IMWRITE_JPEG_OPTIMIZE, 1])
        if not ok:
            raise OSError(path)
        revision.update(data)
        path.write_bytes(data)

    view = json.loads(src.with_suffix('.json').read_text())
    image = cv2.imread(str(src.with_suffix('.png')))
    if image is None or image.shape[1] != 2 * image.shape[0]:
        raise ValueError(f"Missing or invalid equirectangular render: {src}")
    if tile_width is not None:
        if tile_width <= 0 or tile_width % 2 or tile_width > image.shape[1]:
            raise ValueError(f"Expected a positive even width no larger than {image.shape[1]} for {src}")
        if tile_width < image.shape[1]:
            image = cv2.resize(image, (tile_width, tile_width//2), interpolation=cv2.INTER_LANCZOS4)
    dest.mkdir(parents=True, exist_ok=True)
    yaw, pitch = np.radians([view['yaw'], view['pitch']])
    v, u = np.mgrid[-80:80, -128:128] + .5
    scale = np.tan(np.radians(view['hfov']/2)) / 128
    forward = np.cos(pitch) + v * scale * np.sin(pitch)
    thumb = project(image, u*scale*np.cos(yaw) + forward*np.sin(yaw),
                    forward*np.cos(yaw) - u*scale*np.sin(yaw),
                    np.sin(pitch) - v*scale*np.cos(pitch))
    jpg(dest / 'thumb.jpg', thumb, 80)
    # Match the top cube-face sampling density to the equirectangular source.
    # 9K uses 3072px faces, 12K uses 4096px. Keep the three base tiers.
    levels = (1, 2, 4)
    if image.shape[1] >= 8192:
        levels += (8 if image.shape[1] >= 10240 else 6,)
    # maxTiles records resolution in 512px units, even for packed HD tiles.
    view['maxTiles'] = levels[-1]
    edge = levels[-1] * 512
    if compact_hd and levels[-1] > 4:
        view['hdTileSize'] = edge // 4
    u = (np.arange(edge, dtype='f') + .5) * (2 / edge) - 1
    for name, rays in FACES.items():
        face = project(image, *rays(u[None, :], u[:, None]))
        jpg(dest / f'{name}.jpg', cv2.resize(face, (256, 256), interpolation=cv2.INTER_AREA), 78)
        for count in levels:
            size = count * 512
            level = face if size == edge else cv2.resize(face, (size, size), interpolation=cv2.INTER_AREA)
            quality = 86
            if count == levels[-1]:
                quality = 87 if count == 6 else 91
            packed = size == edge and 'hdTileSize' in view
            tag = 'hd' if packed else count
            grid = 4 if packed else count
            tile = size // grid
            for y in range(grid):
                for x in range(grid):
                    patch = level[y*tile:(y+1)*tile, x*tile:(x+1)*tile]
                    jpg(dest / f'{name}-{tag}-{x}-{y}.jpg', patch, quality)
    view['revision'] = revision.hexdigest()
    return view


def build(args, scene):
    if not re.fullmatch('[a-z0-9_]+', scene):
        raise ValueError(scene)
    print(time.strftime('%H:%M:%S'), 'Starting', scene, flush=True)
    manifest = json.loads((args.assets / "manifests" / f"{scene}.json").read_text())
    light = manifest.get('lighting', {})
    views = manifest['initial_viewports']
    result = dict(default=light.get('default', 'authored'), conditions={})
    for condition in light.get('conditions', ['authored']):
        work = args.work.resolve() / scene / condition
        work.mkdir(parents=True, exist_ok=True)
        ev = args.presets.get(scene, {}).get(condition) if args.ev is None else args.ev
        if isinstance(ev, dict) and ev.keys() != views.keys():
            raise ValueError(f'Expected EV per viewport for {scene}/{condition}: {list(views)}')
        for value in ev.values() if isinstance(ev, dict) else [ev]:
            if value is not None and (type(value) not in (int, float) or not -16 <= value <= 16):
                raise ValueError(f'Invalid display EV for {scene}/{condition}: {value}')
        job = dict(blend=str((args.assets / f'{scene}.blend').resolve()), condition=condition,
                   default=light.get('default'), viewports=views, render=list(views),
                   out=str(work), device=args.device, width=args.width, samples=args.samples, ev=ev,
                   shutter_seconds=args.shutters.get(scene), develop_only=args.develop_only)
        job_path = work / 'job.json'
        if args.tiles_only or args.develop_only:
            cached = json.loads(job_path.read_text())
            if cached['viewports'] != views:
                raise ValueError(f"Camera bindings changed, render again: {scene}")
            if cached.get('shutter_seconds') != job['shutter_seconds']:
                raise ValueError(f"Motion shutter changed, render again: {scene}")
        if args.develop_only:
            for key in views:
                if not (work / f'{key}.exr').is_file():
                    raise FileNotFoundError(f'Missing linear render for {scene}/{condition}/{key}. Render this scene once first.')
            job_path = work / 'develop.json'
        if not args.tiles_only:
            job_path.write_text(json.dumps(job))
            with (work / ('develop.log' if args.develop_only else 'render.log')).open('w') as log:
                subprocess.run([args.blender, '-b', '--factory-startup', '--disable-autoexec',
                                '-t', '8', '--python-exit-code', '1', '-P', str(WORKER),
                                '--', str(job_path)], check=True, stdout=log, stderr=subprocess.STDOUT)
        result['conditions'][condition] = {
            key: tiles(work / key, args.output / scene / condition / key, args.tile_width) for key in views
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scenes', nargs='*')
    parser.add_argument('--missing', action='store_true', help='Add unpublished scenes from the asset catalog')
    parser.add_argument('--jobs', type=int, default=1, help='Maximum concurrent Blender processes')
    parser.add_argument('--work', type=Path, required=True, help='Private cache for Blender output')
    parser.add_argument('--assets', type=Path, default=ROOT / 'assets-local/scenes')
    parser.add_argument('--output', type=Path, default=ROOT / 'website/panoramas')
    parser.add_argument('--blender', default=os.environ.get('BLENDER_BIN', 'blender'))
    parser.add_argument('--device', default='OPTIX')
    parser.add_argument('--samples', type=int, default=128)
    parser.add_argument('--width', type=int, default=9216)
    parser.add_argument('--tile-width', type=int, help='Downsample panoramas to this width before tiling, keeping the cached render intact')
    parser.add_argument('--ev', type=float)
    parser.add_argument('--presets', type=Path, default=EXPOSURES, help='JSON display EV by scene and lighting')
    reuse = parser.add_mutually_exclusive_group()
    reuse.add_argument('--tiles-only', action='store_true', help='Tile cached PNGs without changing their exposure')
    reuse.add_argument('--develop-only', action='store_true', help='Apply updated display EV to cached EXRs and retile')
    args = parser.parse_args()
    args.presets = json.loads(args.presets.read_text())
    args.shutters = json.loads(SHUTTERS.read_text())
    if args.tiles_only and args.ev is not None:
        parser.error('Use --develop-only to apply --ev to cached EXRs')
    if args.work.resolve().is_relative_to(args.output.resolve()):
        parser.error('Keep private renders outside the published directory')
    path = args.output / 'index.json'
    catalog = json.loads(path.read_text()) if path.exists() else {}
    if args.missing:
        if args.scenes:
            parser.error('Use --missing or explicit scene IDs')
        files = sorted((args.assets / 'manifests').glob('*.json'))
        if not files:
            parser.error('No scene manifests found')
        args.scenes = [f.stem for f in files if f.stem not in catalog]
    elif not args.scenes:
        parser.error('Specify scene IDs or --missing')
    if args.jobs < 1:
        parser.error('Expected a positive number of jobs')
    cv2.setNumThreads(2)
    failures = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        tasks = {pool.submit(build, args, s): s for s in dict.fromkeys(args.scenes)}
        for task in as_completed(tasks):
            scene = tasks[task]
            try:
                catalog[scene] = task.result()
            except Exception as exc:
                failures.append(scene)
                print(time.strftime('%H:%M:%S'), 'Failed', scene, exc, flush=True)
                continue
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(catalog, indent=2) + '\n')
            temp.replace(path)
            print(time.strftime('%H:%M:%S'), 'Published', scene, len(catalog), flush=True)
    if failures:
        raise SystemExit('Failed scenes: ' + ', '.join(failures))


if __name__ == '__main__':
    main()
