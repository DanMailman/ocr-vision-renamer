from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# Core defaults (tuned for Windows safety + usefulness)
DEFAULT_MAX_BASENAME_CHARS = 80
DEFAULT_MIN_CONFIDENCE = 60
DEFAULT_MIN_TEXT_CHARS = 20
DEFAULT_MAX_PATH_LEN = 240  # conservative, under classic MAX_PATH

VALID_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

STOPWORDS = {
    "the", "and", "or", "of", "to", "in", "on", "for", "a", "an",
    "is", "it", "this", "that", "with", "by", "as", "at", "be",
    "from", "are", "was", "were", "has", "have", "had", "not",
    "you", "your", "we", "our",
}


@dataclass
class RenameSettings:
    """Configuration for planning/applying renames."""

    recursive: bool = True
    use_vision: bool = True
    dry_run: bool = True

    max_basename_chars: int = DEFAULT_MAX_BASENAME_CHARS
    min_confidence: int = DEFAULT_MIN_CONFIDENCE
    min_text_chars: int = DEFAULT_MIN_TEXT_CHARS
    max_path_len: int = DEFAULT_MAX_PATH_LEN

    log_path: Optional[Path] = None
