"""Player-setup failures say the cause and what to do, first in the 问题摘要.

YES-BD2 #168 (2026-12-21, v0.5.65 简中 1920x1080 clone): the player's skill
bar in 梦幻广场 was empty in all three groups (frame-proven), and the 问题摘要
said only 「料理：三个技能组中都未稳定识别到制作料理技能」.  Leo: 「我之前就說
要讓用戶看摘要知道問題在哪裡」「不知道為什麼你一直沒辦法做到」.

* an empty bar (all five slots a bare 「+」) is recognised on the player's
  frames (#168 梦幻广场, #159 海岸沙滩) and on no other fixture frame;
* 料理 and 跑图采集 then say 【需要你处理】 + what to do, and 料理 does not
  go home to meet the same empty bar again;
* the 问题摘要 puts a 【需要你处理】 line right under its title;
* a source scan: every line that tells the player to change their game
  (「请在游戏里…」「请先通关…」「请把…放到…」) goes through player_fix, or
  is listed below with why not -- a new feature cannot forget it.
"""

from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2

from src.tasks.map_trade import skill_bar_empty
from src.tasks.map_trade.action_icons import ABSORB_ICON, ActionIconDetection, ActionIconState
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import SKILL_GROUP_RELATIVE_POINTS
from src.tasks.map_trade.models import MatchResult, NavigationResult
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_cooking import COOKING_SKILL_GROUP_POINTS
from src.utils import player_fix

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SQUARE_168 = FIXTURES / "map_trade" / "skill_bar" / "empty_bar_square_issue168_1080.jpg"
BEACH_159 = FIXTURES / "map_trade" / "skill_bar" / "empty_bar_beach_issue159_1080.jpg"
EMPTY_BAR_FRAMES = {SQUARE_168.name, BEACH_159.name}

# A line telling the player to change something in their game or settings.
REMEDY = re.compile(
    r"请(先|再)?(在游戏里|在游戏中|到游戏|到「设置|至设置|去设置|把|通关|手动|让角色|放到|拿到|解锁|升星|收藏|腾出|卖掉)"
)

# Lines that match REMEDY but are not the player's game setup: what the tool
# or the PC needs, a step the player takes at that moment, or a per-card
# reason whose run note is marked.  (file, words in the line): why.
ALLOWED = {
    ("src/compat/dependency_guard.py", "请把 logs 文件夹"): "the tool's own install failed: send logs",
    ("src/compat/dependency_guard.py", "请把启动器日志发给作者"): "the tool's own install failed: send logs",
    ("src/compat/starter_guard.py", "请手动完成该向导"): "official Starter's install wizard, shown on its own dialog",
    ("src/compat/starter_guard.py", "请把问题摘要发给我们"): "official Starter error dialog text",
    ("src/tasks/map_trade/navigator_sandbox.py", "请先在游戏里走到那张图开启传送阵"): (
        "per-card reason; the run's note (collector._circles_not_open_note) is marked"
    ),
    ("src/tasks/recovery.py", "同意后请手动登录"): "game asks for a login now: a step at that moment, not setup",
    ("src/tasks/recovery.py", "请手动登录"): "game back at its title: a login now, not setup",
    ("src/utils/report_github.py", "请把刚保存的"): "GitHub issue body: how to attach the picture",
    ("src/tasks/trigger/AutoLoginTask.py", "请把游戏切到主页再按开始"): (
        "the game sat on a page the tool could not name: a step at that moment, not setup"
    ),
    ("src/utils/sign_in_page.py", "请在游戏里自己登录"): "the game asks for its account: a login now, not setup",
    ("src/tasks/trigger/AutoLoginTask.py", "请在游戏里自己登录账号"): "the same page, after 10 minutes",
}

SCANNED = ("src/tasks", "src/utils", "src/compat")
FIX_CALLS = {"say", "text", "mark"}


def _inside_fix_call(node, parents) -> bool:
    while node in parents:
        node = parents[node]
        if isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr in FIX_CALLS
                and isinstance(func.value, ast.Name)
                and func.value.id == "player_fix"
            ):
                return True
    return False


