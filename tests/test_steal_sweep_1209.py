"""偷窃稳定性总检查 (Leo 2026-12-09 「偷竊好像很容易出問題」, chose the sweep):

1. ≡ trips the game refuses with 「现在无法移动的区域」 (he already stands
   there) no longer wait out the 45 s auto-move wait: 2K 桌面分身 2026-12-08,
   9 of 13 ≡商店 in 第5章 waited it all, the stall's own motion taken for
   the walk.
2. Back on the field after a stray key: a minimap with a 天赋技能 panel up
   is not the field.
3. An NPC that was not stolen keeps its screen for the problem report (the
   frame where the minimap was missing, when it was).
4. Found by the 2K stress run (13 NPCs x 3, 2026-12-09):
   a. beside 丝路商团商人 the auto-move wait ran out every round (45 s):
      cloud shadows and passers-by kept the field moving; a minimap that
      stays put now ends it;
   b. a shopkeeper a step off his ≡商店 spot was missed (F opened nothing);
      one more ≡商店 (a step out first when the game says he is there),
      and the message says he was not beside him;
   c. 佣兵's door arrival in a pocket the wall margin cuts off found no
      path 2 of 9 times: the walk starts from the nearest floor that joins.
Both clients' toast words, and 繁中/简中 panel frames."""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.map_trade import navigator_sandbox
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.steal import map_walk
from src.tasks.steal.runner import StealRunner
from src.tasks.steal.targets import TARGETS
from src.utils import minimap_nav

FIXTURES = Path(__file__).parent / "fixtures" / "steal"


def scaled(name: str) -> np.ndarray:
    return cv2.resize(cv2.imread(str(FIXTURES / "hud_covered_1208" / name)), (1920, 1080), interpolation=cv2.INTER_CUBIC)


class _Task:
    def __init__(self):
        self.logs = []
        self.escapes = 0

    def sleep(self, _seconds):
        pass

    def log_info(self, message, *_a):
        self.logs.append(message)

    log_warning = log_info

    def info_set(self, *_args):
        pass

    def tap_escape(self, after_sleep=0.0):
        self.escapes += 1
        return True


class RefusedTripTest(unittest.TestCase):
    def _navigator(self, outcome):
        task = _Task()
        vision = SimpleNamespace(capture=lambda: None, click_client=lambda *a, **k: True)
        navigator = Navigator(task, vision)
        navigator._in_hunting_ground = lambda: False
        navigator._open_minimap_nav_menu = lambda: True
        navigator._nav_menu_choice = lambda entries: ("商店", (300, 200), (1080, 1920, 3))
        navigator._area_map_title_in = lambda frame: False
        navigator._nav_entry_taken = lambda entry: True
        navigator._confirm_travel = lambda: outcome
        navigator._loading_timeout = lambda: 45.0
        self.field_waits = []

        def field(timeout, **_kwargs):
            self.field_waits.append(timeout)
            return NavigationResult(True, "ok")

        navigator._wait_for_field_hud = field
        self.auto_moves = []
        navigator._wait_auto_move_finished = lambda timeout: self.auto_moves.append(timeout) or "done"
        return navigator, task

    def test_refused_trip_does_not_wait_for_an_auto_move(self):
        navigator, task = self._navigator("unreachable")
        self.assertEqual("商店", navigator._travel_via_nav_menu("商店"))
        self.assertEqual([], self.auto_moves)
        self.assertEqual([3.0], self.field_waits)
        self.assertTrue(any("现在无法移动的区域" in line for line in task.logs))

    def test_a_real_trip_still_waits_for_the_walk(self):
        navigator, _task = self._navigator("moving")
        self.assertEqual("商店", navigator._travel_via_nav_menu("商店"))
        self.assertEqual(1, len(self.auto_moves))
        self.assertEqual([45.0], self.field_waits)

    def test_both_clients_toast_words_read_as_refused(self):
        for text in ("现在无法移动的区域", "現在無法移動的區域"):
            with self.subTest(text):
                vision = SimpleNamespace(ocr_text=lambda *_a, _t=text, **_k: _t)
                navigator = Navigator(_Task(), vision)
                self.assertTrue(navigator._unreachable_toast(None))


