"""每周跑图: after running from a field battle, 压制 straight away.

Leo 2026-12-01 「跑图撞完怪退出后应该直接压制，不然会一直卡在进战斗然后退出」.

The monster run from still stands by the character.  Before this fix only
the map's own redo put 压制 first (Leo 2026-10-22, AFTER_ESCAPE_ACTIONS), and
only after its re-checks (吸收's count, 探查, the skill bar); PR #574 and #643
handed more run-aways to that redo.  The run-aways on the way pressed no 压制
at all and walked or waited on: the walk to a circle walked again, 回主城
went on, the walk's wait (``_wait_resuming_walk``, up to 60 s) just looked
again, the way home went on.  The same monster touched again, the tool ran
away again, and so on.

Now every run-away of 每周跑图 goes through one call
(``MapCollectionTask.leave_field_battle``), which presses 压制 at once
(``Collector.suppress_after_flee``): no path can miss it.  The field is the
same on the 繁中 and 简中 clients (the skill bar is icons; the battle words
are covered in test_field_battle / test_map_battle_pause_menu).
"""

import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.map_trade.action_icons import ActionIconState
from src.tasks.map_trade.collector_skills import SUPPRESS_AFTER_FLEE_WAIT_SECONDS
from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.MapCollectionTask import MapCollectionTask, MapRouteTestTask
from tests.test_field_battle import _Clock
from tests.test_map_count_never_blocks import AVAILABLE, USED, _collector, _Game

ABSENT = ActionIconState.ABSENT
ROOT = Path(__file__).resolve().parents[1]


def _task(cls=MapCollectionTask):
    task = object.__new__(cls)
    task.after_flee = []
    task._after_flee = lambda label: task.after_flee.append(label)
    return task


class EveryRunAwayPressesSuppressTest(unittest.TestCase):
    """The one call every run-away of 每周跑图 goes through."""

    def _leave(self, answer, *, ended_by_result=False, cls=MapCollectionTask):
        task = _task(cls)

        def base(self, label, boxes=None):
            self.field_battle_ended_by_result = ended_by_result
            return answer

        with mock.patch.object(BaseBD2Task, "leave_field_battle", base):
            left = task.leave_field_battle("跑图路上")
        return task, left

    def test_run_away_then_suppress(self):
        task, left = self._leave("left")
        self.assertEqual("left", left)
        self.assertEqual(["跑图路上"], task.after_flee)

    def test_battle_already_won_no_suppress(self):
        # Its 「离开」 was pressed (#580): no monster is left.
        task, left = self._leave("left", ended_by_result=True)
        self.assertEqual("left", left)
        self.assertEqual([], task.after_flee)

    def test_no_battle_or_not_left_no_suppress(self):
        for answer in ("none", "按了4次 Esc，都没看到「逃跑」"):
            with self.subTest(answer=answer):
                task, left = self._leave(answer)
                self.assertEqual(answer, left)
                self.assertEqual([], task.after_flee)

    def test_route_test_presses_no_skill(self):
        # 跑图路线测试 never presses a skill: nothing hands it a 压制.
        task = object.__new__(MapRouteTestTask)

        def base(self, label, boxes=None):
            self.field_battle_ended_by_result = False
            return "left"

        with mock.patch.object(BaseBD2Task, "leave_field_battle", base):
            self.assertEqual("left", task.leave_field_battle("跑图路上"))

    def test_every_run_away_goes_through_the_task(self):
        """No 跑图 code runs away by another way that would skip the 压制."""
        files = list((ROOT / "src" / "tasks" / "map_trade").glob("*.py"))
        files.append(ROOT / "src" / "tasks" / "recovery.py")
        allowed = re.compile(
            r'getattr\((?:self\.)?task, "leave_field_battle"|leave_field_battle_first|'
            r'def leave_field_battle|self\.leave_field_battle\("逃跑测试"\)'
        )
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                code = line.split("#", 1)[0]
                # Calls and look-ups only (docstrings name it in prose).
                if not re.search(r'leave_field_battle(?:_first)?\(|"leave_field_battle"', code):
                    continue
                with self.subTest(file=path.name, line=number):
                    self.assertRegex(code, allowed)


def _bar_game(suppress=AVAILABLE, *, bar_after_looks=0):
    """The field after a run-away: the bar is back after ``bar_after_looks``
    looks (the fade back to the map)."""
    game = _Game(
        {"吸收": AVAILABLE, "召集": AVAILABLE, "制服": suppress},
        {"吸收": [(3, 21)], "召集": [(3, 21)], "压制": [(10, 80)]},
        {"压制": True},
    )
    looks = {"n": 0}
    real_detect = game.detect

    def detect(frame, icon):
        if looks["n"] < bar_after_looks:
            return real_detect(frame, SimpleNamespace(name="none"))
        return real_detect(frame, icon)

    game.detect = detect
    return game, looks


