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
Browse 34 scenes, 48 named starting views and 61 panoramas across 44 lighting presets.
Cycles renders each panorama at 9216 × 4608 with adaptive sampling capped at 96 samples per pixel.
Choose a scene by name or search by SDK ID. Use the viewpoint buttons to
visit other camera locations. For scenes with two lighting conditions, the
sun and moon controls preserve the current direction and zoom. The scene panel also links to the SDK stills gallery.
Seven scenes use [motion blur](../scripts/panorama/motion_shutters.json) from the
original animations. The viewer loads visible JPEG faces first, then fills in
other directions. When you zoom in, it requests the highest-resolution tiles
from a 6 × 6 grid on each visible cube face. Use the viewer with a static server, including GitHub Pages.
No Blender installation or API key is needed to browse.

To add or refresh a scene, follow the offline builder instructions in
`scripts/panorama/README.md` in the repository. Publish only the website directory.

## Interactive examples

The flow diagram distinguishes an external policy from the SDK interface. The explorer maps seven example tasks to illustration masks. Where an SDK preset exists, the generated code selects it with all of its automatic controls and permissions. The four switches illustrate representative decisions. Pose + camera uses staging and framing permissions together. All images are illustrative and do not report planner performance.

The light and exposure comparison uses the same seated XBot, pose and camera for plates 1, 5, 9 and 13. The five sample locations and estimated lux values in site.js refer to that scene only. The fixed camera projections are in the 840 × 630 source grid. Remeasure when changing the scene, light, actor or camera.

The probes used a 25 mm diffuse patch offset 5 mm along the surface normal, 256 Cycles samples and a linear luminance average over the central 16 × 16 pixels of a 32 × 32 render. A simulated 800 lm point source at 1 m set the scale. At 2 m the response was 0.25001 times the 1 m value. The additional area light used 10 Blender power units. Both exposure settings reuse the same illuminance readings. No probes are included in planner observations.

## Camera comparisons

The SVG animation illustrates photon collection, Bayer sampling and RGB reconstruction. It loops automatically in view, pauses offscreen and respects reduced motion. The linear RGB and finished photograph use the same 720 × 420 Westminster crop at f/4, 1/40 s and ISO 100 with seed 42 on the full-frame profile (Sony A7 calibration) and handheld motion disabled. The wipe compares the two plates.

The provisional Boutique zoom burst uses three SDK night captures at f/4, 1/8 s and ISO 100. Replace the three burst-*.jpg files together. The fixed shot uses 35 mm. Both zoom shots run from 26 to 35 mm, with 1/32 rear-curtain flash on the last shot only. Each uses a 424 × 318 crop at (28, 1) from 480 × 320.

The two new pairs are matched crops of PhysBooth SDK night captures. Both use the full-frame profile (Sony A7 calibration), f/4, fixed viewpoint, no flash and no handheld shake. Shutter and ISO compensate to within 0.035 EV. The image changes come from the simulator. Each divider reveals two aligned JPEGs. Drag it or use the arrow keys. Click either photo beside the divider to enlarge the pair and see the full settings. The Creative exposure divider compares fixed focal length with a zoom burst and rear-curtain flash.

| Pair | Scene | Short exposure | Long exposure | Simulation | Identical crop within pair |
| --- | --- | --- | --- | --- | --- |
| Traffic | Hong Kong, 24 mm | 1/125 s, ISO 3200 | 1/4 s, ISO 100 | Scene motion on, noise off | 720 × 540 at (480, 149) in 1200 × 800 |
| Ticket booth | Amusement Park, 18 mm | 1/500 s, ISO 12800 | 1/4 s, ISO 100 | Scene motion off, noise and ISP on | 360 × 270 at (0, 856) in 1152 × 1440 |

The ticket booth comparison illustrates the combined effect of photon exposure and gain. ISP settings are fixed. Use high quality 4:4:4 JPEG for this crop to preserve fine color noise.

## Content

- The hero uses editorial art and example settings. The floor plan is schematic. Home uses small Cycles illustrations of XBot in the Record Shop piano corner. The task controls select pre-rendered views and generate an SDK permission example. They do not run Blender in the browser.
- In assets/record, files 0–15 use the sum of four flags. Staging (1) moves XBot from standing on the rug to sitting on the bench and playing the piano. Composition (2) switches from the fixed 32 mm view to a 47 mm view framed for the current pose. Lighting (4) adds a key light. Exposure (8) adds one stop. Files 16 and 17 compare f/1.4 and f/11 at 55 mm without an actor.
- The chapter links and the scroll transitions use native browser APIs. Enable reduced motion in your system settings to disable transitions.
- The quick start shows XBot rendered with SDK 0.3.0 on CPU at 800 px with draft presets. Place the licensed XBot.blend in $PHYSBOOTH_ASSETS/human/ to reproduce it. Keep the camera manual readouts in sync with the preview when replacing this pair. The SDK and Blender run on the user's machine.
- The API reference includes common calls and a searchable action catalog. Tasks lists the ten task presets.
- Gallery uses 16 actor-free SDK previews from the default viewpoints of eight paired scenes. The rounded exposure readouts in readings.js come from their capture metadata.
- Inter, Source Serif 4 and a Latin subset of DejaVu Sans Mono are bundled with their licenses in fonts/.

Before public release, check the distribution permissions for XBot imagery and the scene previews and replace the repository links if the SDK remains private.
