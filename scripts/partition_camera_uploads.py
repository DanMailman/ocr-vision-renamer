#!/usr/bin/env python
"""
Partition a "Camera Uploads" style folder into date-range subfolders.

- Groups files by their modification DATE (local time).
- Keeps all files from a given date together.
- Combines consecutive dates into chunks of ~TARGET_FILES_PER_DIR files.
- Creates subfolders named yyyymmdd_yyyymmdd under the base folder.
- Moves files into their corresponding subfolder.

Usage:
    python partition_camera_uploads.py "C:/path/to/Camera Uploads"
"""

import argparse
import datetime as dt
import os
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Dict, List


TARGET_FILES_PER_DIR = 100  # "about 100" files per subdir


def get_file_date(path: Path) -> dt.date:
    """Return the file's modification date (local time)."""
    ts = path.stat().st_mtime
    return dt.date.fromtimestamp(ts)


def group_files_by_date(base_dir: Path) -> Dict[dt.date, List[Path]]:
    """Return {date: [files]} for all *files* in base_dir (non-recursive)."""
    by_date: Dict[dt.date, List[Path]] = defaultdict(list)

    for entry in base_dir.iterdir():
        if not entry.is_file():
            continue
        # If you want to limit to images only, uncomment this:
        # if entry.suffix.lower() not in {".jpg", ".jpeg", ".png", ".heic", ".mov", ".mp4"}:
        #     continue
        d = get_file_date(entry)
        by_date[d].append(entry)

    return by_date


def make_chunks(by_date: Dict[dt.date, List[Path]]) -> List[List[Path]]:
    """
    Given {date: [files]}, return a list of chunks.
    Each chunk is a list of files from consecutive dates.
    We keep all files from a date together; we stop a chunk when we
    have at least TARGET_FILES_PER_DIR files and we're at a day boundary.
    """
    chunks: List[List[Path]] = []
    current: List[Path] = []

    for day in sorted(by_date.keys()):
        day_files = sorted(by_date[day])  # sort within a day for stability
        day_count = len(day_files)

        # If adding this entire day would push us well past the target,
        # it's still OK: we're not fussy. We only break *before* adding
        # a day if the current chunk already has ≥ target files.
        if current and len(current) >= TARGET_FILES_PER_DIR:
            # Start a new chunk
            chunks.append(current)
            current = []

        current.extend(day_files)

    if current:
        chunks.append(current)

    return chunks


def describe_chunk(chunk: List[Path]) -> str:
    """Return 'yyyymmdd_yyyymmdd' for the date range in this chunk."""
    if not chunk:
        return "empty"

    dates = sorted(get_file_date(p) for p in chunk)
    start = dates[0]
    end = dates[-1]
    return f"{start:%Y%m%d}_{end:%Y%m%d}"


def partition_camera_uploads(base_dir: Path) -> None:
    if not base_dir.exists() or not base_dir.is_dir():
        raise SystemExit(f"Base directory does not exist or is not a folder: {base_dir}")

    print(f"Scanning {base_dir} ...")
    by_date = group_files_by_date(base_dir)
    if not by_date:
        print("No files found. Nothing to do.")
        return

    chunks = make_chunks(by_date)
    print(f"Found {sum(len(v) for v in by_date.values())} files.")
    print(f"Proposed {len(chunks)} subdirectories:")

    for i, chunk in enumerate(chunks, start=1):
        label = describe_chunk(chunk)
        print(f"  [{i}] {label} -> {len(chunk)} files")

    confirm = input("\nProceed with creating subdirs and moving files? [y/N] ").strip().lower()
    if confirm != "y":
        print("Aborted. No changes made.")
        return

    for chunk in chunks:
        if not chunk:
            continue
        label = describe_chunk(chunk)
        subdir = base_dir / label
        subdir.mkdir(exist_ok=True)
        print(f"\nMoving {len(chunk)} files into {subdir} ...")

        for path in chunk:
            target = subdir / path.name
            if target.exists():
                # Simple collision strategy: add a numeric suffix
                stem = target.stem
                suffix = target.suffix
                counter = 1
                while target.exists():
                    target = subdir / f"{stem}_{counter}{suffix}"
                    counter += 1
            print(f"  {path.name} -> {target}")
            shutil.move(str(path), str(target))

    print("\nDone.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Partition a camera uploads folder into date-range subfolders."
    )
    parser.add_argument(
        "base_dir",
        help="Path to the camera uploads folder (e.g. 'C:/Users/.../Camera Uploads')",
    )
    args = parser.parse_args()

    base = Path(args.base_dir).expanduser().resolve()
    partition_camera_uploads(base)


if __name__ == "__main__":
    main()
