from __future__ import annotations

import argparse
from pathlib import Path

from ocr_vision_renamer.config import RenameSettings
from ocr_vision_renamer.core import plan_renames, apply_renames


def parse_args():
    p = argparse.ArgumentParser(description="OCR/Vision image renamer (CLI).")
    p.add_argument("--dir", "-d", required=True, help="Directory to process.")
    p.add_argument("--recursive", "-r", action="store_true", help="Recurse into subdirectories.")
    p.add_argument("--no-vision", action="store_true", help="Disable vision caption fallback.")
    p.add_argument("--max-name-len", type=int, default=80, help="Max filename length (without extension).")
    p.add_argument("--min-confidence", type=int, default=60, help="Min OCR confidence per word.")
    p.add_argument("--min-text-chars", type=int, default=20, help="Min text chars to count as 'has text'.")
    p.add_argument("--dry-run", action="store_true", help="Preview only; do not rename.")
    return p.parse_args()


def main():
    args = parse_args()
    root_dir = Path(args.dir).expanduser().resolve()
    if not root_dir.is_dir():
        raise SystemExit(f"Not a directory: {root_dir}")

    settings = RenameSettings(
        recursive=args.recursive,
        use_vision=not args.no_vision,
        dry_run=args.dry_run,
        max_basename_chars=args.max_name_len,
        min_confidence=args.min_confidence,
        min_text_chars=args.min_text_chars,
    )

    print(f"[INFO] Planning renames in: {root_dir}")
    proposals = plan_renames(root_dir, settings)
    print(f"[INFO] {len(proposals)} file(s) to rename.")

    if args.dry_run:
        for p in proposals:
            print(f"[DRY RUN] {p.old_path.name} -> {p.new_name} ({p.source})")
        return

    results = apply_renames(proposals, settings)
    for r in results:
        if r.error is None:
            print(f"[OK] {r.old_path.name} -> {r.new_path.name if r.new_path else 'UNKNOWN'}")
        else:
            print(f"[ERROR] {r.old_path.name}: {r.error}")


if __name__ == "__main__":
    main()
