"""The run under way, as this tool built it, and how its fights went.

The board on screen shows figures without names, so a run can only be gone on
with when its pieces are known from here.  Saved before and after every move:
a run stopped half way (the player's 停止, a crash) is picked up again, and one
the player started by hand is told apart and left alone.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path

from src.compat.safe_json import read_text_retrying, write_text_atomic
from src.tasks.soul_wager.board import Board, Piece
from src.tasks.soul_wager.teams import season

RUN_FILE = Path("configs") / "soul_wager_run.json"
FIGHTS_FILE = Path("configs") / "soul_wager_fights.json"
FIGHTS_KEPT = 60
# Which boards the game showed as cleared, for the page: one small file a season.
BOARDS_FILE = Path("configs") / "soul_wager_boards.json"

# What every run of this season starts with.
START_COINS = season()["start"]["coins"]
START = tuple(
    Piece(uid, item_id, at=(x, y))
    for uid, (item_id, x, y) in enumerate(season()["start"]["pieces"], start=1)
)


@dataclass
class Run:
    board: int
    stage: int = 1
    coins: int = START_COINS
    pieces: tuple[Piece, ...] = START
    tries: int = 5  # left; the lobby and every result say it anew
    capped: frozenset[int] = field(default_factory=frozenset)  # items at the costume's cap
    refreshes: int = 0  # of this stage's shop
    # What the coins read as when the board is left and entered again, where
    # that is not ``coins``: the game keeps a sale and an upgrade, but shows
    # the coins from before them until the next move (live 2026-12-26).
    shown: int | None = None
    # The run once the move under way is done.  Stopped in the middle of it,
    # the board on screen says which of the two the game has.
    then: Run | None = None

    def add(self, piece: Piece) -> None:
        uid = max(one.uid for one in self.pieces) + 1
        self.pieces = (*self.pieces, replace(piece, uid=uid))

    def remove(self, uid: int) -> None:
        self.pieces = tuple(one for one in self.pieces if one.uid != uid)

    def set_level(self, uid: int, level: int) -> None:
        self.pieces = tuple(
            replace(one, level=level) if one.uid == uid else one for one in self.pieces
        )

    def units(self) -> str:
        return "、".join(
            one.item.name + (f"+{one.level}" if one.level else "")
            for one in self.pieces
            if one.item.is_unit
        )


def save(run: Run) -> None:
    RUN_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(run)
    for one in (data, data["then"] or {}):
        # Found out again with one press: the costume may have been raised since.
        one.pop("capped", None)
    write_text_atomic(RUN_FILE, json.dumps(data, ensure_ascii=False))


def _read(data: dict) -> Run:
    pieces = tuple(
        Piece(**{**one, "at": None if one["at"] is None else tuple(one["at"])})
        for one in data["pieces"]
    )
    Board(pieces)  # raises when it is not a possible board
    return Run(
        board=int(data["board"]),
        stage=int(data["stage"]),
        coins=int(data["coins"]),
        pieces=pieces,
        tries=int(data.get("tries", 5)),
        refreshes=int(data.get("refreshes", 0)),
        shown=None if data.get("shown") is None else int(data["shown"]),
        then=_read(data["then"]) if data.get("then") else None,
    )


def load() -> Run | None:
    try:
        return _read(json.loads(read_text_retrying(RUN_FILE)))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def forget() -> None:
    RUN_FILE.unlink(missing_ok=True)


def boards_cleared() -> dict[int, bool]:
    """Board -> cleared, as the game last showed it this season; unseen boards are left out."""
    try:
        data = json.loads(read_text_retrying(BOARDS_FILE))
        if data["season"] != season()["season"]:
            return {}
        return {int(board): bool(done) for board, done in data["boards"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def note_board(board: int, cleared: bool) -> None:
    known = boards_cleared()
    if known.get(board) is cleared:
        return
    known[board] = cleared
    BOARDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {"season": season()["season"], "boards": {str(k): v for k, v in sorted(known.items())}}
    write_text_atomic(BOARDS_FILE, json.dumps(data, ensure_ascii=False))


def note_fight(run: Run, won: bool, tries: int) -> None:
    """Keep the last fights: what was fielded and how it ended."""
    try:
        fights = json.loads(read_text_retrying(FIGHTS_FILE))
        assert isinstance(fights, list)
    except (OSError, ValueError, AssertionError):
        fights = []
    fights.append(
        {
            "time": datetime.now().isoformat(timespec="seconds"),
            "season": season()["season"],
            "board": run.board,
            "stage": run.stage,
            "won": won,
            "tries": tries,
            "units": run.units(),
        }
    )
    FIGHTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(FIGHTS_FILE, json.dumps(fights[-FIGHTS_KEPT:], ensure_ascii=False, indent=1))
