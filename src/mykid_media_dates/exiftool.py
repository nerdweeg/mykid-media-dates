"""Thin wrapper around the exiftool command-line program.

All file paths are passed through UTF-8 argument files (-@) so that names with
characters like "å" work on Windows, macOS and Linux alike."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable, Optional, Sequence

COMMON = ["-charset", "filename=utf8", "-charset", "utf8"]


class ExifToolError(RuntimeError):
    pass


def find_exiftool(explicit: Optional[str] = None) -> str:
    candidate = explicit or os.environ.get("EXIFTOOL") or shutil.which("exiftool")
    if not candidate:
        raise ExifToolError(
            "exiftool was not found. Install it (https://exiftool.org) and make sure it is "
            "on PATH, or pass --exiftool /path/to/exiftool."
        )
    return candidate


def _run_with_argfile(exe: str, lines: Iterable[str]) -> subprocess.CompletedProcess:
    fd, argfile = tempfile.mkstemp(suffix=".args", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            for line in lines:
                if "\n" in line or "\r" in line:
                    raise ExifToolError(f"Refusing argument containing a newline: {line!r}")
                fh.write(line + "\n")
        return subprocess.run(
            [exe, "-@", argfile],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    finally:
        os.unlink(argfile)


def read_tags(exe: str, files: Sequence[Path]) -> dict[Path, dict]:
    """Read all tags (group1-prefixed) for many files in one exiftool run."""
    if not files:
        return {}
    lines = ["-json", "-G1", "-a", "-api", "QuickTimeUTC=1", "-api", "LargeFileSupport=1", *COMMON]
    lines += [str(f) for f in files]
    proc = _run_with_argfile(exe, lines)
    if not proc.stdout.strip():
        raise ExifToolError(f"exiftool returned no data:\n{proc.stderr}")
    result: dict[Path, dict] = {}
    for entry in json.loads(proc.stdout):
        result[Path(entry["SourceFile"]).resolve()] = entry
    return result


def write_tags(exe: str, jobs: Sequence[tuple[Path, list[str]]]) -> str:
    """Apply tag assignments in place, one -execute block per file.
    Returns exiftool's stderr (warnings/errors) for reporting."""
    if not jobs:
        return ""
    lines: list[str] = []
    for path, args in jobs:
        lines += ["-overwrite_original", "-P", "-m", *COMMON, *args, str(path), "-execute"]
    proc = _run_with_argfile(exe, lines)
    return proc.stderr.strip()
