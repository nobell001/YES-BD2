"""自动搓粉: what to craft, what it costs and how far it got (YES-BD2 #166).

Leo 2026-12-22: 「讓用戶選擇要做哪個n武器 數量 +數 做幾件」「也可以多選」
「要記錄好搓粉進度」.  No game or Qt code here: the task
(src/tasks/PowderTask.py) and the page share it.

The numbers are BD2DB's 粉末 calculator (browndust2-db.souseha.com, read
2026-12-22); one +5 佣兵剑 crafted live 2026-09-26 agrees: 135 gold, 3 crafting
stones, 3 of each ore, 精炼粉末×8.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from time import time

from src.compat.safe_json import read_text_retrying, write_text_atomic
from src.utils import accounts
from src.utils.ocr_utils import normalize_ocr_text

ICON_DIR = Path(__file__).resolve().parents[2] / "assets" / "ui" / "n_gear"
PROGRESS_FILE = Path("configs") / "powder_progress.json"

MIN_LEVEL, MAX_LEVEL, DEFAULT_LEVEL = 1, 9, 5
MIN_COUNT, MAX_COUNT, DEFAULT_COUNT = 1, 99_999, 1_000

# Average gold for one N item to reach +0 … +9, and the powder it gives.
GOLD = (0, 15, 35, 60, 93, 135, 203, 290, 402, 608)
POWDER = (3, 4, 5, 6, 7, 8, 9, 10, 11, 12)


@dataclass(frozen=True)
class Gear:
    id: str
    name: str  # 简中 client; 繁中 names become these in src/utils/game_text.py
    needs: tuple[int, int, int]  # ore, ore, 天赋神药 for one
    also: tuple[str, ...] = ()  # other names the game shows for it

    @property
    def icon(self) -> Path:
        return ICON_DIR / f"{self.id}.png"


GEARS = (
    Gear("sword", "佣兵剑", (3, 3, 3)),
    Gear("staff", "佣兵手杖", (3, 3, 3)),
    Gear("armor", "佣兵盔甲", (3, 3, 3)),
    Gear("robe", "佣兵长袍", (3, 3, 3)),
    # 繁中 calls it 傭兵頭盔 (2K clone, 2026-12-22).
    Gear("hat", "佣兵帽", (4, 4, 5), ("佣兵头盔",)),
    Gear("circlet", "佣兵环饰", (4, 4, 5)),
    Gear("ring", "佣兵戒指", (4, 4, 5)),
    Gear("necklace", "佣兵项链", (4, 4, 5)),
    Gear("gloves", "佣兵手套", (4, 4, 5)),
    Gear("bracelet", "佣兵手环", (4, 4, 5)),
)
BY_ID = {gear.id: gear for gear in GEARS}


# ---------------------------------------------------------------- the plan


@dataclass(frozen=True)
class Order:
    gear: Gear
    level: int
    count: int


def _whole(value, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def level_of(row) -> int:
    row = row if isinstance(row, dict) else {}
    return _whole(row.get("level"), MIN_LEVEL, MAX_LEVEL, DEFAULT_LEVEL)


def count_of(row) -> int:
    row = row if isinstance(row, dict) else {}
    return _whole(row.get("count"), MIN_COUNT, MAX_COUNT, DEFAULT_COUNT)


def orders(plan) -> list[Order]:
    """The ticked rows of the saved plan, in the page's order."""
    plan = plan if isinstance(plan, dict) else {}
    chosen = []
    for gear in GEARS:
        row = plan.get(gear.id)
        if isinstance(row, dict) and row.get("on"):
            chosen.append(Order(gear, level_of(row), count_of(row)))
    return chosen


def cost(rows, progress: "Progress | None" = None) -> dict:
    """What the whole list gives and takes (medicine = 天赋神药); with
    ``progress``, what this round gave and took so far."""
    gold = medicine = powder = 0
    for order in rows:
        pieces = order.count if progress is None else progress.made(order.gear.id)
        gold += GOLD[order.level] * pieces
        medicine += order.gear.needs[2] * pieces
        powder += POWDER[order.level] * pieces if progress is None else progress.row(order.gear.id)["powder"]
    return {"gold": gold, "medicine": medicine, "powder": powder}


# ---------------------------------------------------------------- reading the game

_CJK = "一-鿿"


def gear_named(text: str) -> Gear | None:
    """The recipe whose name this title is, or None when it is not certain.

    佣兵手套 / 佣兵手环 / 佣兵手杖 differ by one character, so one misread
    character counts only when a single name is that close.
    """
    name = "".join(re.findall(f"[{_CJK}]", normalize_ocr_text(text)))
    if not name:
        return None
    for gear in GEARS:
        if name in (gear.name, *gear.also):
            return gear
    close = [gear for gear in GEARS if any(_one_off(name, known) for known in (gear.name, *gear.also))]
    return close[0] if len(close) == 1 else None


def _one_off(text: str, name: str) -> bool:
    """One character read wrong, missing or added.  头盔 is not one off 盔甲:
    the same character in another place is another name."""
    if len(text) == len(name):
        return sum(a != b for a, b in zip(text, name)) == 1
    short, long = sorted((text, name), key=len)
    return len(long) - len(short) == 1 and any(
        long[:place] + long[place + 1 :] == short for place in range(len(long))
    )


POWDER_PATTERN = re.compile(r"(?:精炼粉末|强化粉末|分解结果)[^\d]{0,3}(\d[\d,.]*)")


