"""Failures the PLAYER can fix: say what is wrong and what to do, in their words.

Leo 2026-12-21 (YES-BD2 #168, after #159 and #162): 「我之前就說要讓用戶看摘要
知道問題在哪裡」「不知道為什麼你一直沒辦法做到」.  A player whose skill bar
was empty read 「料理：三个技能组中都未稳定识别到制作料理技能」 -- a line
that sounds like the tool failing, and says nothing about what to do.

Every failure whose cause is the player's own game setup (a skill not on the
quick bar, a whole empty bar, a spot or stage not unlocked, the story not
cleared, no 席比雅, the bag full, ...) goes through ``say`` here:

* the line starts with ``PREFIX``, so the 问题摘要 puts it first, above
  everything the tool logged after it (``problem_image.last_line``);
* it reads 「<what is wrong>。<what to do>」 in plain words, no scores or
  internal names;
* the same text sits in the run's 「需要你处理」 info row, so a player who
  never files an issue sees it in the tool too.

tests/test_player_fix_1221.py scans src for lines that tell the player to do
something in the game and fails when one does not go through here, so a new
feature cannot forget it.
"""

from __future__ import annotations

PREFIX = "【需要你处理】"
INFO_KEY = "需要你处理"


def text(what: str, todo: str) -> str:
    """「【需要你处理】<what>。<todo>」: what is wrong, then what to do."""
    what = what.strip().rstrip("。.")
    todo = todo.strip()
    if todo and not todo.endswith(("。", "！", "？", "）")):
        todo += "。"
    return f"{PREFIX}{what}。{todo}"


def say(task, what: str, todo: str, *, no_redo: bool = False, frame=None) -> str:
    """Log it as a warning (the 问题摘要 picks it first) and show it in the
    run's info.  ``no_redo``: going home and doing it again meets the same
    setup, so the run's redo from 主页 is not made and this line is its
    reason.  ``frame``: the picture to keep with it, when it is not the last
    watched one.  Returns the line, for a caller that also returns it."""
    from src.tasks import problem_report

    line = text(what, todo)
    task.log_warning(line)
    problem_report.keep_skip_frame(line, frame, own=True)
    info_set = getattr(task, "info_set", None)
    if callable(info_set):
        info_set(INFO_KEY, strip(line))
    if no_redo:
        no_redo_call = getattr(task, "no_redo", None)
        if callable(no_redo_call):
            no_redo_call(strip(line))
    return line


def mark(line: str) -> str:
    """An existing whole message that already says the cause and what to do
    (「商店里的商品全是灰星…请在游戏里…」), marked as the player's part.
    Marking twice changes nothing."""
    line = str(line or "")
    return line if PREFIX in line else f"{PREFIX}{line}"


def is_fix(line: str) -> bool:
    """A marked line, also one a task put its own name in front of
    (「买：【需要你处理】…」)."""
    return PREFIX in str(line or "")


def strip(line: str) -> str:
    """The line as the player reads it (no marker)."""
    return str(line or "").replace(PREFIX, "", 1)
