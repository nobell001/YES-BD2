"""A long label read with its last character cut still counts (问题摘要 2026-10-27);
the open 卡带选择页 counts with one of its six names unread (2K 2026-12-24)."""

import unittest
from types import SimpleNamespace

from src.tasks.PVPTask import PVPTask
from src.tasks.SquareGoddessTask import SquareGoddessTask
from src.tasks.map_trade.navigator import QUICK_SWITCH_PAGE_KEYWORDS, Navigator
from src.utils.ocr_utils import keyword_read

# The 每周跑图 summary: the quick bar was open (on the frame too), yet the
# check timed out on this read and the run stopped after Q_sp13.
PLAYER_READ = (
    "最近 店长游戏卡 剧情游戏卡 角色游戏卡 战斗玩法游戏卡带 生活玩法游戏卡带 "
    "活动游戏 查看战场奖励 123 2 5 5 国 国 国"
)


class KeywordReadTest(unittest.TestCase):
    def test_cut_last_character(self):
        self.assertTrue(keyword_read("活动游戏卡", "活动游戏查看战场奖励"))
        self.assertTrue(keyword_read("活动游戏卡", "活动游戏卡"))

    def test_short_or_other_words_do_not(self):
        self.assertFalse(keyword_read("最近", "最"))
        self.assertFalse(keyword_read("活动游戏卡", "活动"))
        self.assertFalse(keyword_read("剧情游戏卡", "角色游戏卡"))

    def test_the_open_quick_bar_is_confirmed(self):
        navigator = Navigator.__new__(Navigator)
        navigator.task = SimpleNamespace(info_set=lambda *_args: None)
        navigator.vision = SimpleNamespace(
            simplify=lambda text: text, ocr_text=lambda frame, name, **_kwargs: PLAYER_READ
        )
        matched, _text = navigator._ocr_keywords_in_frame(
            None, QUICK_SWITCH_PAGE_KEYWORDS, "卡带选择页"
        )
        self.assertTrue(matched)


# The open page as every name but one reads (2K 繁中 2026-12-24: 「最近」, 14
# looks in a row; the run went home and started over, 45 s).
ALL_NAMES = (
    "最近 每周奖励 店长游戏卡带 剧情游戏卡带 角色游戏卡带 战斗玩法游戏卡带 生活玩法游戏卡带 1 2 3"
)
ONE_UNREAD = [ALL_NAMES.replace(name, "") for name in (
    "最近", "店长游戏卡带", "剧情游戏卡带", "角色游戏卡带", "战斗玩法游戏卡带", "生活玩法游戏卡带"
)]
# The 珍藏集 page and the trade shop's price list: the most any other page of
# tests/fixtures/pages.json shows of the six names.
OTHER_PAGES = ("游戏卡珍藏集 战斗玩法游戏卡带 生活玩法游戏卡带", "剧情游戏卡1 剧情游戏卡2 角色游戏卡13")


def _map_task_read(text):
    navigator = Navigator.__new__(Navigator)
    navigator.task = SimpleNamespace(info_set=lambda *_args: None)
    navigator.vision = SimpleNamespace(simplify=lambda t: t, ocr_text=lambda *_a, **_k: text)
    return navigator._quick_switch_page_in(None)


def _map_tab_read(text):
    navigator = Navigator.__new__(Navigator)
    navigator.task = SimpleNamespace(info_set=lambda *_args: None)
    navigator.vision = SimpleNamespace(simplify=lambda t: t, ocr_text=lambda *_a, **_k: text)
    navigator._tab_lit_ratio = lambda *_a: 0.0
    return navigator._story_category_read(None, "story")[1]


def _task_read(task_class, text):
    task = object.__new__(task_class)
    task.config = {"卡带选择页确认等待秒数": 0.0}
    task.info_set = task.log_info = task.sleep = lambda *_a, **_k: None
    task.capture_frame = lambda: None
    task._ocr_text = lambda *_a, **_k: text
    return task._wait_for_quick_switch_page()


CHECKS = {
    "跑图、跑商": _map_task_read,
    "跑图、跑商点类别": _map_tab_read,
    "镜中之战": lambda text: _task_read(PVPTask, text),
    "广场女神像": lambda text: _task_read(SquareGoddessTask, text),
}


class OneNameUnreadTest(unittest.TestCase):
    def test_the_open_page_counts_with_any_one_name_unread(self):
        for who, check in CHECKS.items():
            for text in (ALL_NAMES, *ONE_UNREAD):
                with self.subTest(who=who, text=text):
                    self.assertTrue(check(text))

    def test_other_pages_do_not(self):
        for who, check in CHECKS.items():
            for text in OTHER_PAGES:
                with self.subTest(who=who, text=text):
                    self.assertFalse(check(text))


if __name__ == "__main__":
    unittest.main()
