"""What the English word table still leaves in English, page by page.

    python tools/i18n/en_gaps.py FOLDER [page ...] [--all]

FOLDER holds the pages saved on the PC with ``tools/bd2dev.py page`` (one
JSON per page, raw OCR lines in 1920x1080 reference pixels).  Every line goes
through src/utils/game_text_en exactly as a running task's reads do; the ones
that still hold English letters are listed, so each is either added to
tools/i18n/en_client_ui.json or known to be text no task looks for.
``--all`` also prints the lines that became 简中.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from src.utils import game_text_en  # noqa: E402


def read_page(path: Path) -> list[SimpleNamespace]:
    data = json.loads(path.read_text(encoding="utf-8"))
    boxes = []
    for line in data["lines"]:
        x, y, width, height = line["box"]
        boxes.append(
            SimpleNamespace(name=line["text"], x=x, y=y, width=width, height=height, confidence=line["score"])
        )
    game_text_en.fix_boxes(boxes)
    return boxes


def main(argv: list[str]) -> int:
    show_all = "--all" in argv
    names = [arg for arg in argv if not arg.startswith("--")]
    if not names:
        raise SystemExit(__doc__)
    folder, wanted = Path(names[0]), set(names[1:])
    left = 0
    for path in sorted(folder.glob("*.json")):
        if wanted and path.stem not in wanted:
            continue
        print(f"== {path.stem}")
        for box in read_page(path):
            unread = any(char.isascii() and char.isalpha() for char in box.name)
            left += unread
            if unread or show_all:
                arrow = "" if unread else f" -> {box.name}"
                print(f"  ({box.x},{box.y},{box.width},{box.height}) {box.game_raw}{arrow}" + (f"  [{box.name}]" if unread and box.name != box.game_raw else ""))
    print(f"{left} lines still hold English")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
