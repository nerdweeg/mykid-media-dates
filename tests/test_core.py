from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from mykid_media_dates.core import (
    DateToWrite,
    existing_capture_date,
    is_valid_date_value,
    parse_filename_timestamp,
    parse_utc_offset,
)

CET = timezone(timedelta(hours=1))
OSLO = ZoneInfo("Europe/Oslo")


def test_parse_mykid_filename():
    ts = parse_filename_timestamp("2025-07-15 08-30-00-100000001.mp4", CET)
    assert ts == datetime(2025, 7, 15, 8, 30, 0, tzinfo=CET)


def test_parse_filename_with_path_and_no_id():
    assert parse_filename_timestamp("a/b/2026-01-02 03-04-05.jpg", CET) is not None


@pytest.mark.parametrize("name", ["IMG_1234.jpg", "2026-13-40 10-00-00-1.jpg", "photo.mp4"])
def test_parse_filename_rejects(name):
    assert parse_filename_timestamp(name, CET) is None


def test_summer_filename_becomes_oslo_summer_time():
    # MyKid filenames use UTC+1 all year; in summer the wall clock is one hour ahead.
    ts = parse_filename_timestamp("2025-07-15 08-30-00-1.mp4", CET)
    d = DateToWrite(ts.astimezone(OSLO))
    assert d.wall == "2025:07:15 09:30:00"
    assert d.offset == "+02:00"


def test_winter_filename_unchanged():
    ts = parse_filename_timestamp("2025-12-01 14-10-08-1.mp4", CET)
    d = DateToWrite(ts.astimezone(OSLO))
    assert d.with_offset == "2025:12:01 14:10:08+01:00"


@pytest.mark.parametrize(
    "value,ok",
    [
        ("0000:00:00 00:00:00", False),
        ("1904:01:01 00:00:00", False),
        ("1970:01:01 00:00:00", False),
        ("", False),
        (None, False),
        ("2025:07:15 09:30:00", True),
        ("2025:07:15 09:30:00+02:00", True),
    ],
)
def test_is_valid_date_value(value, ok):
    assert is_valid_date_value(value) is ok


def test_existing_capture_date_ignores_zero_quicktime_dates():
    tags = {"QuickTime:CreateDate": "0000:00:00 00:00:00"}
    assert existing_capture_date("video", tags) is None


def test_existing_capture_date_found():
    tags = {"ExifIFD:DateTimeOriginal": "2025:05:01 10:00:00"}
    assert existing_capture_date("image", tags) == (
        "ExifIFD:DateTimeOriginal",
        "2025:05:01 10:00:00",
    )


def test_modify_date_alone_is_not_a_capture_date():
    assert existing_capture_date("image", {"IFD0:ModifyDate": "2025:05:01 10:00:00"}) is None


@pytest.mark.parametrize("text,hours", [("+01:00", 1), ("-0530", -5.5), ("UTC", 0), ("+2", 2)])
def test_parse_utc_offset(text, hours):
    assert parse_utc_offset(text).utcoffset(None) == timedelta(hours=hours)