def _unrouted_remedies():
    found = []
    for folder in SCANNED:
        for path in sorted((ROOT / folder).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if rel == "src/utils/player_fix.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                if isinstance(parents.get(node), ast.Expr):
                    continue  # a docstring
                if not REMEDY.search(node.value) or _inside_fix_call(node, parents):
                    continue
                if any(rel == file and words in node.value for file, words in ALLOWED):
                    continue
                found.append(f"{rel}:{node.lineno}: {node.value[:60]}")
    return found


class RemedyLinesGoThroughPlayerFix(unittest.TestCase):
    def test_every_remedy_line_is_marked_or_listed(self):
        self.assertEqual(
            _unrouted_remedies(),
            [],
            "A line tells the player to change their game but is not marked: wrap it in "
            "player_fix.mark/say/text (it then leads the 问题摘要), or list it in ALLOWED with why.",
        )

    def test_allowed_entries_still_exist(self):
        for (file, words), _why in ALLOWED.items():
            with self.subTest(file=file, words=words):
                self.assertIn(words, (ROOT / file).read_text(encoding="utf-8"))


class PlayerFixText(unittest.TestCase):
    def test_text_mark_strip(self):
        line = player_fix.text("技能栏是空的", "请放好技能")
        self.assertEqual(line, "【需要你处理】技能栏是空的。请放好技能。")
        self.assertTrue(player_fix.is_fix("料理：" + line))
        self.assertEqual(player_fix.mark(line), line)
        self.assertEqual(player_fix.strip(line), "技能栏是空的。请放好技能。")
        self.assertFalse(player_fix.is_fix("料理：三个技能组中都未稳定识别到制作料理技能。"))

    def test_say_logs_shows_and_stops_redo(self):
        task = SimpleNamespace(warnings=[], info={}, redo=[])
        task.log_warning = task.warnings.append
        task.info_set = task.info.__setitem__
        task.no_redo = task.redo.append
        player_fix.say(task, "技能栏是空的", "请放好技能", no_redo=True)
        self.assertTrue(player_fix.is_fix(task.warnings[-1]))
        self.assertEqual(task.info[player_fix.INFO_KEY], "技能栏是空的。请放好技能。")
        self.assertEqual(task.redo, ["技能栏是空的。请放好技能。"])


class EmptyBarFrames(unittest.TestCase):
    def test_player_frames_read_as_empty(self):
        for path in (SQUARE_168, BEACH_159):
            with self.subTest(path.name):
                self.assertTrue(skill_bar_empty.bar_empty(cv2.imread(str(path))))

    def test_no_other_full_frame_reads_as_empty(self):
        """Every 16:9 full-frame fixture (skill bars with icons, PVP stages
        with their own slots, menus, pages): never an empty bar."""
        wrong = []
        for path in sorted(FIXTURES.rglob("*")):
            if path.suffix.lower() not in {".png", ".jpg", ".jpeg"} or path.name in EMPTY_BAR_FRAMES:
                continue
            frame = cv2.imread(str(path))
            if frame is None or frame.ndim != 3:
                continue
            height, width = frame.shape[:2]
            if width < 1280 or abs(width / height - 16 / 9) > 0.01:
                continue
            if skill_bar_empty.bar_empty(frame):
                wrong.append(f"{path.relative_to(FIXTURES)} {skill_bar_empty.slot_scores(frame)}")
        self.assertEqual(wrong, [])

    def test_resized_2k_frame_still_reads(self):
        frame = cv2.resize(cv2.imread(str(SQUARE_168)), (2560, 1440), interpolation=cv2.INTER_LINEAR)
        self.assertTrue(skill_bar_empty.bar_empty(frame))

    def test_fixtures_are_listed_as_field_pages(self):
        pages = json.loads((FIXTURES / "pages.json").read_text(encoding="utf-8"))["pages"]
        for name in EMPTY_BAR_FRAMES:
            with self.subTest(name):
                self.assertIn(pages.get(f"map_trade/skill_bar/{name}"), {"field", "merchant_field"})



class _Game:
    """Shows one frame whatever is pressed (the player's bar stays as it is)."""

    def __init__(self, frame):
        self.frame = frame
        self.clicks = []
        self.logs = []
        self.info = {}
        self.redo = []

    def capture(self):
        return self.frame

    def operate_click(self, x, y, after_sleep=0.0):
        self.clicks.append((x, y))

    def sleep(self, _seconds):
        pass

    def log_info(self, message, **_kwargs):
        self.logs.append(("info", message))

    def log_warning(self, message, **_kwargs):
        self.logs.append(("warning", message))

    def info_set(self, key, value):
        self.info[key] = value

    def no_redo(self, why):
        self.redo.append(why)

    def fixes(self):
        return [text for level, text in self.logs if level == "warning" and player_fix.is_fix(text)]


def _cooking(frame):
    game = _Game(frame)
    trader = object.__new__(Trader)
    trader.task = game
    trader._status = lambda *_a: None
    trader.vision = SimpleNamespace(capture=game.capture, click_stable_template=lambda *_a, **_k: False)
    trader.navigator = SimpleNamespace(
        go_to_trade_merchant=lambda: NavigationResult(True, None, ""),
        wait_for_q_sp6_sandbox=lambda _timeout: True,
    )
    trader._group_switched = False
    return game, trader


class CookingSaysTheBarIsEmpty(unittest.TestCase):
    def test_issue_168_empty_bar_in_every_group(self):
        game, trader = _cooking(cv2.imread(str(SQUARE_168)))
        with patch(
            "src.tasks.map_trade.trader_cooking.selected_skill_group", side_effect=[1, 2, 3]
        ):  # one picture stands for all three groups
            self.assertFalse(trader._enter_cooking_list())
        self.assertEqual(list(COOKING_SKILL_GROUP_POINTS), game.clicks)
        fixes = game.fixes()
        self.assertEqual(1, len(fixes))
        self.assertIn("技能栏三组都是空的", fixes[0])
        self.assertIn("把「制作料理」放到技能栏", fixes[0])
        self.assertIn("制作料理", game.info[player_fix.INFO_KEY])
        # Home and back meets the same empty bar: no redo.
        self.assertEqual([player_fix.strip(fixes[0])], game.redo)
        # The author's line is still there.
        self.assertIn(("warning", "料理：三个技能组中都未稳定识别到制作料理技能。"), game.logs)

    def test_a_bar_with_skills_but_no_cooking(self):
        frame = cv2.imread(str(FIXTURES / "map_trade" / "skill_bar" / "summon_in_search_slot_issue165_1080.jpg"))
        game, trader = _cooking(frame)
        self.assertFalse(trader._enter_cooking_list())
        fixes = game.fixes()
        self.assertEqual(1, len(fixes))
        self.assertIn("都没找到「制作料理」", fixes[0])
        self.assertIn("一键回报", fixes[0])
        self.assertEqual([], game.redo)  # may be a misread: the redo stays


def _collector(frame):
    game = _Game(frame)
    collector = object.__new__(Collector)
    collector.task = game
    collector.vision = SimpleNamespace(capture=game.capture)
    collector._status = lambda *_a: None
    collector._counts_prove_menu = lambda _icons: False
    absent = ActionIconDetection(ActionIconState.ABSENT, MatchResult(-1.0, (0, 0), (0, 0)))
    collector.action_icons = SimpleNamespace(detect=lambda _frame, _icon: absent)
    collector.skill_group_keeper = None
    return game, collector


class MapRunSaysTheBarIsEmpty(unittest.TestCase):
    def test_issue_168_absorb_in_no_group_of_an_empty_bar(self):
        game, collector = _collector(cv2.imread(str(SQUARE_168)))
        self.assertFalse(collector._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True))
        self.assertEqual(sorted(SKILL_GROUP_RELATIVE_POINTS.values()), sorted(game.clicks))
        fixes = game.fixes()
        self.assertEqual(1, len(fixes))
        self.assertIn("技能栏三组都是空的", fixes[0])
        self.assertIn("三个技能组都没有找到采集技能", game.logs[-2][1])

    def test_issue_159_no_group_pins_and_an_empty_bar(self):
        game, collector = _collector(cv2.imread(str(BEACH_159)))
        self.assertFalse(collector._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True))
        self.assertEqual([], game.clicks)
        fixes = game.fixes()
        self.assertEqual(1, len(fixes))
        self.assertIn("技能栏是空的", fixes[0])
        self.assertIn("请先通关", fixes[0])

    def test_skills_on_the_bar_but_not_the_one_asked(self):
        frame = cv2.imread(str(FIXTURES / "map_trade" / "skill_bar" / "summon_in_search_slot_issue165_1080.jpg"))
        game, collector = _collector(frame)
        self.assertFalse(collector._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True))
        fixes = game.fixes()
        self.assertEqual(1, len(fixes))
        self.assertIn("都没找到「吸收」", fixes[0])