class SuppressAfterFleeTest(unittest.TestCase):
    def setUp(self):
        self.clock = _Clock()
        self.patch = mock.patch("src.tasks.map_trade.collector_skills.monotonic", self.clock)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def _collector(self, game, looks=None, *, walking=False):
        collector = _collector(game)
        collector._skill_layout_checked = True
        collector.task.sleep = self.clock.sleep
        clicks = []
        collector.vision.click_client = lambda point, _shape, **_k: clicks.append(point)
        if looks is not None:
            real_capture = collector.vision.capture

            def capture():
                looks["n"] += 1
                return real_capture()

            collector.vision.capture = capture
        collector.navigator = SimpleNamespace(_auto_moving=lambda _frame: walking)
        return collector, clicks

    def test_bright_suppress_is_pressed_first_and_alone(self):
        game, _looks = _bar_game()
        collector, clicks = self._collector(game)
        self.assertEqual("pressed", collector.suppress_after_flee("跑图路上"))
        self.assertEqual(["压制"], game.presses)  # nothing before it
        self.assertEqual([(120, 120)], clicks)  # on its own icon
        # Nothing recorded: the map's own presses still prove 压制.
        self.assertIsNone(collector.progress.get_action_record("Q_sp1", None, "压制"))

    def test_waits_for_the_bar_to_come_back(self):
        game, looks = _bar_game(bar_after_looks=6)
        collector, clicks = self._collector(game, looks)
        self.assertEqual("pressed", collector.suppress_after_flee("跑图路上"))
        self.assertEqual(["压制"], game.presses)
        self.assertLess(self.clock.now, SUPPRESS_AFTER_FLEE_WAIT_SECONDS)

    def test_grey_suppress_is_not_pressed(self):
        game, _looks = _bar_game(USED)
        collector, clicks = self._collector(game)
        self.assertEqual("grey", collector.suppress_after_flee("跑图路上"))
        self.assertEqual([], clicks)

    def test_walk_going_on_nothing_pressed(self):
        game, _looks = _bar_game()
        collector, clicks = self._collector(game, walking=True)
        self.assertEqual("walking", collector.suppress_after_flee("跑图路上"))
        self.assertEqual([], clicks)

    def test_no_bar_within_the_stuck_limit_nothing_pressed(self):
        game, looks = _bar_game(bar_after_looks=10_000)
        collector, clicks = self._collector(game, looks)
        self.assertEqual("", collector.suppress_after_flee("跑图路上"))
        self.assertEqual([], clicks)
        self.assertLessEqual(self.clock.now, SUPPRESS_AFTER_FLEE_WAIT_SECONDS + 1)

    def test_unseen_icon_is_never_pressed_blind(self):
        game, _looks = _bar_game(ABSENT)
        collector, clicks = self._collector(game)
        self.assertEqual("", collector.suppress_after_flee("跑图路上"))
        self.assertEqual([], clicks)

    def test_a_failure_inside_never_breaks_the_run_away(self):
        game, _looks = _bar_game()
        collector, clicks = self._collector(game)
        collector._open_skill_menu = mock.Mock(side_effect=RuntimeError("boom"))
        self.assertEqual("", collector.suppress_after_flee("跑图路上"))
        self.assertEqual([], clicks)


class _Monster:
    """A monster that touches the character again after each run-away until
    压制 clears it (Leo 2026-11-18 「壓制後 怪就消失了」)."""

    def __init__(self):
        self.battle = True
        self.suppressed = False
        self.flees = 0

    def leave(self, task, label, boxes=None):
        task.field_battle_ended_by_result = False
        if not self.battle:
            return "none"
        self.flees += 1
        self.battle = False
        return "left"

    def look(self):
        if not self.battle and not self.suppressed and self.flees:
            self.battle = True  # touched again
        return ScreenState.UNKNOWN if self.battle else ScreenState.SANDBOX


class WalkWaitLoopTest(unittest.TestCase):
    """The loop itself, on the walk's wait after a catch (60 s): before this
    fix it ran away on every look until the still-screen guard (~10 s)."""

    def test_one_run_away_then_suppress_ends_the_loop(self):
        clock = _Clock()
        monster = _Monster()
        task = object.__new__(MapCollectionTask)
        task.sleep = clock.sleep
        task._after_flee = lambda _label: setattr(monster, "suppressed", True)
        frame = np.zeros((1080, 1920, 3), np.uint8)
        navigator = object.__new__(Navigator)
        navigator.task = task
        navigator.vision = SimpleNamespace(capture=lambda: frame)
        navigator._status = lambda *_a: None
        navigator._loading_black = lambda _f: False
        navigator._walk_flags = lambda _f: (False, False)
        navigator._leave_battle_result = lambda _f: False
        navigator.classify = lambda _f: monster.look()

        def base(self, label, boxes=None):
            return monster.leave(self, label, boxes)

        with mock.patch.object(BaseBD2Task, "leave_field_battle", base), mock.patch(
            "src.tasks.map_trade.navigator_sandbox.monotonic", clock
        ):
            walked = navigator._wait_resuming_walk(60.0)
        self.assertEqual("battle", walked)
        self.assertEqual(1, monster.flees)
        self.assertTrue(monster.suppressed)


if __name__ == "__main__":
    unittest.main()
