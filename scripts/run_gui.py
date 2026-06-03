from __future__ import annotations

import sys
from pathlib import Path

# Add the src/ directory to sys.path so we can import ocr_vision_renamer
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ocr_vision_renamer.gui_tk import launch_gui


if __name__ == "__main__":
    launch_gui()
