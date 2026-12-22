"""Command line interface for local setup and recordings."""

import argparse
from contextlib import contextmanager
import json
import logging
import sys

from . import __version__


@contextmanager
def _setup_console(logger):
    """Supply CLI defaults only when the host has no logging handlers."""
    if logger.hasHandlers():
        yield
        return

    progress = logging.StreamHandler(sys.stdout)
    progress.addFilter(lambda record: record.levelno < logging.WARNING)
    errors = logging.StreamHandler(sys.stderr)
    errors.setLevel(logging.WARNING)
    previous_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(progress)
    logger.addHandler(errors)
    try:
        yield
    finally:
        logger.setLevel(previous_level)
        for handler in (progress, errors):
            logger.removeHandler(handler)
            handler.close()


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
    b = cmd.add_parser(
        "setup", help="Install Blender, starter scenes and local Mixamo characters"
    )
    b.add_argument(
        "character",
        nargs="?",
        default="all",
        type=str.lower,
        choices=("all", "blender", "xbot", "ybot", "bots", "scenes", "presets"),
        help="Default: install starter assets, Blender and both bots. Bot-only targets require Blender.",
    )
    b.add_argument(
        "scene_ids", nargs="*", metavar="ID", help="Scene IDs for setup scenes"
    )
    b.add_argument(
        "--all",
        dest="all_scenes",
        action="store_true",
        help="Install the full scene library with setup scenes",
    )
    b.add_argument(
        "--check",
        action="store_true",
        help="Verify the selected components offline without installing anything",
    )
    b.add_argument(
        "--source", help="Local FBX or folder. Skip browser and download discovery."
    )
    b.add_argument(
        "--assets",
        help="Asset root (default: PHYSBOOTH_ASSETS, existing assets-local or user library)",
    )
    b.add_argument(
        "--blender",
        help="Blender executable (default: PHYSBOOTH_BLENDER, managed installation or PATH)",
    )
    b.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Seconds to wait per Mixamo download (default: 600)",
    )
    b.add_argument(
        "--no-browser",
        action="store_true",
        help="Print the Mixamo link without opening it",
    )
    b.add_argument("--update", action="store_true", help="Update the managed library as one snapshot")
    b.add_argument("--revision", help="Full dataset commit SHA (one revision per asset root)")
    b.add_argument("--dry-run", action="store_true", help="Plan asset changes without installing")
    b.add_argument("--list", dest="list_scenes", action="store_true", help="List remote scenes and local status")
    args = vars(p.parse_args())
    command = args.pop("command")
    if command == "setup":
        from ._bot_setup import LOG, setup
        from ._setup_assets import setup_assets

        target = args["character"]
        ids = args.pop("scene_ids")
        all_scenes = args.pop("all_scenes")
        opts = {name: args.pop(name) for name in ("revision", "update", "dry_run", "list_scenes")}
        if any(opts.values()) and target != "scenes":
            b.error("Use setup scenes for asset management flags")
        if args["check"] and any(opts.values()):
            b.error("--check is offline and cannot be combined with management flags")
        if opts["list_scenes"] and (ids or all_scenes or opts["update"] or opts["dry_run"]):
            b.error("Use --list alone or with --revision")
        if (ids or all_scenes) and target != "scenes":
            b.error("Use setup scenes ID ... or setup scenes --all")
        if ids and all_scenes:
            b.error("Choose scene IDs or --all")
        if target in ("scenes", "presets") and args["source"]:
            b.error("--source applies to character installation only")
        if args["timeout"] < 0 or (args["check"] and args["source"]):
            b.error("Use a nonnegative timeout and omit --source with --check")
        with _setup_console(LOG):
            try:
                if target in ("all", "scenes", "presets"):
                    setup_assets(
                        args["assets"],
                        scenes=ids,
                        all_scenes=all_scenes,
                        presets=target == "presets",
                        check=args["check"],
                        **opts,
                    )
                if target not in ("scenes", "presets"):
                    setup(**args)
            except (ValueError, RuntimeError, OSError) as exc:
                LOG.error("Setup failed: %s", exc)
                b.exit(1)
            except KeyboardInterrupt:
                LOG.warning("Setup cancelled.")
                b.exit(130)
    elif command == "replay":
        from .playback import replay

        print(json.dumps(replay(**args), indent=2))
    else:
        from .viewer import visualize

        print(visualize(**args))


if __name__ == "__main__":
    main()
