# Writing SDK chapters

The four configuration chapters in `docs/reference/*.md` retain their original directives. The templates here cover primitive actions (Phase 3) and selected runtime interfaces (Phase 4). See [orbit](../reference/camera/orbit.md) and [its snippet](../examples/camera/orbit.py) for a worked draft.

## Refresh the SDK metadata

Run these commands in the SDK environment from the repository root. Install Python Markdown for the HTML exporter.

```sh
python scripts/scaffold_reference.py
python scripts/validate_reference.py
```

The scaffolder only creates missing Markdown files. It refreshes `docs/reference/contracts.json` from the local package. Review its diff when defaults, permissions or actions change. The exporter checks the snapshot against the SDK and reads live metadata. It will flag obsolete chapters for manual review. No script here opens Blender or runs the examples.

`scripts/reference_catalog.py` maps Python controls to their underlying JSON actions. Update `JSON_ONLY` for primitives without a dedicated method. Register new high-level APIs in `api_contracts()`. The base action schema is independent of session state. Describe additional runtime checks, units, conventions and state changes in the prose.

## Write one chapter

1. Edit `docs/reference/<group>/<slug>.md`. Keep each directive on a line by itself. Replace the TODO comments with reviewed Markdown. Describe what the caller can observe, including handling of constrained actions.
2. Add a Python snippet at `docs/examples/<group>/<slug>.py` when a reader needs more than the signature. State any prerequisites. The exporter checks syntax without running the code.
3. Optionally add a diagram at `website/assets/reference/<group>/<slug>.svg` or a pair of captures named `<slug>-before.jpg` and `<slug>-after.jpg`. The exporter finds them automatically. Use the optional directives below to choose their position. Absent assets and empty example sections stay hidden.
4. Review the preview, verify any example in its intended environment and change the first line to `<!-- status: ready -->`. A ready chapter can omit examples. TODOs on ready pages, broken snippets and incomplete image pairs fail the build.

| Directive | Source |
| --- | --- |
| `{{signature}}` | Python signature or the generic action interface |
| `{{parameters}}` | Python arguments and defaults, aliases, base JSON schema or enum values |
| `{{returns}}` | Declared return annotation, dataclass fields and properties where available |
| `{{permissions}}` | Static permission gates, actor and equipment requirements for actions |
| `{{related}}` | Action catalog entry or related guide |
| `{{example}}` | Optional Python snippet |
| `{{diagram}}`, `{{comparison}}` | Optional SVG and paired JPEGs |

## Reproduce a comparison

`scripts/reference_examples.py` defines shared scene settings and captions. For registered comparisons the snippet runs after `env.reset()` and assigns the two capture observations to `before` and `after`. The exporter wraps it in the same session configuration to show a complete runnable example.

With the local scene library, Blender and a GPU available, run the renderer from the repository root. The piano pose uses XBot. The portrait examples use a local Genesis 9 rig. Keep its file stem in the render settings. Published examples use `your_g9_actor` instead. Set `PHYSBOOTH_ASSETS` and `PHYSBOOTH_BLENDER` if the defaults do not apply.

```sh
python scripts/render_reference_examples.py lighting/set_light camera/set_shutter_speed
```

For a short action above the images, put `# Compare` on a line between setup and capture in the example. The reader shows the lines after the marker. The expandable program includes both parts. The source-size comparison on `set_light` uses the additional key `lighting/set_light_size`.

Run `python scripts/render_reference_examples.py lighting/apply_lighting_preset` to regenerate all lighting portraits. The renderer reuses one session and replaces the rig between shots. Keep the `# Preset` marker before the action. The reader draws an axonometric view from the SDK registry. Add a note in `scripts/reference_lighting.py` when adding a preset. Large captures have a small companion JPEG for inline display.

Omit chapter keys to render all registered pairs and presets. Use `--output PATH` for a review folder. The default output goes to `website/assets/reference/`. Review the JPEGs and captions, then export the site. Editing the prose alone never requires a render.

## Preview and publish

```sh
python scripts/export_web_reference.py --preview-dir build/docs-preview
python -m http.server 6896 --bind 127.0.0.1 --directory build/docs-preview
```

For subsequent updates, rerun only the export command in the same directory and refresh the browser. Keep the server running.

Open [the orbit preview](http://127.0.0.1:6896/#ref-camera-orbit). The preview includes drafts and copies the reader assets. Local directory symlinks to `website/panoramas/` and `website/scenes/` keep the Scene viewer and gallery available without duplicating image files. URLs use `#ref-<group>-<slug>` with underscores replaced by hyphens. Keep previews outside `website/`.

```sh
python scripts/export_web_reference.py
python scripts/export_web_reference.py --check
```

The standard export includes only ready chapters alongside the configuration pages. Sidebar, search and mobile menus use the chapter metadata automatically. Run `python scripts/validate_reference.py --strict` to require completion of every draft. Refresh `website/actions.json` separately with `python scripts/export_web_actions.py` when the base action schemas change.
