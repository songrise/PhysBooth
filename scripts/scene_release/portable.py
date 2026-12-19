"""Strip stale bytes in Blender path buffers, then write seekable Zstandard.

Blender leaves previous values past NUL in fixed-size C strings. The file browser
and sequencer also serialize directories not all exposed by RNA. Operate only
on a private, copy-on-write view of an uncompressed candidate. Refuse unknown
layouts before using any offsets. Never search-and-replace arbitrary bytes.
"""
from hashlib import sha256
import mmap
import struct

import zstandard

from . import media_header

# Blender 4.5.8 Linux x86_64. Offsets below are relative to each SDNA struct.
DNA = "02ce981347ad58d054a1c55e991c0a8b5df996efabd7ea93e88d385d08c86b3e"
HEADER = struct.Struct("<4sIQII")
PATHS = {
    17: (1092, [0]),           # LibraryWeakReference.library_filepath
    240: (1056, [32]),         # ImagePackedFile.filepath
    244: (1576, [232]),        # Image.name (source path, not ID.name)
    509: (1376, [0]),          # NodeImageMultiFile.base_path
    695: (1392, [320]),        # PointCache.path
    743: (6760, [432 + 596]),  # Scene.r.pic
    778: (3248, [80, 1104, 2128]),  # Editing image, sound and proxy directories
    822: (2088, []),           # FileSelectParams
    823: (2128, []),           # FileAssetSelectParams.base_params
    913: (1272, [224]),        # VFont.name
}


def blocks(buf):
    if buf[:12] != b"BLENDER-v405":
        raise ValueError("Expected uncompressed Blender 4.5 little-endian 64-bit file")
    i = 12
    while i < len(buf):
        code, size, _, dna, count = HEADER.unpack_from(buf, i)
        i += HEADER.size
        if i + size > len(buf):
            raise ValueError("Truncated Blender block")
        yield code, i, size, dna, count
        i += size
        if code == b"ENDB" and i == len(buf):
            return
    raise ValueError("Missing Blender end marker")


def clean_buffers(buf):
    layouts = [sha256(buf[p:p+n]).hexdigest() for code, p, n, _, _ in blocks(buf)
               if code == b"DNA1"]
    if layouts != [DNA]:
        raise ValueError("Unknown SDNA. Check path offsets against the new Blender build.")
    previous = None
    for code, pos, length, dna, count in blocks(buf):
        # PackedFile (681) is followed by its raw payload in this DNA layout.
        if previous == 681 and code == b"DATA" and dna == 0:
            end = pos + min(length, media_header.LIMIT)
            original = buf[pos:end]
            cleaned = media_header.cleaned(original)
            if cleaned != original:
                buf[pos:end] = cleaned
        previous = dna
        if dna not in PATHS:
            continue
        size, offsets = PATHS[dna]
        if length != size * count:
            raise ValueError(f"Unexpected block size for SDNA {dna}")
        for base in range(pos, pos + length, size):
            if dna in (822, 823):
                # Remove last browsed directory and file, not filter settings.
                buf[base+96:base+1442] = bytes(1090 + 256)
            for offset in offsets:
                start = base + offset
                field = buf[start:start+1024]
                value = field.split(b"\0", 1)[0]
                if len(value) >= 1024:
                    raise ValueError("Unterminated path")
                if dna == 17 and value:
                    # Local append provenance only. No linked libraries are allowed.
                    value = b"//sources/" + sha256(value).hexdigest()[:20].encode() + b".blend"
                if dna == 778 and offset != 2128:
                    value = b""
                buf[start:start+1024] = value.ljust(1024, b"\0")


def encode(raw, output):
    with raw.open("rb") as src, mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_COPY) as buf:
        clean_buffers(buf)
        check_paths(buf)
        compressor = zstandard.ZstdCompressor(level=3)
        table = bytearray()
        chunk = 2 * 1024**2
        with output.open("xb") as out:
            for i in range(0, len(buf), chunk):
                data = buf[i:i+chunk]
                frame = compressor.compress(data)
                out.write(frame)
                table.extend(struct.pack("<II", len(frame), len(data)))
            # Standard seekable Zstd footer, without per-frame checksums.
            out.write(struct.pack("<II", 0x184D2A5E, len(table) + 9))
            out.write(table)
            out.write(struct.pack("<IBI", len(table)//8, 0, 0x8F92EAB1))


def check_paths(buf):
    """Inspect serialized metadata, not random bytes in image or simulation buffers."""
    import re
    pattern = re.compile(rb"/(?:root|home|Users|workspace|tmp|Volumes|mnt)/|autodl-tmp|//\.\./|(?:^|[ \"'])(?:[a-zA-Z]:[\\/])")
    for code, pos, size, dna, count in blocks(buf):
        if size > 65536 or count != 1 or code in (b"TEST", b"DNA1"):
            continue
        if dna not in PATHS and not (dna == 0 and code == b"DATA"):
            continue
        if dna == 0:
            # Text lines and IDProperty strings occupy their own DATA blocks.
            value = buf[pos:pos+size].split(b"\0", 1)[0]
            if not value.isascii():
                try:
                    value.decode()
                except UnicodeError:
                    continue
            if any(i < 9 for i in value):
                continue
            fields = [value]
        else:
            offsets = PATHS[dna][1]
            fields = [buf[pos+i:pos+i+1024] for i in offsets]
            if dna in (822, 823):
                fields.append(buf[pos+96:pos+1442])
        if any(pattern.search(field) for field in fields):
            raise ValueError(f"Local path remains in block {dna} at byte {pos}")
