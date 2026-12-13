# mykid-media-dates

[![tests](https://github.com/nerdweeg/mykid-media-dates/actions/workflows/tests.yml/badge.svg)](https://github.com/nerdweeg/mykid-media-dates/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Gives photos and videos downloaded from the **MyKid** kindergarten app a proper
"date taken", so Lightroom, Apple Photos, digiKam and other photo apps sort them correctly.

> 🇳🇴 **Kort fortalt:** Last ned bilder fra MyKid, pakk ut zip-fila i `input/`, kjør
> `mykid-media-dates`, og importer `output/` i Lightroom. Filer som mangler "tatt"-dato får
> den fra filnavnet. Filer som allerede har en dato blir ikke endret. Originalene røres aldri.

## The problem

When you select media in MyKid and download it, you get a zip with a `MyKid media 1/`
folder. If the kindergarten uses albums, the files are in one folder per album.
Otherwise they all sit directly in `MyKid media 1/`, or you get a mix of both:

```
MyKid media 1/
├── Juli 2025/                                ← album (optional)
│   ├── 2025-07-15 08-30-00-100000001.mp4
│   └── 2025-07-15 08-31-12-100000002.jpeg
├── Sommerfest 2025/
│   └── ...
└── 2025-09-01 10-00-00-100000004.jpg         ← or loose files, no albums
```

The tool handles any folder layout: it walks every subfolder.

The files have **no usable capture date in their metadata**:

| | What's in the file | What Lightroom does |
|---|---|---|
| Photos | No EXIF, XMP or IPTC at all (at most a bare JFIF header) | Falls back to the file's modification time. That time is correct for some downloads and is the unzip time for others. |
| Videos | QuickTime dates present but zeroed (`0000:00:00 00:00:00`) | Uses the zeroed field instead of falling back, so the videos land on the wrong date. |

The filename does contain a timestamp: `YYYY-MM-DD HH-MM-SS-<media id>.<ext>`.

## What the tool does

For every photo/video in `input/`, it writes a copy to `output/` with the same folder
structure:

| File already has a capture date in its metadata? | Result |
|---|---|
| Yes | Copied **unchanged**. A date from the camera is better than the one in the filename. |
| No, and the filename has a timestamp | The date from the filename is written into the copy's metadata. |
| No, and no timestamp in the filename | Copied unchanged and listed as `no-date-found`. |

Zeroed or placeholder dates (before 1971) count as missing.

* The **input folder is never modified**.
* **Photos** (`.jpg .jpeg .png .heic .heif`) get EXIF `DateTimeOriginal`, `CreateDate`
  and the matching `OffsetTime*` tags.
* **Videos** (`.mp4 .mov .m4v`) get:
  * QuickTime movie, track and media dates, stored in UTC as the spec requires
  * Apple's `Keys:CreationDate`, which keeps the local UTC offset
  * XMP `DateTimeOriginal` and `CreateDate`
* Some MyKid videos are slightly malformed, so ExifTool refuses to rewrite them. For those,
  the date goes into an **XMP sidecar** next to the video (`clip.mp4` → `clip.xmp`), which
  Lightroom reads on import.
* Every file that gets a date also gets its modification time set to that date.
* A report, `output/mykid-media-dates-report.csv`, lists what happened to each file.
* Running it again skips files that are already in `output/`. Use `--overwrite` to redo them.

### About the timestamp in the filename

* **Timezone:** MyKid filenames use **Norwegian standard time (UTC+01:00) all year**, with
  no daylight saving. The modification times stored in MyKid's zip line up with the
  filenames only when they are read that way. In summer, the filename is therefore one hour
  behind the clock on the wall: `2025-07-15 08-30-00` was really 09:30:00 CEST. The tool
  converts it to local time in `Europe/Oslo`. Use `--timezone` and `--filename-utc-offset`
  to change this.
* **Upload time, not capture time:** the timestamp is most likely when the staff
  *uploaded* the photo, which can be later than when it was taken. That's why a capture
  date that already exists in the metadata always wins.

## Installation

You need **Python 3.10+** and **[ExifTool](https://exiftool.org)**.

| OS | Install ExifTool |
|---|---|
| macOS | `brew install exiftool` |
| Windows | `winget install OliverBetz.ExifTool`, or download it from [exiftool.org](https://exiftool.org) and put `exiftool.exe` on your `PATH` |
| Debian/Ubuntu | `sudo apt install libimage-exiftool-perl` |

If ExifTool is not on your `PATH`, point to it with `--exiftool` or the `EXIFTOOL`
environment variable.

Then clone the repository and set up a virtual environment.

**macOS / Linux**

```bash
git clone https://github.com/nerdweeg/mykid-media-dates.git
cd mykid-media-dates
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/nerdweeg/mykid-media-dates.git
cd mykid-media-dates
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

## Usage

1. In MyKid, select the media you want and download it.
2. Unzip the download into `input/`.
3. Run:

   ```bash
   mykid-media-dates            # or: python -m mykid_media_dates
   ```

4. Import `output/` into Lightroom (or any other photo app).

```
input/                         ← the unzipped MyKid download (never modified)
└── MyKid media 1/...
output/                        ← fixed copies, same structure
├── MyKid media 1/...
└── mykid-media-dates-report.csv
```

Both folders are ignored by git, so your photos never end up in a commit.

You can also point the tool at any folders you like:

```bash
mykid-media-dates -i ~/Downloads/"MyKid download" -o ~/Pictures/MyKid --dry-run
```

### Options

```
-i, --input DIR              folder with the unzipped download   (default: ./input)
-o, --output DIR             folder for the fixed copies          (default: ./output)
    --timezone TZ            where the photos were taken          (default: Europe/Oslo)
    --filename-utc-offset    UTC offset of filename timestamps    (default: +01:00)
    --overwrite              redo files that are already in output
    --dry-run                show what would happen, write nothing
    --exiftool PATH          path to exiftool if it is not on PATH
-v, --verbose                list every file, not just problems
-q, --quiet                  only print the summary
    --version                show the version
```

Exit codes: `0` success, `1` at least one file could not be dated, `2` usage or setup
error.

## Development

```bash
pip install -e '.[dev]'
pytest
ruff check . && ruff format --check .
```

The tests use tiny synthetic files in `tests/fixtures/`. **Never commit real photos of
children**, not even as test data.

## License

[MIT](LICENSE). This project is not affiliated with or endorsed by MyKid.
