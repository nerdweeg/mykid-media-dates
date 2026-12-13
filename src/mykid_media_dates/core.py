"""Pure logic: filename parsing, timezone handling and deciding whether a file
already carries a capture date. No I/O here, so it is easy to test."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Mapping, Optional

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v"}
MEDIA_EXTS = IMAGE_EXTS | VIDEO_EXTS

# MyKid names files like "2025-07-15 08-30-00-100000001.mp4":
# date, time (HH-MM-SS) and a numeric media id.
FILENAME_RE = re.compile(
    r"^(?P<y>\d{4})-(?P<mo>\d{2})-(?P<d>\d{2})"
    r"[ _T](?P<h>\d{2})-(?P<mi>\d{2})-(?P<s>\d{2})"
    r"(?:-(?P<id>\d+))?"
)

# Tags that count as "this file already knows when it was taken".
# Keys are exiftool group1:tag names as returned by `exiftool -json -G1`.
IMAGE_DATE_TAGS = (
    "ExifIFD:DateTimeOriginal",
    "ExifIFD:CreateDate",
    "XMP-exif:DateTimeOriginal",
    "XMP-photoshop:DateCreated",
    "XMP-xmp:CreateDate",
    "IPTC:DateCreated",
    "PNG:CreationTime",
)
VIDEO_DATE_TAGS = (
    "QuickTime:CreateDate",
    "Keys:CreationDate",
    "UserData:DateTimeOriginal",
    "ItemList:ContentCreateDate",
    "XMP-exif:DateTimeOriginal",
    "XMP-xmp:CreateDate",
)

_DATE_RE = re.compile(r"^(\d{4}):(\d{2}):(\d{2})")


def parse_utc_offset(text: str) -> timezone:
    """'+01:00' / '-0530' / 'UTC' -> fixed timezone."""
    if text.upper() in ("UTC", "Z"):
        return timezone.utc
    m = re.fullmatch(r"([+-])(\d{1,2}):?(\d{2})?", text.strip())
    if not m:
        raise ValueError(f"Invalid UTC offset: {text!r} (expected e.g. +01:00)")
    sign = 1 if m.group(1) == "+" else -1
    delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0))
    return timezone(sign * delta)


def parse_filename_timestamp(name: str, source_tz: tzinfo) -> Optional[datetime]:
    """Return an aware datetime from a MyKid filename, or None if it does not match."""
    m = FILENAME_RE.match(Path(name).name)
    if not m:
        return None
    try:
        return datetime(
            int(m["y"]),
            int(m["mo"]),
            int(m["d"]),
            int(m["h"]),
            int(m["mi"]),
            int(m["s"]),
            tzinfo=source_tz,
        )
    except ValueError:
        return None


def is_valid_date_value(value: object) -> bool:
    """exiftool writes empty QuickTime dates as '0000:00:00 00:00:00'.
    Anything before 1971 is treated as a placeholder/epoch value."""
    if value is None:
        return False
    m = _DATE_RE.match(str(value).strip())
    if not m:
        return False
    year, month, day = (int(g) for g in m.groups())
    return year >= 1971 and 1 <= month <= 12 and 1 <= day <= 31


def media_kind(path: Path) -> Optional[str]:
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    return None


def existing_capture_date(kind: str, tags: Mapping[str, object]) -> Optional[tuple[str, str]]:
    """Return (tag, value) of the first valid capture date already in the file."""
    for tag in IMAGE_DATE_TAGS if kind == "image" else VIDEO_DATE_TAGS:
        value = tags.get(tag)
        if is_valid_date_value(value):
            return tag, str(value)
    return None


@dataclass(frozen=True)
class DateToWrite:
    local: datetime  # aware, in the target timezone

    @property
    def wall(self) -> str:
        return self.local.strftime("%Y:%m:%d %H:%M:%S")

    @property
    def offset(self) -> str:
        off = self.local.strftime("%z")  # +0200
        return f"{off[:3]}:{off[3:]}"

    @property
    def with_offset(self) -> str:
        return f"{self.wall}{self.offset}"


def exiftool_write_args(kind: str, date: DateToWrite) -> list[str]:
    """exiftool tag assignments that make Lightroom & friends see a capture date."""
    if kind == "image":
        return [
            f"-ExifIFD:DateTimeOriginal={date.wall}",
            f"-ExifIFD:CreateDate={date.wall}",
            f"-ExifIFD:OffsetTimeOriginal={date.offset}",
            f"-ExifIFD:OffsetTimeDigitized={date.offset}",
        ]
    # Videos: QuickTime dates are stored in UTC; with -api QuickTimeUTC=1 exiftool
    # converts the offset-aware value for us. Also write Apple's Keys:CreationDate
    # (keeps the local offset) and XMP, which Lightroom reads as well.
    v = date.with_offset
    return [
        "-api",
        "QuickTimeUTC=1",
        f"-QuickTime:CreateDate={v}",
        f"-QuickTime:ModifyDate={v}",
        f"-QuickTime:TrackCreateDate={v}",
        f"-QuickTime:TrackModifyDate={v}",
        f"-QuickTime:MediaCreateDate={v}",
        f"-QuickTime:MediaModifyDate={v}",
        f"-Keys:CreationDate={v}",
        f"-XMP-exif:DateTimeOriginal={v}",
        f"-XMP-xmp:CreateDate={v}",
    ]


def sidecar_path(media: Path) -> Path:
    """Adobe convention: 'clip.mp4' -> 'clip.xmp' next to it."""
    return media.with_suffix(".xmp")


def sidecar_xmp(date: DateToWrite) -> str:
    v = date.local.isoformat(timespec="seconds")  # 2025-12-01T14:10:08+01:00
    return f"""<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:exif="http://ns.adobe.com/exif/1.0/"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"
   exif:DateTimeOriginal="{v}"
   xmp:CreateDate="{v}"
   photoshop:DateCreated="{v}"/>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>
"""
