# PhysBooth development

Use `indev` for ongoing work and reserve `main` for reviewed releases. Git checkouts include development material. Publish the curated artifacts described below. Git hosting services can also offer automatic source snapshots that include all tracked files.

## License boundaries

The [license map](LICENSE) identifies the Apache-2.0 host and shared modules and the GPL-3.0-or-later Blender backend. Keep host imports independent of the backend. Shared configuration must work without Blender. Keep Blender scene operations in the worker or its backend modules.

The wheel and SDK kit carry both license texts and [NOTICE](NOTICE). Distribute the matching source kit with each wheel release. Check rights for the A3Pose snapshot, third-party code, optional extensions and assets separately before publication.

## Local release build

Run from the checkout with Python 3.10+, setuptools 77.0.3+, wheel and the SDK host dependencies installed.

```sh
python scripts/build_release.py --output-dir dist/candidate
```

The default build produces the universal NumPy wheel. Add `--native` with a C compiler
available to build a platform wheel in a separate directory. The worker loads
the bundled library through ctypes. Both wheels include the kernel source.
To rebuild the platform wheel from the SDK kit, set `PHYSBOOTH_BUILD_NATIVE=1`
for the wheel build only. The release workflow runs auditwheel on Linux and
tests the installed wheels before publication. For local checks, install a
candidate in an isolated environment with NumPy and run
`python -I tests/test_native_optics.py` from the checkout.

Choose a fresh directory. The build reads the working tree, including pending edits to selected files. It does not fetch dependencies, run Blender, invoke a provider or upload files. Review the source revision and distribution rights before publication.

| Artifact | Contents |
| --- | --- |
| Python wheel | SDK runtime and internal Blender worker. Publish only the wheel to PyPI. |
| SDK kit | Installable source, user guides, examples, asset helper, scene metadata and lifting instructions. |
| Scene metadata | Extract over a matching scene library. Includes the 50 manifests and all declared collision rules. Distribute licensed geometry and textures separately. |
| Lifting extension | Extract over the matching SDK kit. Includes the native setup script and optional Docker worker. No third-party implementation or weights are bundled. |

Keep tests, release checks, site generators, templates, design notes and review registers in the development checkout. Never include local credentials, plugin copies, runs, weights or unreviewed assets. The [design notes](docs/design.zh.md) describe the original migration.

All modeled scenes must pass the [360° scene completeness review](docs/scene-review.zh.md). Track coverage and open defects in the [scene review register](docs/scene-review-360.csv).

The static website lives in a separate `PhysBooth-website` checkout. The SDK runs independently. See the [documentation workflow](docs/templates/README.md) to refresh the site from SDK sources.

Use the [Scene Release Sanitizer](scripts/scene_release/README.md) to build an independent, locally verified copy of the 50 scenes. Keep the authoring library and the private build reports separate from the distribution. Asset licensing requires a separate review.

See the [Hugging Face publishing guide](docs/hf-publishing.zh.md) for the separate preset overlay and local XBot setup.

## Focused checks

```sh
python -m unittest discover -s tests
PHYSBOOTH_TEST_BLENDER=1 python -m unittest discover -s tests
```

The optional CPU tests cover a studio capture, rollback, task switching, fixed exposure, equipment limits, RGB-only observations and usage reporting.

For the 50-scene release suite, see [Release QA](scripts/release_qa/README.md). Use [the scene audit](scripts/release_qa/README.md#scene-audit) to check Blender assets without rendering. Run `PYTHONPATH=src python -m scripts.release_qa --list` to inspect the scene, equipment and seeded action cases without launching Blender.

Run the no-render checks from the repository root with `PHYSBOOTH_SMPLX_DATA` set.

```bash
"$PHYSBOOTH_BLENDER" --background --factory-startup -Y --python-exit-code 1 --python tests/blender_foot_support.py
```

For the optional lifting worker, run `.lifting-env/bin/python -B -m unittest services.lifting.test_service` in its own environment.
