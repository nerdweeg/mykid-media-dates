"""Command-line entry point.

Copies every photo/video from INPUT to OUTPUT (same folder structure) and makes
sure each copy has a "date taken" in its metadata:

* If the file already has a capture date, it is copied untouched.
* Otherwise the timestamp from the MyKid filename is written into the copy.

The input folder is never modified."""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import tzinfo
from pathlib import Path
from typing import Optional

from . import __version__
from .core import (
    DateToWrite,
    exiftool_write_args,
    existing_capture_date,
    media_kind,
    parse_filename_timestamp,
    parse_utc_offset,
    sidecar_path,
    sidecar_xmp,
)
from .exiftool import ExifToolError, find_exiftool, read_tags, write_tags

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - Python < 3.9
    sys.exit("Python 3.9 or newer is required.")

REPORT_NAME = "mykid-media-dates-report.csv"


@dataclass
class Row:
    file: str
    kind: str
    # kept-existing | set-from-filename | sidecar-from-filename | no-date-found
    # | skipped-exists | skipped-not-media | error
    action: str
    date: str = ""
    source: str = ""
    note: str = ""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mykid-media-dates",
        description="Give MyKid photos and videos a proper 'date taken' so Lightroom "
        "and other photo apps sort them correctly.",
    )
    p.add_argument(
        "-i",
        "--input",
        type=Path,
        default=Path("input"),
        help="Folder with the unzipped MyKid download (default: ./input)",
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("output"),
        help="Folder to write fixed copies to (default: ./output)",
    )
    p.add_argument(
        "--timezone",
        default="Europe/Oslo",
        help="IANA timezone the photos were taken in (default: Europe/Oslo)",
    )
    p.add_argument(
        "--filename-utc-offset",
        default="+01:00",
        help="UTC offset of the timestamps in MyKid filenames. MyKid uses "
        "Norwegian standard time all year, without daylight saving (default: +01:00)",
    )
    p.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace files that already exist in the output folder",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would happen without copying or writing anything",
    )
    p.add_argument("--exiftool", help="Path to the exiftool executable (default: found on PATH)")
    p.add_argument("-q", "--quiet", action="store_true", help="Only print the summary")
    p.add_argument(
        "-v", "--verbose", action="store_true", help="List every file, not just problems"
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def discover(input_dir: Path) -> tuple[list[Path], list[Path]]:
    media, other = [], []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(input_dir).parts
        if any(part.startswith(".") for part in rel_parts) or path.name.startswith("._"):
            continue  # .DS_Store, .gitkeep, macOS resource forks, hidden folders
        (media if media_kind(path) else other).append(path)
    return media, other


def decide(
    rel: Path, kind: str, tags: dict, filename_tz: tzinfo, target_tz: tzinfo
) -> tuple[Row, Optional[DateToWrite]]:
    """Decide what to do with one file. Returns the report row and, if the file
    needs a date written, the date to write."""
    found = existing_capture_date(kind, tags)
    if found:
        tag, value = found
        return Row(str(rel), kind, "kept-existing", date=value, source=tag), None
    ts = parse_filename_timestamp(rel.name, filename_tz)
    if ts is None:
        note = "no metadata date and filename has no timestamp; copied as-is"
        return Row(str(rel), kind, "no-date-found", note=note), None
    date = DateToWrite(ts.astimezone(target_tz))
    return Row(str(rel), kind, "set-from-filename", date=date.with_offset, source="filename"), date


def run(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    input_dir: Path = args.input.resolve()
    output_dir: Path = args.output.resolve()

    if not input_dir.is_dir():
        print(f"Input folder not found: {input_dir}", file=sys.stderr)
        return 2
    if output_dir == input_dir or input_dir in output_dir.parents:
        print("The output folder must not be the input folder or inside it.", file=sys.stderr)
        return 2
    try:
        target_tz: tzinfo = ZoneInfo(args.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        print(
            f"Unknown timezone: {args.timezone!r}. On Windows run: pip install tzdata",
            file=sys.stderr,
        )
        return 2
    try:
        filename_tz = parse_utc_offset(args.filename_utc_offset)
        exe = find_exiftool(args.exiftool)
    except (ValueError, ExifToolError) as exc:
        print(exc, file=sys.stderr)
        return 2

    media, other = discover(input_dir)
    if not media:
        print(f"No photos or videos found in {input_dir}")
        return 0
    log = (lambda *_: None) if args.quiet else print
    log(f"Reading metadata from {len(media)} files in {input_dir} ...")
    tags_by_file = read_tags(exe, [p.resolve() for p in media])

    rows: list[Row] = []
    jobs: list[tuple[Path, list[str]]] = []
    planned: dict[Path, tuple[Row, DateToWrite]] = {}

    for src in media:
        rel = src.relative_to(input_dir)
        dst = output_dir / rel
        kind = media_kind(src) or ""
        tags = tags_by_file.get(src.resolve(), {})

        if dst.exists() and not args.overwrite:
            rows.append(
                Row(str(rel), kind, "skipped-exists", note="already in output (use --overwrite)")
            )
            continue

        row, date = decide(rel, kind, tags, filename_tz, target_tz)
        rows.append(row)

        if args.dry_run:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if date is not None:
            jobs.append((dst, exiftool_write_args(kind, date)))
            planned[dst.resolve()] = (row, date)

    if not args.dry_run and jobs:
        log(f"Writing dates to {len(jobs)} files ...")
        stderr = write_tags(exe, jobs)
        # Verify: every file we wrote must now report a capture date.
        after = read_tags(exe, list(planned))
        for path, (row, date) in planned.items():
            if not existing_capture_date(row.kind, after.get(path, {})):
                # Typically a slightly malformed video that exiftool refuses to
                # rewrite. Fall back to an XMP sidecar, which Lightroom reads.
                sidecar = sidecar_path(path)
                if sidecar.exists() and not args.overwrite:
                    row.action = "error"
                    row.note = f"date could not be written and {sidecar.name} already exists"
                else:
                    sidecar.write_text(sidecar_xmp(date), encoding="utf-8")
                    row.action = "sidecar-from-filename"
                    row.note = f"file could not be modified; date written to {sidecar.name}"
            # Also set the file's modification time, used by file browsers and
            # as a last-resort fallback by many photo apps.
            ts = date.local.timestamp()
            os.utime(path, (ts, ts))
        if stderr and args.verbose:
            print(stderr, file=sys.stderr)

    for path in other:
        rows.append(Row(str(path.relative_to(input_dir)), "other", "skipped-not-media"))

    for r in rows:
        if args.verbose or r.action not in ("kept-existing", "set-from-filename", "skipped-exists"):
            log(f"  {r.action:<22} {r.file}  {r.date}  {r.note}".rstrip())

    if not args.dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        report = output_dir / REPORT_NAME
        with report.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "kind", "action", "date", "source", "note"])
            for r in rows:
                w.writerow([r.file, r.kind, r.action, r.date, r.source, r.note])

    counts: dict[str, int] = {}
    for r in rows:
        counts[r.action] = counts.get(r.action, 0) + 1
    print()
    print("Dry run - nothing was written." if args.dry_run else f"Output: {output_dir}")
    for action in (
        "kept-existing",
        "set-from-filename",
        "sidecar-from-filename",
        "no-date-found",
        "skipped-exists",
        "skipped-not-media",
        "error",
    ):
        if counts.get(action):
            print(f"  {action:<22} {counts[action]}")
    if not args.dry_run:
        print(f"Report: {output_dir / REPORT_NAME}")
    return 1 if counts.get("error") else 0


def main() -> None:
    try:
        sys.exit(run())
    except ExifToolError as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
