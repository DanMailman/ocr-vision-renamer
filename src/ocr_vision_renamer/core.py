from __future__ import annotations

import base64
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None  # type: ignore

# ---------------------------------------------------------------------
# OpenAI client management
# ---------------------------------------------------------------------

_openai_client: Optional["OpenAI"] = None


def init_openai_client() -> bool:
    """
    Initialize a global OpenAI client if an API key is available.

    Returns:
        True  -> client is ready and vision features are available.
        False -> client is not available; caller should treat this as fatal.
    """
    global _openai_client

    if _openai_client is not None:
        return True

    if OpenAI is None:
        print(
            "[ERROR] The 'openai' Python package is not installed; "
            "vision features are unavailable.",
            file=sys.stderr,
        )
        return False

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print(
            "[ERROR] OPENAI_API_KEY is not set; vision features are unavailable.",
            file=sys.stderr,
        )
        return False

    try:
        _openai_client = OpenAI(api_key=api_key)
    except Exception as e:  # pragma: no cover
        print(f"[ERROR] Failed to initialize OpenAI client: {e}", file=sys.stderr)
        _openai_client = None
        return False

    return True


# ---------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------


@dataclass
class RenameSettings:
    """
    Settings for a rename pass.

    This tool always uses OpenAI vision for both text and background
    analysis. There is no dry-run mode at the core level; the GUI
    controls whether Apply Renames is clicked.
    """
    recursive: bool
    max_basename_chars: int = 80
    max_path_len: int = 240


@dataclass
class RenameProposal:
    """
    Proposed rename for a single image file.
    """
    old_path: Path
    new_path: Path
    new_name: str
    source: str        # 'text', 'text+background', 'background', 'none'
    text: str          # raw text/background info for debugging


# ---------------------------------------------------------------------
# File iteration helpers
# ---------------------------------------------------------------------

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}


def iter_image_files(root_dir: Path, recursive: bool) -> Iterable[Path]:
    """
    Yield image files under root_dir.
    """
    if recursive:
        for path in root_dir.rglob("*"):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTS:
                yield path
    else:
        for path in root_dir.iterdir():
            if path.is_file() and path.suffix.lower() in IMAGE_EXTS:
                yield path


# ---------------------------------------------------------------------
# Filename helpers
# ---------------------------------------------------------------------