class FieldBackTest(unittest.TestCase):
    """_back_to_field: a minimap with his panel up is not the field."""

    def _runner(self, frame, panel_shown):
        task = _Task()
        nav = SimpleNamespace(_field_keycaps_shown=lambda: False, _skip_talk_dialog=lambda step: "")
        runner = StealRunner(task, SimpleNamespace(capture=lambda: frame), nav)
        runner.look_panel = lambda frame=None: SimpleNamespace(shown=panel_shown)
        return runner, task

    def test_minimap_without_panel_is_the_field(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[:540, :576] = cv2.imread(str(FIXTURES / "minimap" / "player_c5_silk_tent_cn_1080_topleft.jpg"))
        runner, task = self._runner(frame, panel_shown=False)
        self.assertTrue(runner._back_to_field("测试"))
        self.assertEqual(0, task.escapes)

    def test_minimap_with_a_panel_up_gets_esc(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[:540, :576] = cv2.imread(str(FIXTURES / "minimap" / "player_c5_silk_tent_cn_1080_topleft.jpg"))
        runner, task = self._runner(frame, panel_shown=True)
        self.assertFalse(runner._back_to_field("测试"))
        self.assertGreaterEqual(task.escapes, 1)

    def test_covered_frames_of_both_clients_get_esc(self):
        for name in ("cn_4k_c5_love_panel.jpg", "tw_2k_c5_talk_after_f2_panel.jpg"):
            with self.subTest(name):
                runner, task = self._runner(scaled(name), panel_shown=True)
                runner._back_to_field("测试")
                self.assertGreaterEqual(task.escapes, 1)


class FailureFrameTest(unittest.TestCase):
    LOVE = next(t for t in TARGETS if t.name == "坠入爱河的青年")

    def test_not_stolen_keeps_the_frame_where_the_minimap_was_missing(self):
        panel = scaled("cn_4k_c5_love_panel.jpg")
        later = scaled("tw_2k_c5_silk_shop_field.jpg")
        frames = [panel] * 30 + [later]
        vision = SimpleNamespace(capture=lambda: frames.pop(0) if len(frames) > 1 else frames[0])
        runner = StealRunner(_Task(), vision, None)
        legs = map_walk.LEGS[self.LOVE.name]
        runner._absent_frame = None
        self.assertIsNone(runner._pick_leg(self.LOVE, legs, runner._leg_locators(self.LOVE, legs)))
        kept = []
        with mock.patch("src.tasks.problem_report.note_skip", lambda task, frame, note="": kept.append(frame)):
            runner._keep_failure_frame(self.LOVE)
        self.assertEqual(1, len(kept))
        self.assertIs(runner._absent_frame, kept[0])

    def test_reach_failure_notes_a_frame(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        runner = StealRunner(_Task(), SimpleNamespace(capture=lambda: frame), None)
        runner.reach = lambda target: False
        runner._reach_why = "测试走不到"
        kept = []
        with mock.patch("src.tasks.problem_report.note_skip", lambda task, f, note="": kept.append(f)):
            outcome = runner.steal_from(self.LOVE)
        self.assertEqual("测试走不到", outcome.why)
        self.assertEqual([frame], kept)

    def test_a_frame_that_cannot_be_kept_never_stops_the_steal(self):
        runner = StealRunner(_Task(), SimpleNamespace(capture=lambda: np.zeros((4, 4, 3), np.uint8)), None)

        def boom(*_a, **_k):
            raise OSError("disk full")

        with mock.patch("src.tasks.problem_report.note_skip", boom):
            runner._keep_failure_frame(self.LOVE)
        self.assertIn("出错", runner.task.logs[-1])


def still_frame(name: str) -> np.ndarray:
    frame = cv2.imread(str(FIXTURES / "minimap_still" / name))
    assert frame is not None, name
    return frame


class MinimapStillTest(unittest.TestCase):
    """4a: the minimap tells him standing from the field moving round him."""

    def test_two_looks_standing_match_and_a_walk_does_not(self):
        a, circle = minimap_nav.minimap_signature(still_frame("tw_2k_c5_silk_still_a.jpg"))
        b, _ = minimap_nav.minimap_signature(still_frame("tw_2k_c5_silk_still_b.jpg"), circle)
        walking, _ = minimap_nav.minimap_signature(still_frame("tw_2k_c5_silk_walking.jpg"), circle)
        self.assertGreaterEqual(minimap_nav.minimap_same_place(a, b), minimap_nav.MINIMAP_STILL_ZNCC)
        self.assertLess(minimap_nav.minimap_same_place(a, walking), minimap_nav.MINIMAP_STILL_ZNCC)

    def test_no_minimap_is_never_standing(self):
        watch = navigator_sandbox._MinimapStill()
        blank = np.zeros((1080, 1920, 3), np.uint8)
        self.assertFalse(any(watch.standing(blank) for _ in range(4)))

    def _navigator(self, frames):
        shown = list(frames)
        vision = SimpleNamespace(
            capture=lambda: shown.pop(0) if len(shown) > 1 else shown[0],
            ocr_text=lambda *_a, **_k: "",
            simplify=lambda text: text,
        )
        navigator = Navigator(SimpleNamespace(sleep=lambda *_a: None, config={}), vision)
        navigator._status = lambda *_a: None
        navigator.classify = lambda _frame: ScreenState.SANDBOX
        return navigator, shown

    @staticmethod
    def _shadows(frames):
        """The field beside the stall under drifting cloud shadows: the
        ground lighter and darker on every look, the minimap untouched."""
        out = []
        for look, frame in enumerate(frames):
            moved = frame.copy()
            if look % 2:
                field = moved.astype(np.float32) * 0.75
                field[:420, :620] = moved[:420, :620]
                moved = field.astype(np.uint8)
            out.append(moved)
        return out

    def test_a_still_minimap_ends_the_wait_under_moving_shadows(self):
        frames = self._shadows([still_frame("tw_2k_c5_silk_still_a.jpg")] * 40)
        navigator, shown = self._navigator(frames)
        self.assertEqual("done", navigator._wait_auto_move_finished(45.0))
        # Over within a few looks, not after the whole wait.
        self.assertGreater(len(shown), 30)

    def test_before_the_fix_the_shadows_held_the_wait(self):
        frames = self._shadows([still_frame("tw_2k_c5_silk_still_a.jpg")] * 40)
        navigator, shown = self._navigator(frames)
        with mock.patch.object(navigator_sandbox._MinimapStill, "standing", lambda self, frame: False):
            navigator._wait_auto_move_finished(45.0)
        self.assertLessEqual(len(shown), 2)

    def test_a_walking_minimap_keeps_the_wait(self):
        walk = [still_frame("tw_2k_c5_silk_walking.jpg"), still_frame("tw_2k_c5_silk_still_a.jpg")] * 4
        navigator, shown = self._navigator(self._shadows(walk))
        navigator._wait_auto_move_finished(45.0)
        # Every look the minimap changed: never ended by it.
        self.assertLessEqual(len(shown), 1)


class _ShopNav:
    def __init__(self, refused_first: bool):
        self.trips = 0
        self.refused_first = refused_first
        self._nav_refused = False
        self._nav_failure = ""
        self.area_map_walks = 0

    def _travel_via_nav_menu(self, *_entries):
        self.trips += 1
        self._nav_refused = self.refused_first and self.trips == 1
        return "商店"

    def _walk_via_area_map(self):
        self.area_map_walks += 1
        return False


class ShopSecondTripTest(unittest.TestCase):
    """4b: a shopkeeper a step off his spot gets one more ≡商店."""

    BRUN = next(t for t in TARGETS if t.name == "布伦商店主人")

    def _runner(self, refused_first, beside_after_trip):
        task = _Task()
        task.holds = []
        task.hold_key = lambda key, seconds, after_sleep=0.0: task.holds.append((key, seconds)) or True
        nav = _ShopNav(refused_first)
        runner = StealRunner(task, SimpleNamespace(capture=lambda: None), nav)
        runner.wait = lambda seconds, look: look()
        runner.prompt = lambda target, frame=None: "布伦商店主人" if nav.trips >= beside_after_trip else None
        runner._talk_confirms = lambda target, locator=None: nav.trips >= beside_after_trip
        runner._in_field = lambda: True
        return runner, nav, task

    def test_refused_off_spot_steps_out_and_goes_again(self):
        runner, nav, task = self._runner(refused_first=True, beside_after_trip=2)
        self.assertTrue(runner._reach_shop(self.BRUN))
        self.assertEqual(2, nav.trips)
        self.assertEqual([("s", 1.0)], task.holds)
        self.assertEqual(0, nav.area_map_walks)
        self.assertFalse(runner._reach_unconfirmed)

    def test_second_trip_without_refusal_takes_no_step(self):
        runner, nav, task = self._runner(refused_first=False, beside_after_trip=2)
        self.assertTrue(runner._reach_shop(self.BRUN))
        self.assertEqual(2, nav.trips)
        self.assertEqual([], task.holds)

    def test_beside_him_at_once_takes_one_trip(self):
        runner, nav, task = self._runner(refused_first=True, beside_after_trip=1)
        self.assertTrue(runner._reach_shop(self.BRUN))
        self.assertEqual(1, nav.trips)
        self.assertEqual([], task.holds)

    def test_never_beside_him_says_so_when_f_opens_nothing(self):
        runner, nav, _task = self._runner(refused_first=True, beside_after_trip=99)
        runner.open_panel = lambda target: False
        runner.close_panel = lambda: None
        runner._keep_failure_frame = lambda target, _why="": None
        runner.reach = runner._reach_shop
        outcome = runner.steal_from(self.BRUN)
        self.assertEqual(2, nav.trips)
        self.assertIn("没站到布伦商店主人旁边", outcome.why)



class PocketStartTest(unittest.TestCase):
    """4c: 佣兵's door arrivals the wall margin cuts off still get a path."""

    MERC = next(t for t in TARGETS if t.name == "从容自若的佣兵")

    def test_every_arrival_round_the_door_plans_a_path(self):
        legs = map_walk.LEGS[self.MERC.name]
        leg = next(leg for leg in legs if leg.map_id == "s03_6")
        for start in ((234, 281), (236, 276), (233, 284), (238, 279)):
            with self.subTest(start):
                path = map_walk.plan_leg(leg, start)
                self.assertIsNotNone(path)
                self.assertEqual(leg.goal, path[-1])

    def test_a_start_that_joins_keeps_its_own_path(self):
        free = np.zeros((40, 40), bool)
        free[5:35, 5:35] = True
        path = minimap_nav.plan_path(free.astype(np.uint8) * 255, (10, 10), (30, 30))
        self.assertIsNotNone(path)
        self.assertEqual((30.0, 30.0), path[-1])

    def test_a_pocket_far_from_the_floor_still_finds_none(self):
        walkable = np.zeros((80, 80), np.uint8)
        walkable[5:15, 5:15] = 255  # the pocket
        walkable[40:75, 40:75] = 255  # the floor, far away
        self.assertIsNone(minimap_nav._nearest_joined(walkable > 0, (10, 10), (60, 60)))


if __name__ == "__main__":
    unittest.main()
