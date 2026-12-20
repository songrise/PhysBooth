# SPDX-License-Identifier: Apache-2.0
"""Host-side local installation. Adobe login and download stay in the browser."""

import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import webbrowser

from .catalog import SceneCatalog
from ._setup_blender import prepare_blender

LOG = logging.getLogger("physbooth.setup")


def _find(bot, folders):
    # Accept the names browsers produce, but never import an arbitrary recent FBX.
    name = re.compile(rf"{bot[0]}[ _-]?bot(?: ?\(\d+\))?\.fbx", re.I)
    for folder in folders:
        if not folder.is_dir():
            continue
        matches = [
            p
            for p in folder.iterdir()
            if name.fullmatch(p.name) and not p.is_symlink() and p.is_file()
        ]
        if len(matches) > 1:
            raise ValueError(
                f"Multiple {bot} files in {folder}. Select one with --source FILE.fbx."
            )
        if matches:
            return matches[0]
    return None


def _source(bot, source, human, timeout, no_browser):
    if source is not None:
        path = _find(bot, [source]) if source.is_dir() else source
        if not path or not path.is_file() or path.suffix.lower() != ".fbx":
            raise ValueError(f"Expected a skinned {bot} FBX at {source}")
        return path.absolute()

    downloads = Path.home() / "Downloads"
    folders = (human, Path.cwd(), downloads)
    label = f"{bot[0]} Bot"
    url = f"https://www.mixamo.com/#/?page=1&type=Character&query={bot[0]}%20Bot"
    path = _find(bot, folders)
    if not path:
        LOG.info(
            "Sign in at %s\nSelect Characters → %s → Download. "
            "Choose FBX Binary with skin, no animation. Save in %s.",
            url,
            label,
            downloads,
        )
        if timeout and not no_browser:
            try:
                opened = webbrowser.open_new_tab(url)
            except (webbrowser.Error, OSError):
                opened = False
            if not opened:
                LOG.warning(
                    "Could not open a browser. Open the Mixamo link above manually."
                )
        if timeout:
            LOG.info("Waiting up to %ds for %s.fbx…", timeout, bot)
    deadline = time.monotonic() + timeout
    previous = None
    while True:
        if path:
            try:
                stat = path.stat()
                current = (path, stat.st_size, stat.st_mtime_ns)
                partial = any(
                    Path(str(path) + suffix).exists()
                    for suffix in (".part", ".crdownload")
                )
                if (
                    stat.st_size
                    and not partial
                    and (current == previous or not timeout)
                ):
                    return path.absolute()
                previous = current
            except FileNotFoundError:
                previous = None
        if time.monotonic() >= deadline:
            raise ValueError(
                f"No completed download. Run python -m physbooth setup "
                f"{bot.lower()} --source /path/to/{bot}.fbx"
            )
        time.sleep(1)
        path = _find(bot, folders)


def _run(binary, bot, blend, source=None):
    script = Path(__file__).parent / "_engine" / "import_bot.py"
    args = [
        binary,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "-P",
        str(script),
        "--",
        bot,
        str(blend),
    ]
    if source is not None:
        args.append(str(source))
    try:
        proc = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=180,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Blender timed out preparing {bot}") from exc
    if proc.returncode or "PHYSBOOTH_BOT_OK" not in proc.stdout:
        reason = next(
            (
                s
                for s in reversed(proc.stdout.splitlines())
                if "Error:" in s and not s.startswith("Error:")
            ),
            proc.stdout.strip()[-500:],
        )
        raise RuntimeError(f"{bot} failed Blender validation. {reason}")


def setup(
    character="all",
    *,
    source=None,
    assets=None,
    blender=None,
    timeout=600,
    no_browser=False,
    check=False,
):
    if timeout < 0:
        raise ValueError("--timeout must be nonnegative")
    if source and (check or character == "blender"):
        raise ValueError("--source is only valid when installing characters")
    if character == "blender":
        prepare_blender(blender, install=not check)
        return
    targets = {"xbot": ("XBot",), "ybot": ("YBot",)}.get(character, ("XBot", "YBot"))
    source = Path(source).expanduser() if source else None
    if source and len(targets) > 1 and not source.is_dir():
        raise ValueError(
            "For both bots, use --source DIRECTORY containing XBot.fbx and YBot.fbx"
        )
    binary = prepare_blender(blender, install=character == "all" and not check)
    human = SceneCatalog(assets).assets / "human"
    LOG.info("Character library: %s", human)
    if not check:
        human.mkdir(parents=True, exist_ok=True)
    failures = []
    for bot in targets:
        dest = human / f"{bot}.blend"
        if dest.is_file():
            LOG.info("Checking existing %s (kept unchanged)", dest)
            try:
                _run(binary, bot, dest)
            except (RuntimeError, OSError) as exc:
                if not check:
                    raise
                failures.append(str(exc))
                continue
        elif check:
            failures.append(f"{bot} missing at {dest}")
            continue
        else:
            if dest.is_symlink():
                raise FileExistsError(
                    f"Broken link at {dest}. Choose another --assets directory."
                )
            fbx = _source(bot, source, human, timeout, no_browser)
            LOG.info("Importing %s in Blender and verifying the %s rig…", fbx, bot)
            with tempfile.TemporaryDirectory(dir=human, prefix=".bot-") as work:
                staged = Path(work) / dest.name
                _run(binary, bot, staged, fbx)
                # Publish a complete file without replacing an existing asset or symlink.
                os.link(staged, dest)
        LOG.info("%s ready. Verified 52 SDK joints and pose control.\n%s", bot, dest)
    if failures:
        raise RuntimeError(
            "; ".join(failures)
            + ". Run python -m physbooth setup with the same asset root."
        )
    LOG.info("PhysBooth setup verified.")
