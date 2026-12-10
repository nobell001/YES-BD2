"""推剧情 choices the player sets on the 推剧情 page (YES-BD2 #119).

Leo 2026-12-10 「可以改 但要讓用戶選擇 且實測」:
- after a difficulty is cleared, the book of a cartridge with NPC探索 has
  two buttons: 「前往游戏卡珍藏集」 (the way the state always went: the shelf,
  then the cartridge marked 遊戲中) or 「继续进行」 (stay in the cartridge);
- once a cartridge's three difficulties are done: stop (as before) or go on
  with the next cartridge.  Leo 「推完後 自動選章節 但選到的章節如果已經通關低
  難度 就不要重打 直接用快速通關」: a difficulty already cleared there is not
  played again.

Kept in configs/main_story.json; both off by default (the old behaviour).
"""

from __future__ import annotations

import json
from pathlib import Path

from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[3]
SETTINGS_FILE = ROOT / "configs" / "main_story.json"
STAY_KEY = "book_stay"
NEXT_KEY = "next_cartridge"


def _read() -> dict:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _save(**values) -> None:
    from src.compat.safe_json import write_text_atomic

    saved = _read()
    saved.update(values)
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SETTINGS_FILE, json.dumps(saved))
    except OSError as exc:
        logger.warning(f"main story: setting not saved ({exc})")


def book_stay() -> bool:
    """Press 「继续进行」 on a two-button book instead of going to the shelf."""
    return bool(_read().get(STAY_KEY, False))


def set_book_stay(on: bool) -> None:
    _save(**{STAY_KEY: bool(on)})


def next_cartridge() -> bool:
    """Go on with the next cartridge once all three difficulties are done."""
    return bool(_read().get(NEXT_KEY, False))


def set_next_cartridge(on: bool) -> None:
    _save(**{NEXT_KEY: bool(on)})
