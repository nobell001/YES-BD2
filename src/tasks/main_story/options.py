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


# Player via Leo 2026-12-16: the battle team keeps turning into the C panel's
# first five; Leo 「預設隊伍最好讓用戶在 YES-BD2 的界面就可以先設定好」.  On:
# each battle's TURN 1 gets this preset back (src/tasks/main_story/preset.py);
# the name as the game shows it, empty = the list's first preset.
PRESET_ON_KEY = "battle_preset_on"
PRESET_NAME_KEY = "battle_preset_name"
PRESET_NAME_MAX = 20


def battle_preset_on() -> bool:
    return bool(_read().get(PRESET_ON_KEY, False))


def set_battle_preset_on(on: bool) -> None:
    _save(**{PRESET_ON_KEY: bool(on)})


def battle_preset_name() -> str:
    value = _read().get(PRESET_NAME_KEY, "")
    return str(value).strip()[:PRESET_NAME_MAX] if isinstance(value, str) else ""


def set_battle_preset_name(name: str) -> None:
    _save(**{PRESET_NAME_KEY: str(name or "").strip()[:PRESET_NAME_MAX]})


PRESET_ICON_KEY = "battle_preset_icon"
PRESET_COLOR_KEY = "battle_preset_color"


def battle_preset_icon() -> tuple[int, str]:
    """The picture in front of the preset's name (preset_icons): (1-21 or 0
    = not looked at, colour name or "" = any colour)."""
    from src.tasks.main_story import preset_icons

    data = _read()
    icon = preset_icons.valid_icon(data.get(PRESET_ICON_KEY, 0))
    return icon, preset_icons.valid_color(data.get(PRESET_COLOR_KEY, "")) if icon else ""


def set_battle_preset_icon(icon: int, color: str = "") -> None:
    from src.tasks.main_story import preset_icons

    icon = preset_icons.valid_icon(icon)
    _save(
        **{
            PRESET_ICON_KEY: icon,
            PRESET_COLOR_KEY: preset_icons.valid_color(color) if icon else "",
        }
    )
