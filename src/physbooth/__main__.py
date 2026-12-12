"""Command line interface for trusted local recordings."""

import argparse
import json

from . import __version__


def main():
    p = argparse.ArgumentParser(prog="python -m physbooth")
    p.add_argument("--version", action="version", version=__version__)
    cmd = p.add_subparsers(dest="command", required=True)
    r = cmd.add_parser(
        "replay", help="Execute a closed recording in a new Blender process"
    )
    r.add_argument("source")
    r.add_argument("--output-dir", required=True)
    r.add_argument("--assets")
    r.add_argument("--blender")
    r.add_argument("--strict-pixels", action="store_true")
    v = cmd.add_parser("view", help="Build an offline HTML explorer")
    v.add_argument("source")
    v.add_argument("--comparison")
    v.add_argument("--output", required=True)
    args = vars(p.parse_args())
    if args.pop("command") == "replay":
        from .playback import replay

        print(json.dumps(replay(**args), indent=2))
    else:
        from .viewer import visualize

        print(visualize(**args))


if __name__ == "__main__":
    main()
