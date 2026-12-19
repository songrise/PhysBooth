"""Remove local source filenames from known texture header fields only.

Shared by the host encoder and the Blender verifier. Fixed-length edits keep
image offsets intact. Never touch an image's pixel stream, ICC or rights tags.
"""
import re
import struct
import zlib

LIMIT = 131072
LOCAL_FILE = re.compile(rb"(?:[a-zA-Z]:[\\/]|/(?:root|home|Users|Volumes|tmp|mnt)/)")


def _redact(data, start, end):
    if LOCAL_FILE.match(data[start:end]):
        data[start:end] = b"-" * (end - start)


def _exr(data):
    pos = 8
    while pos < len(data) and data[pos]:
        name_end = data.index(0, pos)
        type_end = data.index(0, name_end + 1)
        size = struct.unpack_from("<I", data, type_end + 1)[0]
        start = type_end + 5
        if data[pos:name_end] == b"File" and data[name_end+1:type_end] == b"string":
            if start + size > len(data):
                raise ValueError("Oversized EXR source field")
            _redact(data, start, start + size)
        pos = start + size


def _png(data):
    pos = 8
    while pos + 12 <= len(data):
        size = struct.unpack_from(">I", data, pos)[0]
        end = pos + 8 + size
        if end + 4 > len(data) or data[pos+4:pos+8] in (b"IDAT", b"IEND"):
            break
        if data[pos+4:pos+13] == b"tEXtFile\0":
            if zlib.crc32(data[pos+4:end]) != struct.unpack_from(">I", data, end)[0]:
                raise ValueError("Invalid PNG metadata checksum")
            _redact(data, pos + 13, end)
            struct.pack_into(">I", data, end, zlib.crc32(data[pos+4:end]))
        pos = end + 4


def _jpeg(data):
    # The pine textures repeat the EXIF ImageDescription in XMP and IPTC.
    pos = 2
    path = None
    while pos + 4 <= len(data) and data[pos] == 255:
        tag = data[pos + 1]
        if tag in (0xda, 0xd9):
            break
        end = pos + 2 + struct.unpack_from(">H", data, pos+2)[0]
        if end <= pos+3 or end > len(data):
            break
        segment = data[pos+4:end]
        if tag == 0xe1 and segment.startswith(b"Exif\0\0II*\0"):
            offset = 6 + struct.unpack_from("<I", segment, 10)[0]
            count = struct.unpack_from("<H", segment, offset)[0]
            for i in range(count):
                key, kind, size, pointer = struct.unpack_from("<HHII", segment, offset+2+i*12)
                if key == 270 and kind == 2 and size > 4:
                    value = bytes(segment[6+pointer:6+pointer+size]).rstrip(b"\0")
                    if LOCAL_FILE.match(value):
                        path = value
        if path and tag in (0xe1, 0xed) and segment.startswith(
            (b"Exif\0\0", b"http://ns.adobe.com/xap/", b"Photoshop 3.0\0")
        ):
            data[pos+4:end] = segment.replace(path, b"-" * len(path))
        pos = end


def cleaned(header):
    if not LOCAL_FILE.search(header):
        return header
    data = bytearray(header)
    if data.startswith(b"v/1\x01"):
        _exr(data)
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        _png(data)
    elif data.startswith(b"\xff\xd8\xff"):
        _jpeg(data)
    return bytes(data)
