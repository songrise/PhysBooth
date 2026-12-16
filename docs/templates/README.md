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
2. Supply a Python snippet at `docs/examples/<group>/<slug>.py`. State prerequisites such as an active session or installed actor in the prose. The exporter checks syntax only.
3. Supply optional media under `website/assets/reference/<group>/`. Use `<slug>.svg` for a diagram and `<slug>-before.jpg`, `<slug>-after.jpg` for paired captures. Remove unused media directives. Add useful text around each illustration. Only put publishable assets in the website directory.
4. Preview the draft, verify the example in its intended environment and change the first line to `<!-- status: ready -->` when reviewed. A ready page with TODOs, missing examples or missing requested media fails the build.

| Directive | Source |
| --- | --- |
| `{{signature}}` | Python signature or the generic action interface |
| `{{parameters}}` | Python arguments and defaults, aliases, base JSON schema or enum values |
| `{{returns}}` | Declared return annotation, dataclass fields and properties where available |
| `{{permissions}}` | Static permission gates, actor and equipment requirements for actions |
| `{{related}}` | Action catalog entry or related guide |
| `{{example}}` | Python snippet |
| `{{diagram}}`, `{{comparison}}` | Optional SVG and paired JPEGs |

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
