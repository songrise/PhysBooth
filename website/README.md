# PhysBooth website

The static site has no build step. Serve over HTTP so the panorama viewer can load its JSON catalog. For local development including draft Docs, follow the [preview workflow](../docs/templates/README.md#preview-and-publish). To inspect the published files alone, run this command from the repository root when port 6896 is free.

```sh
python -m http.server 6896 --bind 127.0.0.1 --directory website
```

For GitHub Pages, publish the contents of this directory with index.html at the site root. The assets use relative paths and the navigation uses URL fragments, so the site also works under /PhysBooth/. A separate Pages repository can contain just these files. No SDK sources, credentials, scene files or external font service are required.

The four main links are Home, Scene, Guides and Docs. Direct links to #gallery, #docs, #api and #tasks remain available.

## Documentation

Open [Guides](http://127.0.0.1:6896/#guides) for the Camera Manual (#manual) and Python SDK quick start (#docs). Each chapter is a section in index.html. Register its ID in the guides or references array in docs.js to include it in chapter search, the sidebar, the mobile menu and page navigation.

Link each guide to the appropriate reference entry in the `lookups` map. The [Docs section](http://127.0.0.1:6896/#ref-session) is included in index.html between generated markers. Edit the Markdown sources in `docs/reference/` from the repository root. The exporter needs Python Markdown in the documentation environment only. It reads the local package and does not launch Blender.

```sh
python -m pip install Markdown
python scripts/export_web_reference.py
python scripts/export_web_reference.py --check
```

For action and runtime chapters, follow the [template workflow](../docs/templates/README.md). These pages register automatically and stay out of the public reader until reviewed. Examples are optional. See [reproducing a comparison](../docs/templates/README.md#reproduce-a-comparison) for the SDK capture workflow.

For the four configuration pages, use separate paragraphs for the exporter directives. Each `@params` block contains one line per argument in the form `name | type | description`. The signature supplies defaults. Use `@fields` for Task permissions. Missing or repeated parameters and changes to the set of permission fields fail the export. The check also detects stale generated HTML. Review prose, types, ranges and validation rules against the current SDK when behavior changes.

The simulation plates use the exact example in `docs/reference/simulation.md`. To refresh them, run the example in a scratch directory with absolute asset and Blender paths. Check the three JPGs and copy them into `website/assets/reference/` together.

Navigation uses `#ref-session/initial_viewport` for a parameter and `#ref-task/permission-fields` for a heading. The [Action space](http://127.0.0.1:6896/#api) table is generated with the reference pages. Edit reading order and summaries in `scripts/reference_space.py`. Parameter links and required controls come from SDK contracts. Each planner should query its own permissions at runtime. For the separate machine-readable `actions.json` export, run `python scripts/export_web_actions.py` after schema changes.

## Scene tours

Open [Scene](http://127.0.0.1:6896/#scene) to explore the pre-rendered panoramas.
The 50 scenes have 66 named starting views and 82 panoramas across 62 lighting presets.
Cycles renders each panorama at 9216 × 4608 with 128 samples per pixel, adaptive sampling disabled and a total bounce limit of at least 10.
Choose a scene by name or search by SDK ID. Use the viewpoint buttons to
visit other camera locations. For scenes with two lighting conditions, the
sun and moon controls preserve the current direction and zoom. The scene panel also links to the SDK stills gallery.
Eleven scenes use [motion blur](../scripts/panorama/motion_shutters.json) from the
original animations. The viewer loads visible JPEG faces first, then fills in
other directions. When you zoom in, it requests the highest-resolution tiles
from a 6 × 6 grid on each visible cube face. Use the viewer with a static server, including GitHub Pages.
No Blender installation or API key is needed to browse.

To add or refresh a scene, follow the offline builder instructions in
`scripts/panorama/README.md` in the repository. Publish only the website directory.

## Interactive examples

The Home chapters follow one shoot, a separate SDK recording, the lighting and camera studies, the comparison table, the scene tour and the Python example. The sidebar and chapter order must match for scroll tracking. Keep all seven fragment IDs stable.

- `#controls` is an illustrative Cycles study. The switches choose allowed actions. The timeline shows which of those actions have happened so far and skips disabled steps. For a named task the generated code uses its SDK preset, including automatic controls. Pose + camera combines staging and framing permissions. The first play can start on entering the viewport. Reduced motion and data saving suppress automatic playback and the additional 25 frames in `assets/move/`. Those frames only connect plates 1 and 3. They follow the seated subject with the key off and a 32–47 mm lens.
- `#environment` replays the rule-based Python example in `#session`. It is a separate portrait sitting in Record Shop, independent of BeforeTheShutter. Run the example with the licensed Record Shop and XBot assets. Save the images from reset, pose, framing, lighting and capture as `assets/replay/0.jpg` through `4.jpg`. Export only focal length in mm, meter deviation in EV, shutter seconds, f-number and ISO to `camera.json` in the same order. The recorded 1/4 s reading triggers the key light. Keep both chapters in sync when replacing the recording.
- `#illuminance` uses a fixed seated XBot and the 32 mm camera. Dragging snaps to 15° steps from −60° to +60° at horizontal radii of 0.85, 1.45 and 2.05 m. The disk light stays 0.73 m above its aim point. Each sample in `assets/orbit/` has two JPEGs from the same linear render, with a one-stop exposure difference. File names use angle, radius in cm and the exposure offset. The ambient pair uses `off`. The five columns in `lux.json` follow the projected probe order in site.js on the 840 × 630 grid. Remeasure if the scene, light, actor or camera changes.
- `#scenes` loads cube faces on entry using the same projection and catalog bearings as the full viewer. The inline preview uses 512 or 1024 px faces. The full viewer requests additional tiles, and opens at the chosen camera position, yaw and pitch.

The probes used a 25 mm diffuse patch offset 5 mm along the surface normal, 256 Cycles samples and a linear luminance average over the central 16 × 16 pixels of a 32 × 32 render. A simulated 800 lm point source at 1 m set the scale. At 2 m the response was 0.25001 times the 1 m value. The additional area light used 10 Blender power units. Both exposure settings reuse the same illuminance readings. No probes are included in planner observations.

## Camera comparisons

The optical bench (`#optical-bench`) follows the larger side of each comparison. Its two settings also drive the divider. The light paths, sensor readout traces and zoom / flash timing are schematic. Sensor gain follows ISO / 100 as in camera_sensor.py. The blur plot uses a 100 mm thin lens focused at an illustrative 3 m. The shutter plot assumes constant light, the ND curve shows ideal transmission, and the ISO histograms measure luma in the displayed JPEG crops.

The SVG animation illustrates photon collection, Bayer sampling and RGB reconstruction. It loops automatically in view, pauses offscreen and respects reduced motion. The linear RGB and finished photograph use the same 720 × 420 Westminster crop at f/4, 1/40 s and ISO 100 with seed 42 on the full-frame profile (Sony A7 calibration) and handheld motion disabled. The wipe compares the two plates.

Home shares the Camera Manual’s aperture, shutter speed, ISO, ND and rear-sync comparisons in `assets/reference/camera/`. Refresh the small and full-size JPEGs together using the [SDK capture workflow](../docs/templates/README.md#reproduce-a-comparison). Keep the labels, settings and links in `#camera` in sync with the captures. Drag the divider or use the arrow keys to compare the two images. Click either side to see the larger pair.

### Earlier crops in `assets/camera/`

The earlier Boutique Street zoom burst uses three SDK night captures at f/4, 1/8 s and ISO 100. Replace the three burst-*.jpg files together. The fixed shot uses 35 mm. Both zoom shots run from 26 to 35 mm, with 1/32 rear-curtain flash on the last shot only. Each uses a 424 × 318 crop at (28, 1) from 480 × 320.

The earlier traffic and ticket booth examples use matched crops of PhysBooth SDK night captures. Both use the full-frame profile (Sony A7 calibration), f/4, fixed viewpoint, no flash and no handheld shake. Shutter and ISO compensate to within 0.035 EV.

| Pair | Scene | Short exposure | Long exposure | Simulation | Identical crop within pair |
| --- | --- | --- | --- | --- | --- |
| Traffic | Hong Kong, 24 mm | 1/125 s, ISO 3200 | 1/4 s, ISO 100 | Scene motion on, noise off | 720 × 540 at (480, 149) in 1200 × 800 |
| Ticket booth | Amusement Park, 18 mm | 1/500 s, ISO 12800 | 1/4 s, ISO 100 | Scene motion off, noise and ISP on | 360 × 270 at (0, 856) in 1152 × 1440 |

The ticket booth comparison illustrates the combined effect of photon exposure and gain. ISP settings are fixed. Use high quality 4:4:4 JPEG for this crop to preserve fine color noise.

## Content

- The hero uses editorial art and example settings. The lighting plan is schematic. The Record Shop timeline uses Cycles renders. The task controls select pre-rendered views and generate an SDK permission example. They do not run Blender in the browser.
- In assets/record, files 0–15 use the sum of four flags. Staging (1) moves XBot from standing on the rug to sitting on the bench and playing the piano. Composition (2) switches from the fixed 32 mm view to a 47 mm view framed for the current pose. Lighting (4) adds a key light. Exposure (8) adds one stop. Files 16 and 17 compare f/1.4 and f/11 at 55 mm without an actor.
- The chapter links and the scroll transitions use native browser APIs. Enable reduced motion in your system settings to disable transitions.
- The quick start shows XBot rendered with SDK 0.3.0 on CPU at 800 px with draft presets. Place the licensed XBot.blend in $PHYSBOOTH_ASSETS/human/ to reproduce it. The SDK and Blender run on the user's machine.
- The API reference includes common calls and a searchable action catalog. Tasks lists the ten task presets.
- The Home scene strip uses the default panorama thumbnails for ten day/night scenes. The 16 actor-free SDK previews cover eight paired scenes. The rounded exposure readouts in readings.js come from their capture metadata.
- Inter, Source Serif 4 and a Latin subset of DejaVu Sans Mono are bundled with their licenses in fonts/.

Before public release, check the distribution permissions for XBot imagery and the scene previews and replace the repository links if the SDK remains private.
