# Offline scene tours

Use Blender 4.5 with Cycles and a host Python 3.10+ with NumPy and OpenCV.
The builder reads the same semantic camera names and lighting conditions as
the SDK from `assets-local/scenes/manifests/<scene>.json`. Provide a custom scene
directory containing manifests and blend files via `--assets` if needed.

Run from the PhysBooth repository root. Set BLENDER_BIN to the executable
and choose a writable private cache outside the website. The default device is
OPTIX. Use `--device CPU` for CPU rendering.

```sh
export BLENDER_BIN=/path/to/blender
work=/path/to/private/panorama-cache
python scripts/panorama/build.py --work "$work" --width 9216 --samples 128 record_shop hong_kong yearbook_studio
```

The 50 public scenes have 66 starting views and 82 panoramas. The default
render uses 9216 × 4608 pixels, 128 Cycles samples per pixel with adaptive
sampling disabled, and at least 10 total bounces. Higher authored bounce
limits are preserved. To refresh the entire public set from a complete
installation, use the inventory IDs and an empty staging directory.

```sh
python scripts/panorama/build.py --work "$work" --output "$work/staging" \
    $(tail -n +2 docs/scene-inventory.csv | cut -d, -f1)
```

The following command selects scene IDs absent from the local output index. It
can be repeated after interruption. For a changed scene that is already in
the index, specify its ID explicitly to refresh the whole scene.

```sh
python scripts/panorama/build.py --work "$work" --width 9216 --samples 128 --missing --jobs 2
```

One process writes the shared index, even with concurrent scene jobs.
Each completed entry updates the local index. Check
`<work>/<scene>/<condition>/render.log` for Blender output. Failures leave
other jobs running and produce a nonzero exit code after the queue drains.
Use the default single worker for GPUs with less memory.

For another scene, pass its SDK ID. For an exposure and coverage check, put a low-resolution
run in its own directory and inspect the PNGs before publishing.

```sh
python scripts/panorama/build.py --work "$work/test" --output "$work/test-site" \
    --width 1152 --samples 12 --ev 2 record_shop
python scripts/panorama/build.py --work "$work" --tiles-only record_shop
```

The worker opens the original file without saving. It uses a level panoramic
camera at each published viewpoint, with no added actor, depth of field
or viewfinder overlay. The viewer starts with the authored yaw and pitch,
clamping the initial long-axis field of view to 45–100 degrees. A ray test
between camera centers ignores hidden objects and fog volumes when placing
navigation markers. All published viewpoints remain available in the bottom selector.

## Motion blur

[Motion shutters](motion_shutters.json) lists exposure times in seconds for
animated scenes. Add an entry when publishing a new scene with moving subjects.
Scenes without an entry render at the saved instant. All views and lighting
conditions of a scene use the same duration.

| Motion | Scene | Shutter |
| --- | --- | --- |
| Traffic | Hong Kong, Hachiko Shibuya, Westminster Street | 1/8 s |
| Train and ferry | Subway Platform, Dover White Cliffs | 1/8 s |
| Fish and waves | Aquarium Gallery, Mediterranean Beach | 1/4 s |
| Pedestrians | Boutique Street | 1/4 s |
| Moving exterior | Cable Car | 1/4 s |
| Ferris wheel | Amusement Park | 1/2 s |
| Rain and hanging lamps | Rainy Alley | 1/16 s |
| Rain | Neon Convenience Store | 1/40 s |

The fixed panoramic camera uses the SDK's centered Cycles shutter at the saved
frame. Cycles integrates motion before tiling, keeping one time interval across
all cube faces. Display exposure stays independent. Changing a shutter requires
a fresh render because the cached EXR already contains the motion blur.

## Exposure presets

Edit [exposures.json](exposures.json) to set the AgX display exposure in
stops for each scene and lighting condition. Use `authored` for the saved
lighting of a scene without a day/night selector. A number applies to all
viewpoints of that condition. To set individual exposures, provide a value
for each named viewpoint, as in `"authored": {"default": -1.09, "interior": 1.3}`
for Violet Car. The whole sphere keeps a constant
exposure when panning. Only the web previews use this table. The scene,
photographic camera simulation and SDK stills are independent.

For example, the two keys for Amusement Park specify independent settings.

```json
{
  "amusement_park": {
    "day": -2.6,
    "night": 1.95
  }
}
```

Positive values brighten the display. Adding 1.0 doubles the linear signal
before the tone curve. The command-line option `--ev` overrides all selected
conditions. Use `--presets FILE` for an alternate table. An absent or null
entry enables automatic metering of the starting view and a wide horizontal
band of each panorama. Pick fixed values after reviewing a new location.

The builder hashes the JPEGs for each panorama and writes a `revision` to
the index. The viewer uses it in image URLs so updated views refresh while
unchanged views can stay cached.

Each render stores a linear EXR, the applied exposure in an adjacent `.ev`
file, a display PNG and camera metadata under the private work directory.
After editing the table, apply the new exposure and rebuild JPEGs without
tracing rays or opening the blend file.

```sh
python scripts/panorama/build.py --work "$work" --develop-only afterhours_bar amusement_park
```

Use `--tiles-only` to keep existing PNG colors and just regenerate tiles.
Changes to camera positions, geometry or lighting require a new render.

## Output

The 9K preset gives every tour 3,072 px cube faces with a
6 × 6 top tier. To render directly at 9K or reuse a larger render, choose
one of the following commands.

```sh
python scripts/panorama/build.py --work "$work/9k" --width 9216 --samples 128 record_shop
python scripts/panorama/build.py --work "$work/hd" --tiles-only --tile-width 9216 record_shop
```

The second command downsamples the cached panorama in memory. It preserves the
original PNG and EXR. Use an empty staging directory with `--output` when
changing tiers. The builder leaves older tile files on disk. To keep an existing
preview and standard levels, copy just the new top-level tiles, update
`maxTiles` for each matching viewpoint, then move retired tiles out of the site.

The local builder writes JPEGs and an index to `build/panoramas` by default. Each panorama
has a thumbnail, six 256 px preview faces and three standard levels of
512 px tiles (1, 2 or 4 per face edge). Widths from 8,192 to 10,238 px add a
6 × 6 tier. Widths of 10,240 px and above add an 8 × 8 tier instead.
The viewer loads visible high-resolution tiles only for close views with
sufficient display density. Data saver mode skips these tiers.

## Website and Cloudflare

The independent `PhysBooth-website` checkout serves static pages directly. Its HTML points to Cloudflare for the catalog, thumbnails and tiles. If a separate Pages artifact is needed, use the following command from the SDK root with a new destination.

```sh
python scripts/panorama/package_site.py pages build/pages-next
```

To prepare the Worker from the private render cache, install Pillow alongside NumPy and OpenCV and run the command below. The worker build does not need a website checkout.

```sh
python scripts/panorama/package_site.py worker build/worker-next --work "$work"
```

This checks the render logs and source images and builds 4 × 4 HD grids using 768 px tiles. Only the Worker package contains the public panorama files. Neither command deploys anything.