def build_filename_from_label(text: str, max_len: int) -> str:
    """
    Turn raw label text (text or background) into a short, filename-friendly
    base name:

    - normalize whitespace
    - lowercase
    - keep only letters, digits and spaces
    - collapse spaces
    - join words with underscores
    - truncate to max_len
    """
    text = text.replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    text = text.strip().lower()

    text = re.sub(r"[^a-z0-9\s]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return "image"

    words = text.split()
    basename = ""
    for w in words:
        candidate = w if not basename else f"{basename}_{w}"
        if len(candidate) > max_len:
            break
        basename = candidate

    if not basename:
        basename = words[0][:max_len]

    return basename


def make_windows_safe_basename(name: str) -> str:
    """
    Remove characters not allowed in Windows filenames and tidy up.
    """
    # Disallowed characters: < > : " / \ | ? * and control chars
    name = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", name)
    name = name.strip(" .")  # no trailing spaces or dots
    return name or "image"


def clamp_basename_for_path(
    dir_path: Path,
    basename: str,
    ext: str,
    max_basename_chars: int,
    max_path_len: int,
) -> str:
    """
    Ensure that the full path length is within max_path_len by shortening the
    basename if needed.
    """
    basename = basename[:max_basename_chars]
    full = dir_path / f"{basename}{ext}"
    if len(str(full)) <= max_path_len:
        return basename

    # shorten further
    allowed = max(8, max_path_len - len(str(dir_path)) - len(ext) - 1)
    return basename[:allowed]


def unique_name_in_dir(
    dir_path: Path,
    basename: str,
    ext: str,
    max_path_len: int,
) -> Path:
    """
    Ensure the candidate name is unique within dir_path. If needed, append
    _1, _2, etc., while respecting max_path_len.
    """
    candidate = dir_path / f"{basename}{ext}"
    if not candidate.exists() and len(str(candidate)) <= max_path_len:
        return candidate

    counter = 1
    while True:
        suffix = f"_{counter}"
        base = basename
        full_str = str(dir_path / f"{base}{suffix}{ext}")
        if len(full_str) > max_path_len:
            overflow = len(full_str) - max_path_len
            base = base[:-max(overflow, 1)]
            full_str = str(dir_path / f"{base}{suffix}{ext}")
        candidate = Path(full_str)
        if not candidate.exists():
            return candidate
        counter += 1


# ---------------------------------------------------------------------
# Vision: single-call analysis -> (text, background)
# ---------------------------------------------------------------------


def analyze_image_with_vision(img_path: Path) -> Tuple[str, str]:
    """
    Single-call vision analysis.

    Returns:
        (text, background)

    - text: concatenated readable text in the image.
            "" if there is effectively no text.
    - background: short description of non-text visual content
                  (objects, people-as-categories, colors, layout),
                  ignoring written text entirely.
                  "" if nothing notable.

    If anything fails (no client / error), returns ("", "").
    """
    if _openai_client is None:
        return "", ""

    try:
        with img_path.open("rb") as f:
            img_bytes = f.read()

        b64 = base64.b64encode(img_bytes).decode("ascii")
        data_url = f"data:image/png;base64,{b64}"

        resp = _openai_client.chat.completions.create(
            model="gpt-4.1-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are analyzing an image to help rename the file.\n\n"
                        "You must return a single JSON object with exactly two "
                        'string fields:\n'
                        '  { \"text\": \"...\", \"background\": \"...\" }\n\n'
                        "\"text\":\n"
                        "- Concatenate all readable written text in the image into "
                        "a single string.\n"
                        "- Preserve the wording as much as possible.\n"
                        "- If there is no meaningful text, use an empty string.\n\n"
                        "\"background\":\n"
                        "- Describe ONLY the non-text visual content: objects, "
                        "animals, people as general categories (man, woman, person, "
                        "child, group of people), colors, shapes, layout, setting.\n"
                        "- Completely ignore written words when describing "
                        "background.\n"
                        "- DO NOT identify real individuals, celebrities, public "
                        "figures, or specific people.\n"
                        "- Do not guess or infer identity or sensitive attributes "
                        "(race, religion, disability, etc.).\n"
                        "- Return a short phrase of 3–10 words using only lowercase "
                        "letters, numbers, and spaces.\n\n"
                        "Output requirements:\n"
                        "- Respond with RAW JSON only.\n"
                        "- No markdown, no code fences, no explanation, no extra "
                        "text.\n"
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Analyze this image and return JSON with two fields: "
                                "\"text\" and \"background\", following the "
                                "instructions."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": data_url, "detail": "low"},
                        },
                    ],
                },
            ],
            max_tokens=200,
        )

        content = (resp.choices[0].message.content or "").strip()

        # Strip accidental code-fences if they appear
        if content.startswith("```"):
            content = re.sub(r"^```[a-zA-Z]*\s*", "", content)
            content = re.sub(r"\s*```$", "", content).strip()

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            print(
                f"[ERROR] Failed to parse JSON from vision response for {img_path}",
                file=sys.stderr,
            )
            return "", ""

        text = str(data.get("text", "") or "").strip()
        background = str(data.get("background", "") or "").strip()

        # Normalize background to simple words
        background = re.sub(r"[^a-zA-Z0-9 ]", " ", background)
        background = re.sub(r"\s+", " ", background).strip().lower()

        return text, background

    except Exception as e:
        print(f"[ERROR] analyze_image_with_vision failed for {img_path}: {e}", file=sys.stderr)
        return "", ""


# ---------------------------------------------------------------------
# Planning renames
# ---------------------------------------------------------------------


