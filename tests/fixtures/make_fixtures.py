"""Regenerate the tiny synthetic test files (no real photos, no metadata).

Run from the repository root: python tests/fixtures/make_fixtures.py
"""

import base64
import struct
from pathlib import Path

HERE = Path(__file__).parent

# 1x1 grey baseline JPEG without EXIF.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////"
    "////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAA"
    "AAAAAP/aAAgBAQABPxA="
)


def box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def tiny_mp4() -> bytes:
    """Minimal MP4 (ftyp + moov/mvhd + empty mdat) with zeroed dates, like MyKid's videos."""
    ftyp = box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    mvhd = box(
        b"mvhd",
        bytes(4)  # version + flags
        + struct.pack(">IIII", 0, 0, 1000, 0)  # created, modified, timescale, duration
        + struct.pack(">IH", 0x00010000, 0x0100)  # rate, volume
        + bytes(10)
        + struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)  # matrix
        + bytes(24)
        + struct.pack(">I", 2),  # next track id
    )
    return ftyp + box(b"moov", mvhd) + box(b"mdat", b"")


if __name__ == "__main__":
    (HERE / "tiny.jpg").write_bytes(JPEG)
    (HERE / "tiny.mp4").write_bytes(tiny_mp4())
