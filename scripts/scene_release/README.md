# Scene Release Sanitizer

This developer command builds a separate PhysBooth scene library from the 50 IDs in [the inventory](../../docs/scene-inventory.csv). It uses the same manifest and collision checks as the SDK release builder. It does not upload files or change SDK defaults.

Use the project environment with the SDK dependencies and Python package `zstandard`. Use Blender 4.5.8 LTS for Linux x86-64. The serializer checks the exact Blender DNA hash before using any fixed field offsets. Other layouts fail closed.

```bash
python -m scripts.scene_release --blender "$PHYSBOOTH_BLENDER" \
  --assets assets-local --work /path/to/private-build \
  --output-dir dist/physbooth-scenes-1.0.0 --jobs 2
(cd dist/physbooth-scenes-1.0.0 && sha256sum --check SHA256SUMS)
```

Choose a new, private work directory on the output filesystem and a new destination. The parent of `scenes/` is the SDK asset root. Only manifests, collision rules, self-contained scenes, `catalog.json` and `SHA256SUMS` are distributed. The catalog gives the byte sizes of the release copies. The inventory still describes the authoring library.

## Checks and recovery

- Blender opens each input with scripts disabled. The tool preserves source files and resolves source links to standalone copies. It removes recognized Python text and unreferenced development notes, retains named license and attribution documents, mutes compositor file outputs and normalizes resource paths. Rainy Alley's invalid paint canvas is rebound to the already packed six-tile image after checking its users.
- The encoder clears stale path buffers on a private uncompressed copy. It can redact local source filenames in EXR File, PNG File text and JPEG image-description metadata without re-encoding pixels. The worker compares packed hashes after accounting for these edits. No other texture byte changes are allowed.
- A fresh Blender process reopens each candidate, checks scene identity, structural signatures, texts, image availability and missing files. The source and candidate hashes, metadata edits and removed text names stay in the private work reports. Keep these reports for review. They can contain developer paths.
- Failures leave the staging tree available for diagnosis. Use `--resume` only for the same inputs, trusted workspace and cleaning policy. Previously verified files must match both recorded hashes. Use a fresh work directory if the policy changes. Publication is a local directory rename after all scenes pass.
- This tool is designed for trusted PhysBooth inputs. Its checks cannot establish redistribution rights, absence of every sensitive string or visual equivalence. Review retained and removed notices, verify a relocated copy without access to the source library, and compare representative renders before publishing. Keep exact original files for historical replay.
