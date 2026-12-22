"""Offline installation tests with no character files or network."""

from io import StringIO
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from physbooth import _bot_setup as bots


class BotSetupTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.downloads = self.base / "Downloads"
        self.downloads.mkdir()
        self.human = self.base / "human"
        for name, val in (("home", self.base), ("cwd", self.base)):
            override = patch.object(Path, name, return_value=val)
            override.start()
            self.addCleanup(override.stop)
        browser = patch.object(bots.webbrowser, "open_new_tab")
        self.open = browser.start()
        self.addCleanup(browser.stop)

    def test_wait_for_completed_download(self):
        final = self.downloads / "X Bot (1).fbx"
        partial = self.downloads / "X Bot (1).fbx.part"
        (self.downloads / "other.fbx").touch()

        def tick(_):
            if not partial.exists() and not final.exists():
                partial.write_bytes(b"data")
            elif partial.exists():
                partial.rename(final)

        with (
            self.assertLogs("physbooth.setup", level="INFO") as logs,
            patch.object(bots.time, "sleep", side_effect=tick),
        ):
            self.assertEqual(bots._source("XBot", None, self.human, 10, False), final)
        self.assertIn("mixamo.com", logs.output[0])
        self.assertIn("Waiting up to 10s for XBot.fbx", logs.output[1])
        self.open.assert_called_once()
        self.assertTrue(
            self.open.call_args.args[0].startswith("https://www.mixamo.com/")
        )

    def test_no_guess_on_duplicates_or_partial(self):
        first = self.downloads / "ybot.fbx"
        first.write_bytes(b"a")
        (self.downloads / "Y_Bot.fbx").touch()
        with self.assertRaisesRegex(ValueError, "Multiple"):
            bots._source("YBot", None, self.human, 0, False)
        self.assertEqual(bots._source("YBot", first, self.human, 0, False), first)
        with self.assertRaisesRegex(ValueError, "No completed"):
            bots._source("XBot", None, self.human, 0, False)
        self.open.assert_not_called()

    @patch("physbooth._bot_setup.prepare_blender", return_value="blender")
    def test_no_overwrite_or_partial_output(self, prepare):
        src = self.base / "XBot.fbx"
        src.write_bytes(b"input")

        def fail(binary, bot, blend, source):
            blend.write_bytes(b"incomplete")
            raise RuntimeError("invalid rig")

        with (
            patch.object(bots, "_run", side_effect=fail),
            self.assertRaisesRegex(RuntimeError, "invalid rig"),
        ):
            bots.setup("xbot", source=src, assets=self.base)
        self.assertEqual(list(self.human.iterdir()), [])
        installed = self.human / "XBot.blend"
        installed.write_bytes(b"existing")
        with patch.object(bots, "_run") as check:
            bots.setup("xbot", assets=self.base)
            check.assert_called_once_with("blender", "XBot", installed)
        self.assertEqual(installed.read_bytes(), b"existing")
        self.assertEqual(src.read_bytes(), b"input")
        self.open.assert_not_called()

    def test_cli_uses_configured_logger_for_failure_and_cancel(self):
        from physbooth.__main__ import main

        for error, code, level, message in (
            (RuntimeError("invalid rig"), 1, "ERROR", "Setup failed: invalid rig"),
            (KeyboardInterrupt(), 130, "WARNING", "Setup cancelled."),
        ):
            with (
                self.subTest(code=code),
                patch("sys.argv", ["physbooth", "setup", "bots"]),
                patch.object(bots, "setup", side_effect=error),
                patch("sys.stderr", new_callable=StringIO) as stderr,
                self.assertLogs("physbooth.setup", level="INFO") as logs,
                self.assertRaises(SystemExit) as result,
            ):
                main()
            self.assertEqual(result.exception.code, code)
            self.assertEqual(logs.output, [f"{level}:physbooth.setup:{message}"])
            self.assertEqual(stderr.getvalue(), "")

    def test_cli_default_console_is_temporary(self):
        from physbooth.__main__ import main

        logger = logging.getLogger("physbooth.setup")
        root = logging.getLogger()
        before = (logger.level, list(logger.handlers), root.level, list(root.handlers))

        def fail(**kwargs):
            logger.info("Importing XBot")
            raise RuntimeError("invalid rig")

        with (
            patch("sys.argv", ["physbooth", "setup", "bots"]),
            patch.object(bots, "setup", side_effect=fail),
            patch.object(logger, "propagate", False),
            patch("sys.stdout", new_callable=StringIO) as stdout,
            patch("sys.stderr", new_callable=StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            main()
        self.assertEqual(stdout.getvalue(), "Importing XBot\n")
        self.assertEqual(stderr.getvalue(), "Setup failed: invalid rig\n")
        self.assertEqual(
            before, (logger.level, logger.handlers, root.level, root.handlers)
        )

    def test_default_cli_requests_full_setup(self):
        from physbooth.__main__ import main

        with (
            patch("sys.argv", ["physbooth", "setup"]),
            patch("physbooth._setup_assets.setup_assets") as assets,
            patch.object(bots, "setup") as call,
        ):
            main()
        assets.assert_called_once_with(
            None, scenes=[], all_scenes=False, presets=False, check=False,
            revision=None, update=False, dry_run=False, list_scenes=False,
        )
        self.assertEqual(call.call_args.kwargs["character"], "all")

    @patch("physbooth._bot_setup.prepare_blender", return_value="blender")
    def test_offline_check_returns_all_missing_without_creating_library(self, prepare):
        with self.assertRaisesRegex(RuntimeError, "XBot missing.*YBot missing"):
            bots.setup(assets=self.base, check=True)
        prepare.assert_called_once_with(None, install=False)
        self.assertFalse(self.human.exists())
        self.open.assert_not_called()

    @patch("physbooth._bot_setup.prepare_blender", return_value="blender")
    def test_install_modes(self, prepare):
        bots.setup("blender", assets=self.base)
        prepare.assert_called_once_with(None, install=True)
        self.assertFalse(self.human.exists())
        self.open.assert_not_called()
        with self.assertRaisesRegex(ValueError, "No completed download"):
            bots.setup("bots", assets=self.base, timeout=0)
        prepare.assert_called_with(None, install=False)
        with self.assertRaisesRegex(ValueError, "No completed download"):
            bots.setup(assets=self.base, timeout=0)
        prepare.assert_called_with(None, install=True)
