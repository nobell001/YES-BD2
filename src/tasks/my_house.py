"""Open 我的小屋 from 主页 once and come back.

The 日常 stopped going there on 2026-12-03 (the game dropped the daily mission
「参观我的小屋」), but an event can still ask for one visit a day (YES-BD2 #203:
two 拼图用触控笔 missed every day).  Leo 2026-12-29 「那就把進小屋加進日常裡面」:
the 公会签到 item goes in once a day; 领取活动奖励 goes only when an event task
still asks for it.  2K 繁中 12-29: in and out in 9.5 s, counted at once.
"""

from __future__ import annotations

from src.tasks.BaseBD2Task import stuck_reason
from src.utils.frozen_screen import FrozenScreen, ItemTooLong

HOUSE_NAME = "我的小屋"
HOUSE_ENTRY_POINT = (165, 160)  # 主页 left column, first icon (1920x1080)
HOUSE_TITLE_KEYWORDS = (HOUSE_NAME,)


def visit(task) -> tuple[bool, bool]:
    """(the page opened, back on 主页).  ``task`` has the claim-page helpers.

    A visit is never worth a failed run, so a stuck screen ends the visit
    only; the item's own time limit still ends the item."""
    opened = False
    try:
        opened = task._open_page_from_home(HOUSE_NAME, HOUSE_ENTRY_POINT, HOUSE_TITLE_KEYWORDS)
        if opened:
            task.log_info("我的小屋：已经进去了，回主页。")
            task._sleep_after_recognition()
            return True, bool(task._leave_to_home(HOUSE_NAME, HOUSE_TITLE_KEYWORDS))
    except ItemTooLong:
        raise
    except FrozenScreen as exc:
        task.log_info(f"我的小屋：{stuck_reason(task, exc)}。")
    if not opened:
        task.log_warning("我的小屋：没打开，后面的照常做。")
    return opened, False