class SummaryPutsTheFixFirst(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _record(self, logs):
        return {
            "label": "一键完成日常",
            "finished": 1_791_520_000.0,
            "ended": "failed",
            "problem": {"at": 1_791_520_000.0, "how": "fail", "task": "每日跑商", "stage": "第三步", "logs": logs},
        }

    def test_the_fix_line_comes_right_under_the_title(self):
        from src.ui.shell import problem_image

        fix = player_fix.text("右下角技能栏三组都是空的", "请把「制作料理」放到技能栏")
        record = self._record([
            {"at": 1, "level": 30, "text": "料理：三个技能组中都未稳定识别到制作料理技能。", "count": 1},
            {"at": 2, "level": 30, "text": fix, "count": 1},
            {"at": 3, "level": 30, "text": "每日跑商：料理没有成功", "count": 1},
        ])
        self.assertEqual(fix, problem_image.last_line(record))
        lines = problem_image.summary_text(record).splitlines()
        self.assertEqual(fix, lines[1])
        self.assertFalse(any(line.startswith("最后：") for line in lines))

    def _painted(self, record):
        """Every text the picture draws, top to bottom."""
        from src.ui.shell import problem_image

        painted = []
        real = problem_image._Pen.text

        def text(pen, x, y, width, words, *args, **kwargs):
            if pen.p is not None:
                painted.append((y, words))
            return real(pen, x, y, width, words, *args, **kwargs)

        with patch.object(problem_image._Pen, "text", text):
            problem_image.render(record)
        return [words for _y, words in sorted(painted, key=lambda item: item[0])]

    def test_the_picture_opens_with_what_to_do(self):
        # 2K live test 2026-12-22: the picture had it only among the log lines.
        fix = player_fix.text("右下角技能栏三组都是空的", "请把「制作料理」放到技能栏")
        # A real time: Windows cannot turn seconds near 1970 into a local time.
        logs = [
            {"at": 1_791_519_990.0, "level": 30, "text": fix, "count": 2},
            {"at": 1_791_519_991.0, "level": 30, "text": "每日跑商：料理没有成功", "count": 1},
        ]
        painted = self._painted(self._record(logs))
        todo = painted.index(player_fix.strip(fix))
        self.assertEqual("需要你处理", painted[todo - 1])
        self.assertLess(todo, painted.index("停在"))
        self.assertNotIn("需要你处理", self._painted(self._record(logs[1:])))

    def test_without_a_fix_line_nothing_changes(self):
        from src.ui.shell import problem_image

        record = self._record([
            {"at": 1, "level": 30, "text": "料理：三个技能组中都未稳定识别到制作料理技能。", "count": 1},
            {"at": 2, "level": 20, "text": "回到主页", "count": 1},
        ])
        self.assertEqual("料理：三个技能组中都未稳定识别到制作料理技能。", problem_image.last_line(record))
        self.assertIn("最后：料理：三个技能组中都未稳定识别到制作料理技能。", problem_image.summary_text(record))


if __name__ == "__main__":
    unittest.main()