def plan_renames(root_dir: Path, settings: RenameSettings) -> List[RenameProposal]:
    """
    Walk root_dir, analyze images, and build a list of RenameProposal.

    Strategy:
    - Always use OpenAI vision (if initialized) to obtain:
        - 'text'       (all readable text)
        - 'background' (non-text visual description)
      If the client is unavailable, we keep filenames unchanged.
    - Long text → use text alone.
    - Short text → combine text + background:
        <text_slug>_text_on_<background_slug>
    - No text → background slug only.
    - If nothing usable → keep original name.
    """
    proposals: List[RenameProposal] = []

    LONG_TEXT_CHAR_THRESHOLD = 60  # chars after normalization

    for img_path in iter_image_files(root_dir, settings.recursive):
        print(f"[PLAN] Inspecting {img_path}")
        ext = img_path.suffix.lower()
        dir_path = img_path.parent

        combined_label = ""
        label_text = ""
        source = "none"

        if _openai_client is not None:
            text_raw, background_raw = analyze_image_with_vision(img_path)
        else:
            text_raw = ""
            background_raw = ""

        text_raw = text_raw.strip()
        background_raw = background_raw.strip()

        # Normalize text for length decisions
        text_norm = re.sub(r"\s+", " ", text_raw)
        text_norm = re.sub(r"[^a-zA-Z0-9 ]", " ", text_norm)
        text_norm = re.sub(r"\s+", " ", text_norm).strip()
        text_char_count = len(text_norm)

        has_text = bool(text_norm)
        has_background = bool(background_raw)

        # ---- Decide how to combine text & background ----
        if has_text:
            text_slug = build_filename_from_label(
                text_raw, settings.max_basename_chars
            )

            is_long_text = text_char_count >= max(20, LONG_TEXT_CHAR_THRESHOLD)

            if is_long_text or not has_background:
                # Long text or no meaningful background → text only
                combined_label = text_slug
                label_text = text_raw
                source = "text"
            else:
                # Short text + background
                bg_slug = build_filename_from_label(
                    background_raw, settings.max_basename_chars
                )
                combined_label = f"{text_slug}_text_on_{bg_slug}"
                label_text = f"{text_raw} || {background_raw}"
                source = "text+background"

        elif has_background:
            # No text, but we have a background/scene/object description
            bg_slug = build_filename_from_label(
                background_raw, settings.max_basename_chars
            )
            combined_label = bg_slug
            label_text = background_raw
            source = "background"

        else:
            combined_label = ""
            label_text = ""
            source = "none"

        # ---- Turn combined_label into a new filename, or keep old one ----
        if combined_label:
            safe_slug = make_windows_safe_basename(combined_label)
            if not safe_slug:
                safe_slug = "image"

            safe_slug = clamp_basename_for_path(
                dir_path,
                safe_slug,
                ext,
                max_basename_chars=settings.max_basename_chars,
                max_path_len=settings.max_path_len,
            )

            new_path = unique_name_in_dir(
                dir_path,
                safe_slug,
                ext,
                max_path_len=settings.max_path_len,
            )
            new_name = new_path.name
        else:
            new_path = img_path
            new_name = img_path.name

        proposals.append(
            RenameProposal(
                old_path=img_path,
                new_path=new_path,
                new_name=new_name,
                source=source,
                text=label_text,
            )
        )

    return proposals


# ---------------------------------------------------------------------
# Apply renames + logging for undo
# ---------------------------------------------------------------------


def _ensure_logs_dir(root_dir: Path) -> Path:
    logs_dir = root_dir / "logs"
    logs_dir.mkdir(exist_ok=True)
    return logs_dir


def _log_rename(log_path: Path, proposal: RenameProposal) -> None:
    record = {
        "timestamp": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "old_path": str(proposal.old_path),
        "new_path": str(proposal.new_path),
        "source": proposal.source,
        "text": proposal.text,
    }
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def apply_renames(
    root_dir: Path,
    proposals: List[RenameProposal],
    settings: RenameSettings,
) -> None:
    """
    Apply the proposed renames to disk.

    Successful renames are logged to logs/ocr_renamer_<timestamp>.jsonl.
    """
    logs_dir = _ensure_logs_dir(root_dir)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    log_path = logs_dir / f"ocr_renamer_{timestamp}.jsonl"

    for proposal in proposals:
        old_path = proposal.old_path
        new_path = proposal.new_path

        if old_path == new_path:
            continue

        print(f"[RENAME] {old_path.name} -> {new_path.name}")

        try:
            new_path.parent.mkdir(parents=True, exist_ok=True)
            old_path.rename(new_path)
            _log_rename(log_path, proposal)
        except Exception as e:
            print(f"[ERROR] Could not rename {old_path} -> {new_path}: {e}", file=sys.stderr)
