#!/usr/bin/env python
"""
Batch-rename all date-range subdirectories using the OCR/Vision renamer,
optionally in parallel.

- Expects a base directory that contains subfolders named like:
    20240101_20240105, 20240106_20240109, ...
- For each such subfolder:
    * Runs plan_renames() with recursive=True.
    * Prints how many files and how many proposed renames.
    * Runs apply_renames() to actually rename files (with logging).

Usage:

    python scripts/batch_rename_date_dirs.py "C:/path/to/Camera Uploads"

Optional:

    python scripts/batch_rename_date_dirs.py "C:/path/to/Camera Uploads" --workers 3
"""

import argparse
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

from ocr_vision_renamer.core import (
    RenameSettings,
    plan_renames,
    apply_renames,
    init_openai_client,
)

# Only process subdirs whose names look like YYYYMMDD_YYYYMMDD
SUBDIR_PATTERN = re.compile(r"^\d{8}_\d{8}$")


def find_date_range_dirs(base_dir: Path) -> List[Path]:
    """Return a sorted list of subdirectories matching SUBDIR_PATTERN."""
    dirs: List[Path] = []
    for entry in base_dir.iterdir():
        if entry.is_dir() and SUBDIR_PATTERN.match(entry.name):
            dirs.append(entry)
    dirs.sort()
    return dirs


def process_one_dir(dir_path: Path, settings: RenameSettings) -> None:
    """Run the renamer on a single directory."""
    print(f"\n=== Processing {dir_path} ===")

    proposals = plan_renames(dir_path, settings)
    total = len(proposals)
    changed = sum(1 for p in proposals if p.old_path != p.new_path)

    print(f"  Files analyzed: {total}")
    print(f"  Proposed renames: {changed}")

    if changed == 0:
        print("  Nothing to rename in this directory.")
        return

    print(f"  Applying {changed} renames...")
    apply_renames(dir_path, proposals, settings)
    print("  Done (logged in logs/).")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Batch-rename all date-range subdirectories using OCR/Vision."
    )
    parser.add_argument(
        "base_dir",
        help="Path to the parent directory containing yyyymmdd_yyyymmdd subfolders.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=2,
        help="Number of subdirectories to process in parallel (default: 2).",
    )
    args = parser.parse_args()

    base = Path(args.base_dir).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        raise SystemExit(f"Base directory does not exist or is not a folder: {base}")

    # Initialize OpenAI client once, fail fast if unavailable
    if not init_openai_client():
        raise SystemExit(
            "OpenAI client could not be initialized. "
            "Check OPENAI_API_KEY and that the 'openai' package is installed."
        )

    subdirs = find_date_range_dirs(base)
    if not subdirs:
        print("No matching date-range subdirectories found.")
        return

    print(f"Found {len(subdirs)} date-range subdirectories:")
    for d in subdirs:
        print(f"  - {d.name}")

    confirm = input(
        f"\nProceed with OCR/Vision renaming in ALL of these subdirectories "
        f"using up to {args.workers} worker(s)? [y/N] "
    ).strip().lower()
    if confirm != "y":
        print("Aborted. No changes made.")
        return

    settings = RenameSettings(
        recursive=True,
        max_basename_chars=80,
    )

    # Parallel processing of subdirs
    workers = max(1, args.workers)
    print(f"\nStarting parallel processing with {workers} worker(s)...")

    # We keep a mapping from Future -> dir_path for nicer error reporting
    futures = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for d in subdirs:
            fut = executor.submit(process_one_dir, d, settings)
            futures[fut] = d

        for fut in as_completed(futures):
            d = futures[fut]
            try:
                fut.result()
            except Exception as e:
                # We don't crash the whole run, but we report the error.
                print(f"\n[ERROR] Exception while processing {d}: {e}")

    print("\nAll done.")


if __name__ == "__main__":
    main()
