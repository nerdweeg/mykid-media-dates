# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-13

### Added

- First release.
- Copies media from `input/` to `output/` and writes a capture date taken from the MyKid
  filename into files that have none. Files that already have a date are copied unchanged.
- Converts filename timestamps (UTC+01:00 all year) to local time (`Europe/Oslo` by default).
- Writes EXIF dates to photos, and QuickTime, Keys and XMP dates to videos.
- Writes an XMP sidecar when a malformed video cannot be modified.
- Adds a CSV report, `--dry-run`, `--overwrite`, `--verbose` and `--quiet`.
