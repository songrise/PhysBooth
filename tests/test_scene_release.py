"""Small, offline tests for the release builder's fail-closed checks."""
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from scripts.scene_release import media_header, portable
from scripts.scene_release.__main__ import check_workspace


class TestSceneRelease(unittest.TestCase):
    def test_aliases_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            args = SimpleNamespace(assets=root/"source", work=root/"work",
                                   output_dir=root/"out", resume=True)
            args.assets.mkdir()
            args.work.mkdir()
            (args.work/"package").symlink_to(args.assets)
            with self.assertRaises(ValueError):
                check_workspace(args)
            self.assertEqual(list(args.assets.iterdir()), [])
            args.output_dir = args.assets/"copies"
            with self.assertRaises(ValueError):
                check_workspace(args)

    def test_unknown_dna_and_truncation(self):
        header = b"BLENDER-v405"
        end = portable.HEADER.pack(b"ENDB", 0, 0, 0, 0)
        bad = header + portable.HEADER.pack(b"DNA1", 1, 0, 0, 1) + b"?" + end
        with self.assertRaisesRegex(ValueError, "Unknown SDNA"):
            portable.clean_buffers(bytearray(bad))
        with self.assertRaisesRegex(ValueError, "Truncated"):
            list(portable.blocks(bad[:-len(end)-1]))

    def test_c_path_slack_only(self):
        data = b"//packed/image.png\0/root/old.jpg".ljust(1092, b"\0")
        block = portable.HEADER.pack(b"DATA", len(data), 0, 17, 1)
        buf = bytearray(b"BLENDER-v405" + block + data +
                        portable.HEADER.pack(b"DNA1", 0, 0, 0, 0) +
                        portable.HEADER.pack(b"ENDB", 0, 0, 0, 0))
        with patch.object(portable, "DNA", portable.sha256(b"").hexdigest()):
            portable.clean_buffers(buf)
        self.assertNotIn(b"/root/", buf)
        self.assertIn(b"//sources/", buf)

    def test_header_only_and_valid_png_crc(self):
        def chunk(tag, body):
            return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
        file = chunk(b"tEXt", b"File\0/home/dev/source.blend")
        rest = chunk(b"tEXt", b"Copyright\0Author") + chunk(b"IDAT", b"/home/unchanged")
        raw = b"\x89PNG\r\n\x1a\n" + file + rest
        cleaned = media_header.cleaned(raw)
        self.assertEqual(len(cleaned), len(raw))
        self.assertNotIn(b"source.blend", cleaned)
        self.assertTrue(cleaned.endswith(rest))
        self.assertEqual(cleaned, media_header.cleaned(cleaned))
        self.assertEqual(zlib.crc32(cleaned[12:4+len(file)]),
                         struct.unpack_from(">I", cleaned, 4+len(file))[0])
