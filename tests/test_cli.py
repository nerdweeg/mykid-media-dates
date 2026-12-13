"""End-to-end tests. They need exiftool on PATH and use tiny synthetic files."""

import csv
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from mykid_media_dates.cli import REPORT_NAME, run

FIXTURES = Path(__file__).parent / "fixtures"
EXIFTOOL = shutil.which("exiftool")
pytestmark = pytest.mark.skipif(EXIFTOOL is None, reason="exiftool not installed")


def instant(value: str) -> datetime:
    """exiftool shows QuickTime (UTC) dates in the machine's local timezone,
    so compare points in time, not strings."""
    return datetime.strptime(value, "%Y:%m:%d %H:%M:%S%z")


def tags(path: Path) -> dict:
    out = subprocess.run(
        [EXIFTOOL, "-json", "-G1", "-api", "QuickTimeUTC=1", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out)[0]


@pytest.fixture
def dirs(tmp_path):
    inp, out = tmp_path / "input", tmp_path / "output"
    # MyKid's zip holds "MyKid media 1/", with album folders and/or loose files.
    root = inp / "MyKid media 1"
    album = root / "Juli 2025"
    album.mkdir(parents=True)
    shutil.copy(FIXTURES / "tiny.jpg", root / "2025-09-01 10-00-00-100000004.jpg")
    shutil.copy(FIXTURES / "tiny.mp4", album / "2025-07-15 08-30-00-100000001.mp4")
    shutil.copy(FIXTURES / "tiny.jpg", album / "2025-12-01 14-10-08-100000002.jpg")
    # A photo that already has a (different) date: must be left alone.
    has_date = album / "2025-07-20 12-00-00-100000003.jpg"
    shutil.copy(FIXTURES / "tiny.jpg", has_date)
    subprocess.run(
        [
            EXIFTOOL,
            "-q",
            "-overwrite_original",
            "-DateTimeOriginal=2025:07:18 09:15:00",
            str(has_date),
        ],
        check=True,
    )
    shutil.copy(FIXTURES / "tiny.jpg", album / "random.jpg")  # no date anywhere
    (inp / ".DS_Store").write_bytes(b"x")
    (album / "notes.txt").write_text("hi")
    return inp, out


def test_end_to_end(dirs):
    inp, out = dirs
    before = {p: p.read_bytes() for p in inp.rglob("*") if p.is_file()}

    assert run(["-i", str(inp), "-o", str(out), "-q"]) == 0

    # Input untouched
    assert before == {p: p.read_bytes() for p in inp.rglob("*") if p.is_file()}

    album = out / "MyKid media 1" / "Juli 2025"
    video = tags(album / "2025-07-15 08-30-00-100000001.mp4")
    assert video["Keys:CreationDate"] == "2025:07:15 09:30:00+02:00"
    assert instant(video["QuickTime:CreateDate"]) == instant("2025:07:15 09:30:00+02:00")

    photo = tags(album / "2025-12-01 14-10-08-100000002.jpg")
    assert photo["ExifIFD:DateTimeOriginal"] == "2025:12:01 14:10:08"
    assert photo["ExifIFD:OffsetTimeOriginal"] == "+01:00"

    kept = tags(album / "2025-07-20 12-00-00-100000003.jpg")
    assert kept["ExifIFD:DateTimeOriginal"] == "2025:07:18 09:15:00"

    loose = tags(out / "MyKid media 1" / "2025-09-01 10-00-00-100000004.jpg")
    assert loose["ExifIFD:DateTimeOriginal"] == "2025:09:01 11:00:00"

    assert (album / "random.jpg").exists()
    assert not (album / "notes.txt").exists()
    assert not (out / ".DS_Store").exists()

    with (out / REPORT_NAME).open(encoding="utf-8") as fh:
        actions = {Path(r["file"]).name: r["action"] for r in csv.DictReader(fh)}
    assert actions == {
        "2025-07-15 08-30-00-100000001.mp4": "set-from-filename",
        "2025-12-01 14-10-08-100000002.jpg": "set-from-filename",
        "2025-07-20 12-00-00-100000003.jpg": "kept-existing",
        "2025-09-01 10-00-00-100000004.jpg": "set-from-filename",
        "random.jpg": "no-date-found",
        "notes.txt": "skipped-not-media",
    }


def test_second_run_skips_existing(dirs):
    inp, out = dirs
    run(["-i", str(inp), "-o", str(out), "-q"])
    run(["-i", str(inp), "-o", str(out), "-q"])
    with (out / REPORT_NAME).open(encoding="utf-8") as fh:
        actions = {r["action"] for r in csv.DictReader(fh) if r["kind"] != "other"}
    assert actions == {"skipped-exists"}


def test_dry_run_writes_nothing(dirs):
    inp, out = dirs
    assert run(["-i", str(inp), "-o", str(out), "--dry-run", "-q"]) == 0
    assert not out.exists()


def test_refuses_output_inside_input(dirs):
    inp, _ = dirs
    assert run(["-i", str(inp), "-o", str(inp / "out"), "-q"]) == 2


def test_sidecar_fallback_when_file_cannot_be_written(dirs, monkeypatch):
    """Some MyKid videos are slightly malformed and exiftool refuses to edit them."""
    import mykid_media_dates.cli as cli

    monkeypatch.setattr(cli, "write_tags", lambda exe, jobs: "Error: simulated")
    inp, out = dirs
    assert run(["-i", str(inp), "-o", str(out), "-q"]) == 0

    album = out / "MyKid media 1" / "Juli 2025"
    sidecar = album / "2025-07-15 08-30-00-100000001.xmp"
    assert sidecar.exists()
    assert tags(sidecar)["XMP-exif:DateTimeOriginal"] == "2025:07:15 09:30:00+02:00"
    with (out / REPORT_NAME).open(encoding="utf-8") as fh:
        actions = {Path(r["file"]).name: r["action"] for r in csv.DictReader(fh)}
    assert actions["2025-07-15 08-30-00-100000001.mp4"] == "sidecar-from-filename"