def powder_read(text: str) -> int | None:
    """「分解结果 15,200」 in the result dialog."""
    match = POWDER_PATTERN.search(normalize_ocr_text(text))
    return int(re.sub(r"\D", "", match.group(1))) if match else None


# 不是次数：素材的「拥有/需要」，需要对不上配方就整组不用
STOCK_PATTERN = re.compile(r"(\d[\d,.]*)\s*/\s*(\d{1,3})(?!\d)")


def stock_read(text: str) -> tuple[tuple[int, int], ...]:
    """Every 「拥有/需要」 pair of the recipe page, left to right."""
    pairs = []
    for have, need in STOCK_PATTERN.findall(str(text).replace("／", "/")):
        have = re.sub(r"\D", "", have)
        if have and int(need) > 0:
            pairs.append((int(have), int(need)))
    return tuple(pairs)


def amount_read(text: str) -> int | None:
    """「292,067」 of the top right corner; None when anything else is there."""
    match = re.fullmatch(r"\D{0,2}(\d{1,3}(?:[,.]\d{3})+|\d+)", "".join(str(text).split()))
    return int(re.sub(r"\D", "", match.group(1))) if match else None


def craftable(stock) -> int | None:
    """How many the owned materials are enough for; None when not read."""
    return min((have // need for have, need in stock), default=None)


# ---------------------------------------------------------------- progress

NOT_MADE, MADE, UNSURE = "没做", "做了", "不确定"


def was_made(before, after, count: int) -> str:
    """Was a batch cut off by an interruption crafted?  From the materials
    owned just before the press and now, on the same recipe page."""
    before, after = tuple(map(tuple, before or ())), tuple(map(tuple, after or ()))
    if not before or len(before) != len(after):
        return UNSURE
    if [need for _have, need in before] != [need for _have, need in after]:
        return UNSURE
    if before == after:
        return NOT_MADE
    spent = [old[0] - new[0] for old, new in zip(before, after)]
    if all(used == need * count for used, (_have, need) in zip(spent, before)):
        return MADE
    return UNSURE


def _as_asked(rows) -> list:
    return [[order.gear.id, order.level, order.count] for order in rows]


@dataclass
class Progress:
    """Pieces made per recipe in this round, and the batch now being pressed.

    A round begins with every press of 「开始」 on the page (``begin``; Leo
    2026-12-27 「就每次搓粉 數據重製就好了」).  The task started again by the
    tool itself within that round goes on from here.

    ``pending`` is written before 「强化」 is pressed and cleared once the
    result is counted: if the tool, the game or the PC stops in between, the
    task run again in that round knows a batch may have been made and never
    makes it twice.
    """

    done: dict = field(default_factory=dict)  # id -> {made, dismantled, powder}
    pending: dict | None = None  # {id, level, count, stock}
    cells: dict = field(default_factory=dict)  # id -> place in the N section
    asked: list = field(default_factory=list)  # this round's [id, level, count]
    updated: float = 0.0

    def begin(self, rows) -> None:
        """A new round for these orders: everything counted from 0."""
        self.done, self.pending, self.asked = {}, None, _as_asked(rows)

    def is_for(self, rows) -> bool:
        """Are these numbers what came of this very list?"""
        return bool(self.asked) and self.asked == _as_asked(rows)

    def row(self, gear_id: str) -> dict:
        row = self.done.get(gear_id)
        row = row if isinstance(row, dict) else {}
        return {key: _whole(row.get(key), 0, 10**9, 0) for key in ("made", "dismantled", "powder")}

    def made(self, gear_id: str) -> int:
        return self.row(gear_id)["made"]

    def left(self, order: Order) -> int:
        return max(0, order.count - self.made(order.gear.id))

    def add(self, gear_id: str, made: int, dismantled: int, powder: int) -> None:
        row = self.row(gear_id)
        self.done[gear_id] = {
            "made": row["made"] + made,
            "dismantled": row["dismantled"] + dismantled,
            "powder": row["powder"] + powder,
        }
        self.pending = None


def progress_path() -> Path:
    return Path(accounts.scoped(PROGRESS_FILE))


def load_progress(path: Path | None = None) -> Progress:
    path = path or progress_path()
    try:
        raw = json.loads(read_text_retrying(path))
    except (OSError, ValueError):
        return Progress()
    if not isinstance(raw, dict):
        return Progress()
    pending = raw.get("pending")
    done = raw.get("done")
    cells = raw.get("cells")
    asked = raw.get("asked")
    return Progress(
        done={key: row for key, row in done.items() if key in BY_ID} if isinstance(done, dict) else {},
        pending=pending if isinstance(pending, dict) and pending.get("id") in BY_ID else None,
        cells=(
            {key: place for key, place in cells.items() if key in BY_ID and isinstance(place, int)}
            if isinstance(cells, dict)
            else {}
        ),
        asked=asked if isinstance(asked, list) else [],
        updated=float(raw.get("updated") or 0.0),
    )


def save_progress(progress: Progress, path: Path | None = None) -> None:
    path = path or progress_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    progress.updated = time()
    payload = {
        "done": progress.done,
        "pending": progress.pending,
        "cells": progress.cells,
        "asked": progress.asked,
        "updated": progress.updated,
    }
    write_text_atomic(path, json.dumps(payload, ensure_ascii=False, indent=1))
