"""Preview a gallery shot using its existing viewport and optional props.

Run from the SDK checkout with the installed scenes, XBot, poses and props.
Use --viewport default or --no-props to override just one choice.
"""

import argparse
from pathlib import Path

from physbooth import PhysBooth, SceneCatalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", nargs="?", default="neon_convenience_store")
    parser.add_argument("name", nargs="?", default="rain_portrait")
    parser.add_argument("--viewport")
    parser.add_argument("--no-props", action="store_true")
    parser.add_argument("--device", default="cpu", choices=("cpu", "gpu"))
    parser.add_argument("--output", type=Path, default=Path("shot.jpg"))
    args = parser.parse_args()

    choices = SceneCatalog().shot_presets(args.scene)
    if args.name not in choices:
        parser.error(f"Choose an installed shot from {list(choices)}")
    shot = choices[args.name]
    overrides = {}
    if args.viewport is not None:
        overrides["initial_viewport"] = args.viewport
    if args.no_props:
        overrides["props"] = []
    with PhysBooth.from_preset(
        shot, **overrides, task="composition_only", device=args.device, preview_preset="draft"
    ) as env:
        view = env.reset()
        view.image.save(args.output, quality=94)


if __name__ == "__main__":
    main()
