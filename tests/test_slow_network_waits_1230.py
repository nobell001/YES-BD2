"""Leo 2026-12-30: 「10秒是有點太短」「45秒改80秒」「觸發補按的時間可以短一點
整體等待時間長一點」 (a player without an accelerator: 「一下就卡任務了」).

- the server-wait ring turning: no step's time runs, 80 s at most;
- a press without any answer is looked at for 25 s; only harmless presses are
  made again at 3 / 8 / 15 s, one that opens a page, switches, claims or spends
  at most as often as before and never within 8 s (a page may come 5-7 s late).
"""

import ast
import unittest
from functools import partial
from itertools import count
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks import BaseBD2Task as base_module
from src.tasks.BaseBD2Task import BaseBD2Task
from src.utils import mouse_guard, press_confirm, server_wait
from src.utils.frozen_screen import FrozenScreen, FrozenWatch
from src.utils.press_confirm import PATIENCE_SECONDS, SECOND_PRESS_SECONDS, SERVER_WAIT, wait_for
from src.utils import wait_limits
from src.utils.wait_limits import (
    CHANGED_LOAD_SECONDS,
    LOADING_MAX_SECONDS,
    MOVING_MAX_SECONDS,
    STUCK_SECONDS,
    load_wait,
    loads_on,
)

FIXTURES = Path(__file__).parent / "fixtures" / "server_wait"
SRC = Path(__file__).parent.parent / "src"
# How long the ring stood the 28 times it outlasted the old 10 s, 40 player
# reports up to 2026-12-30 (waits under 6 s apart are one; each length once).
PLAYER_RINGS = (10, 11, 14, 19, 20, 21, 22, 25, 33, 52)


def setUpModule():
    # The made-up waits here are taken out of the tool's clock.  Left there,
    # a PC on for less than that (a fresh build machine) has a clock below 0
    # in every later test file.
    unittest.addModuleCleanup(setattr, mouse_guard, "_waited_total", mouse_guard.waited_total())


def _crop_frames(names, at=(370, 910)):
    frames = []
    for name in names:
        crop = cv2.imread(str(FIXTURES / name))
        assert crop is not None, name
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[at[0] : at[0] + crop.shape[0], at[1] : at[1] + crop.shape[1]] = crop
        frames.append(frame)
    return frames


FAINT = _crop_frames([f"ring_light_banner_issue175_b{i}_1080_crop100.png" for i in range(1, 5)])
CARD = _crop_frames([f"ring_light_card_issue171_b{i}_1080_crop100.png" for i in range(1, 6)])
PLAIN = [cv2.imread(str(FIXTURES / f"ring_sell_cn_player_1080_v0555{end}.jpg")) for end in ("", "_b3")]
# Four looks of 2K clone recordings that were taken for the faint ring: light
# drifting over a floor under a story, and a glow (2026-12-30: 每日跑商 lost
# 47 s to such a one).
NO_RINGS = {
    name: _crop_frames([f"not_ring_{name}_2k_clone_b{i}_1080_crop100.png" for i in range(1, 5)])
    for name in ("floor", "glow")
}
RINGS = {"看不清楚的": FAINT, "卡片上的": CARD, "清楚的": PLAIN}


def _cleared(frame):
    """The page without its ring."""
    frame = frame.copy()
    frame[380:460, 920:1000] = (40, 30, 28)
    return frame


class _Game:
    """Fake time; the pictures of a page with the ring up from ``ring_from``
    to ``ring_until``."""

    press_and_confirm = BaseBD2Task.press_and_confirm
    _wait_ring_after_press = BaseBD2Task._wait_ring_after_press
    _server_ring_up = BaseBD2Task._server_ring_up
    _wait_server_ring = BaseBD2Task._wait_server_ring
    _note_server_ring = BaseBD2Task._note_server_ring
    look_again = BaseBD2Task.look_again

    def __init__(self, pictures=FAINT, ring_from=0.0, ring_until=0.0):
        self.now, self.pictures, self.turn = 1000.0, pictures, count()
        self.clear = _cleared(pictures[0])
        self.ring_from, self.ring_until = 1000.0 + ring_from, 1000.0 + ring_until
        self.lines, self.presses = [], []

    def spent(self):
        return self.now - 1000.0

    def sleep(self, seconds):
        self.now += seconds

    def _ring_frame(self):
        if self.ring_from <= self.now < self.ring_until:
            return self.pictures[next(self.turn) % len(self.pictures)]
        return self.clear

    def capture_frame(self):
        self.now += 0.05
        frame = self._ring_frame()
        self._note_server_ring(frame)
        return frame

    def info_set(self, *_args):
        pass

    def log_info(self, text, **_options):
        self.lines.append(text)

    log_warning = log_info

    def close_known_popup(self, *_args, **_options):
        return False


class _FakeTimeTest(unittest.TestCase):
    def game(self, *args, **options):
        game = _Game(*args, **options)
        patcher = mock.patch.object(base_module.time, "monotonic", lambda: game.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        return game


class RingPausesTheStepsTest(_FakeTimeTest):
    def wait_for_page(self, game, page_at, seconds=STUCK_SECONDS):
        """A page wait like every task's: a look, a limit, the shared clock."""

        def page():
            game.capture_frame()
            return game.spent() >= page_at

        return wait_for(page, seconds, sleep=game.sleep, clock=mouse_guard.clock)

    def test_the_players_long_rings_no_longer_end_a_page_wait(self):
        for kind, pictures in RINGS.items():
            for seconds in PLAYER_RINGS:
                with self.subTest(kind=kind, seconds=seconds):
                    game = self.game(pictures, ring_from=0.5, ring_until=seconds)
                    self.assertTrue(self.wait_for_page(game, seconds + 3.0))
                    self.assertLess(game.spent(), seconds + 4.0)  # taken as soon as it is there

    def test_the_same_wait_without_a_ring_ends_as_before(self):
        game = self.game()
        self.assertFalse(self.wait_for_page(game, 1e9))
        self.assertLess(game.spent(), STUCK_SECONDS + 1.0)

    def test_short_waits_are_paused_too(self):
        for limit in (4.0, 6.0):
            with self.subTest(limit):
                game = self.game(ring_from=0.3, ring_until=33.0)
                self.assertTrue(self.wait_for_page(game, 34.0, seconds=limit))

    def test_it_ends_at_80_s(self):
        game = self.game(ring_from=0.5, ring_until=1e9)
        self.assertFalse(self.wait_for_page(game, 1e9))
        self.assertGreater(game.spent(), server_wait.WAIT_MAX_SECONDS)
        self.assertLess(game.spent(), server_wait.WAIT_MAX_SECONDS + STUCK_SECONDS + 5.0)
        self.assertTrue(any("可能网络卡" in line for line in game.lines), game.lines)

    def test_at_80_s_the_run_goes_the_way_of_a_stuck_screen_with_the_network_as_reason(self):
        game = self.game(ring_from=0.5, ring_until=1e9)
        game._frozen_watch = FrozenWatch()
        with self.assertRaisesRegex(FrozenScreen, "可能网络卡"):
            self.wait_for_page(game, 1e9)
        self.assertAlmostEqual(server_wait.WAIT_MAX_SECONDS, game.spent(), delta=5.0)

    def test_on_the_way_home_nothing_is_raised(self):
        game = self.game(ring_from=0.5, ring_until=1e9)
        game._frozen_watch = FrozenWatch(paused=1)
        self.assertFalse(self.wait_for_page(game, 1e9))

    def test_a_click_waits_as_long_and_then_says_why(self):
        game = self.game(PLAIN, ring_until=40.0)
        self.assertFalse(game._wait_server_ring("MAX"))
        self.assertAlmostEqual(40.0, game.spent(), delta=1.0)
        game = self.game(PLAIN, ring_until=1e9)
        self.assertTrue(game._wait_server_ring("MAX"))
        self.assertAlmostEqual(server_wait.WAIT_MAX_SECONDS, game.spent(), delta=2.0)

    def test_the_time_of_an_item_still_runs(self):
        # Slow answers one after the other must not make an item endless.
        game = self.game(ring_from=0.5, ring_until=30.0)
        self.wait_for_page(game, 31.0)
        self.assertAlmostEqual(29.0, game._ring_given, delta=2.0)

    def test_two_rings_apart_have_80_s_each(self):
        watch = server_wait.RingWatch()
        now = 0.0
        for _ring in range(2):
            for step in range(150):
                now += 0.4
                watch.look(FAINT[step % 4], now)
                watch.credit(now)
            self.assertFalse(watch.over)
            self.assertAlmostEqual(60.0, watch.total, delta=3.0)
            for _look in range(12):  # the page without it in between
                now += 0.5
                watch.look(_cleared(FAINT[0]), now)


class NotARingTest(_FakeTimeTest):
    def credited(self, frames, seconds=30.0):
        watch, now, total = server_wait.RingWatch(), 0.0, 0.0
        for step in range(int(seconds / 0.3)):
            now += 0.3
            watch.look(frames[step % len(frames)], now)
            total += watch.credit(now)
        return total

    def test_a_ring_shaped_picture_that_stands_still_is_the_pages_own(self):
        self.assertEqual(0.0, self.credited([PLAIN[0]]))

    def test_other_things_moving_there(self):
        page = PLAIN[0]
        rolling = [np.roll(_cleared(page), 9 * step, axis=1) for step in range(8)]
        yy, xx = np.mgrid[0:1080, 0:1920]
        angle = np.degrees(np.arctan2(yy - 420, xx - 960)) % 360
        radius = np.hypot(yy - 420, xx - 960)

        def rays(step):
            """A light wheel behind a card, much bigger than the ring."""
            frame = np.full((1080, 1920, 3), 70, np.uint8)
            frame[(radius < 300) & ((angle + 11 * step) % 60 < 20)] = (190, 200, 210)
            return frame

        def glow(step):
            frame = np.full((1080, 1920, 3), 60, np.uint8)
            frame[radius < 120] = 90 + 20 * (step % 5)
            return frame

        def countdown(step):
            frame = np.full((1080, 1920, 3), 50, np.uint8)
            cv2.putText(frame, str(9 - step % 10), (935, 445), cv2.FONT_HERSHEY_SIMPLEX, 2, (240,) * 3, 6)
            return frame

        for name, frames in (
            ("走动的场景", rolling),
            ("转动的光芒", [rays(step) for step in range(30)]),
            ("一闪一闪的光", [glow(step) for step in range(5)]),
            ("倒数的数字", [countdown(step) for step in range(10)]),
        ):
            with self.subTest(name):
                self.assertEqual(0.0, self.credited(frames))

    def test_light_that_drifts_in_the_game(self):
        for name, frames in NO_RINGS.items():
            with self.subTest(name):
                self.assertEqual(0.0, self.credited(frames))
                self.assertFalse(server_wait.turning([server_wait.ring_patch(frame) for frame in frames]))

    def test_a_character_that_stands_there_and_breathes(self):
        page = _cleared(PLAIN[0])
        yy, xx = np.mgrid[0:1080, 0:1920].astype(np.float32)
        window = np.s_[360:480, 900:1020]

        def frame(step, centre, size, sway):
            """Dark hair with a light edge before a light floor."""
            x, y = xx[window] - centre[0], yy[window] - centre[1] - sway * np.sin(step * 1.3)
            away = np.hypot(x, y) / size
            picture = np.full((120, 120), 170.0)
            picture[away < 1.0] = 60
            picture[(away >= 0.9) & (away < 1.0)] = 30
            whole = page.copy()
            whole[window] = cv2.GaussianBlur(picture, (3, 3), 0)[..., None]
            return whole

        for centre in ((960, 440), (960, 425), (955, 420), (970, 432)):
            for size in (18, 21, 24, 28):
                for sway in (1.0, 2.0, 3.5):
                    with self.subTest(centre=centre, size=size, sway=sway):
                        frames = [frame(step, centre, size, sway) for step in range(12)]
                        self.assertEqual(0.0, self.credited(frames, seconds=9.0))

    def test_a_still_look_alike_holds_a_click_10_s_only(self):
        game = self.game([PLAIN[0]], ring_until=1e9)
        self.assertTrue(game._wait_server_ring("MAX"))
        self.assertAlmostEqual(server_wait.UNPROVEN_WAIT_SECONDS, game.spent(), delta=1.0)


class _Button:
    """What a press does in the game: taken at once, seen ``late`` seconds
    after (a slow PC); a press meanwhile is taken as well."""

    def __init__(self, game, late, takes_from=1):
        self.game, self.late, self.takes_from = game, late, takes_from
        self.presses, self.taken = [], []

    def press(self):
        self.presses.append(round(self.game.spent(), 2))
        if len(self.presses) >= self.takes_from:
            self.taken.append(self.game.now)

    def shown(self):
        """Presses whose result is on the screen by now."""
        return sum(self.game.now >= at + self.late for at in self.taken)


class LatePageTest(_FakeTimeTest):
    """The page of a press that was taken comes 5-7 s late: one test for each
    kind of button that a second press would hurt."""

    LATE = (4.6, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5)

    def once(self, done, before, **options):
        """Pressed once and confirmed, for every lateness."""
        for late in self.LATE:
            with self.subTest(late=late):
                game = self.game()
                button = _Button(game, late)
                outcome = game.press_and_confirm(
                    "按钮", button.press, lambda: done(button), still_before=lambda: before(button), **options
                )
                self.assertTrue(outcome)
                self.assertEqual(1, len(button.presses), button.presses)
                game.sleep(20)  # what the game still does with it
                self.assertTrue(done(button))

    def test_a_switch_is_not_switched_back(self):
        self.once(lambda b: b.shown() % 2 == 1, lambda b: b.shown() % 2 == 0)

    def test_a_page_that_opens_is_not_pressed_on(self):
        self.once(lambda b: b.shown() == 1, lambda b: b.shown() == 0)

    def test_a_claim_is_made_once(self):
        self.once(lambda b: b.shown() == 1, lambda b: b.shown() == 0, timeout=2.0)

    def test_a_battle_starts_once(self):
        self.once(lambda b: b.shown() == 1, lambda b: b.shown() == 0, timeout=5.0, patient=False)

    def test_a_count_is_used_once(self):
        self.once(lambda b: b.shown() == 1, lambda b: b.shown() == 0, timeout=4.0, retry_after=1.0)

    def test_a_purchase_is_pressed_once_whatever_happens(self):
        game = self.game()
        button = _Button(game, late=1e9)
        self.assertFalse(game.press_and_confirm("确认", button.press, button.shown, retries=0))
        self.assertEqual(1, len(button.presses))

    def test_a_page_opened_from_home_is_not_pressed_on(self):
        # Live 2K clone 2026-12-30: the mail page 6 s late; at 4 s the blank
        # spot and the mail icon were pressed again, on the open mail page.
        from src.tasks import claim_page

        for late in self.LATE:
            with self.subTest(late=late):
                game = self.game()
                button = _Button(game, late)
                game._sleep_after_recognition = lambda: None
                game._wait_for_home_confirmation = lambda *_a, **_k: button.shown() == 0
                game._clear_home_popup = lambda _label: button.presses.append("blank")
                game._click_reference = lambda *_p, after_sleep=0.0: (button.press(), game.sleep(after_sleep))
                # 主页 has the player's name where a page has its title: the same
                # text at every look until the page is there.
                game._page_title_text = lambda _frame, _label: "邮件" if button.shown() else "玩家名"
                game._title_matches = lambda text, words: text in words
                game._match = lambda _frame, _spec: mock.Mock(score=0.0)
                game._passes = lambda _result, _spec: False
                game._wait_for_title = partial(claim_page.ClaimPageMixin._wait_for_title, game)
                self.assertTrue(claim_page.ClaimPageMixin._open_page_from_home(game, "邮件", (1, 1), ("邮件",)))
                self.assertEqual(1, len(button.presses), button.presses)

    def test_the_other_ways_from_home_wait_as_long(self):
        from src.tasks import EventBattleTask, claim_page

        for seconds in (claim_page.ENTRY_RETRY_SECONDS, EventBattleTask.HUB_RETRY_SECONDS):
            self.assertGreaterEqual(seconds, SECOND_PRESS_SECONDS)

    def test_the_free_only_switch_is_not_switched_back(self):
        from src.utils.free_switch import ensure_free_switch_on

        for late in self.LATE:
            with self.subTest(late=late):
                game = self.game()
                button = _Button(game, late)
                self.assertTrue(
                    ensure_free_switch_on(
                        "仅使用免费",
                        lambda: 0.3 if button.shown() % 2 else 0.0,
                        button.press,
                        on_above=0.1,
                        settle=2.0,
                        sleep=game.sleep,
                        log=game.log_info,
                    )
                )
                self.assertEqual(1, len(button.presses))


class NoAnswerTest(_FakeTimeTest):
    def press(self, game, button, **options):
        return game.press_and_confirm(
            "按钮", button.press, lambda: button.shown() > 0, still_before=lambda: button.shown() == 0, **options
        )

    def test_harmless_ones_again_at_3_8_and_15_s_until_25_s(self):
        game = self.game()
        button = _Button(game, late=1e9)
        self.assertFalse(self.press(game, button, eager=True))
        self.assertEqual(4, len(button.presses))
        for want, at in zip((0, 3, 8, 15), button.presses):
            self.assertAlmostEqual(want, at, delta=1.5)
        self.assertAlmostEqual(PATIENCE_SECONDS, game.spent(), delta=1.0)

    def test_a_lost_click_on_a_harmless_one_costs_3_s(self):
        game = self.game()
        button = _Button(game, late=0.5, takes_from=2)
        self.assertTrue(self.press(game, button, eager=True))
        self.assertLess(game.spent(), 5.5)

    def test_others_once_more_and_looked_at_until_25_s(self):
        game = self.game()
        button = _Button(game, late=1e9)
        self.assertFalse(self.press(game, button))
        self.assertEqual(2, len(button.presses))
        self.assertGreaterEqual(button.presses[1], SECOND_PRESS_SECONDS)
        self.assertAlmostEqual(PATIENCE_SECONDS, game.spent(), delta=1.0)

    def test_an_answer_at_20_s_counts(self):
        game = self.game()
        self.assertTrue(self.press(game, _Button(game, late=20.0)))
        self.assertLess(game.spent(), 21.0)

    def test_where_waiting_is_no_use_it_goes_on_as_before(self):
        game = self.game()
        button = _Button(game, late=1e9)
        self.assertFalse(self.press(game, button, patient=False, second_at=0.0, timeout=1.5))
        self.assertLess(game.spent(), 6.5)

    def test_no_press_while_the_ring_turns_or_the_screen_moved_on(self):
        game = self.game(ring_from=1.0, ring_until=33.0)
        button = _Button(game, late=34.0)
        self.assertTrue(self.press(game, button, eager=True))
        self.assertEqual(1, len(button.presses))
        game = self.game()
        button = _Button(game, late=1e9)
        outcome = game.press_and_confirm(
            "按钮", button.press, lambda: False, still_before=lambda: game.spent() < 5.0, eager=True
        )
        self.assertFalse(outcome)
        self.assertLessEqual(len(button.presses), 2)

    def test_the_server_never_answers(self):
        game = self.game(ring_from=1.0, ring_until=1e9)
        button = _Button(game, late=1e9)
        self.assertEqual(SERVER_WAIT, self.press(game, button, eager=True).reason)
        self.assertEqual(1, len(button.presses))
        self.assertLess(game.spent(), server_wait.WAIT_MAX_SECONDS + 10.0)

    def test_the_stuck_watch_does_not_end_it_at_10_s(self):
        game = self.game()
        watch = game._frozen_watch = FrozenWatch()
        button = _Button(game, late=20.0)
        looked = []

        def shown():
            if game.spent() > SECOND_PRESS_SECONDS + 1:
                looked.append(watch.paused)
            return button.shown() > 0

        self.assertTrue(game.press_and_confirm("按钮", button.press, shown, still_before=lambda: button.shown() == 0))
        self.assertIn(1, looked)
        self.assertEqual(0, watch.paused)


class LoadingOrOnlyMovingTest(_FakeTimeTest):
    """「各種加載都要久一點」 is for loading: a page that only moves (the
    fishing dock, a square) ends as before."""

    def moving(self, step):
        return np.full((1080, 1920, 3), 90 + 60 * (step % 2), np.uint8)

    def ends_at(self, sign=lambda _t: "", dark=lambda _t: False, seconds=LOADING_MAX_SECONDS):
        self.now = 0.0
        self.addCleanup(wait_limits.set_loading_reader, None)
        wait_limits.set_loading_reader(lambda _frame: sign(self.now))
        wait = load_wait(0.0, seconds, popups=False)
        for step in range(1000):
            self.now = step * 0.5
            if wait.over(self.moving(step), self.now, loading=dark(self.now)):
                return self.now
        raise AssertionError("never ended")

    def test_a_page_that_only_moves_ends_at_45_s(self):
        self.assertAlmostEqual(MOVING_MAX_SECONDS, self.ends_at(), delta=3.5)

    def test_loading_until_84_or_96_s_is_waited_for(self):
        for until in (84.0, 96.0):  # YES-BD2 #180, #189
            for name, options in (
                ("黑画面", {"dark": lambda t, until=until: t < until}),
                ("百分比", {"sign": lambda t, until=until: "0%" if t < until else ""}),
                ("先百分比再黑", {
                    "sign": lambda t: "50%" if t < 40 else "",
                    "dark": lambda t, until=until: 40 <= t < until,
                }),
            ):
                with self.subTest(name, until=until):
                    self.assertGreater(self.ends_at(**options), until + 3)

    def test_the_page_after_a_loading_screen_gets_its_10_s_not_more(self):
        self.assertAlmostEqual(70.0, self.ends_at(dark=lambda t: t < 60), delta=4.0)

    def test_one_unread_look_at_45_s_does_not_end_a_loading_screen(self):
        end = self.ends_at(sign=lambda t: "" if 44.8 <= t <= 45.2 else "0%")
        self.assertGreaterEqual(end, LOADING_MAX_SECONDS)

    def test_what_the_player_set_longer_counts(self):
        self.assertAlmostEqual(150.0, self.ends_at(seconds=150.0), delta=3.5)

    def test_loads_on(self):
        page, black = np.full((90, 160, 3), 120, np.uint8), np.full((90, 160, 3), 3, np.uint8)
        for loads, comes, want in ((30, 32, True), (0, 5, None), (900, 900, None), (20, 90, None)):
            with self.subTest(loads=loads, comes=comes):
                game = self.game()
                found = loads_on(
                    lambda: game.spent() >= comes,
                    lambda: black if game.spent() < loads else page,
                    game.sleep,
                )
                self.assertEqual(want, found)
                self.assertLessEqual(game.spent(), LOADING_MAX_SECONDS - MOVING_MAX_SECONDS + 1)
                if not loads:
                    self.assertEqual(0.0, game.spent())


class SitesTest(unittest.TestCase):
    # The presses made again at 3 / 8 / 15 s: a second one does no harm, and the
    # game answers them without its server.  Never one that opens a page of the
    # server's, switches, claims, spends or starts a battle.
    EAGER = {
        ("EventBattleTask.py", "{mode}选第{target}关"),
        ("GluTalkTask.py", "{LABEL}{name}分页"),
        ("GluTalkTask.py", "放开镜头"),
        ("JunkGearTask.py", "{LABEL}：打开{where}"),
        ("PVPTask.py", "镜中之战「后台战斗结果」✕"),
        ("daily_settle.py", "{label}：关掉奖励"),
        ("quick_hunt.py", "快速狩猎：{stage}结算「点击画面即可返回」"),
        ("settle_quick_hunt.py", "{label}：打开☰设置"),
        ("settle_quick_hunt.py", "{label}：取消"),
        ("settle_quick_hunt.py", "{label}：选{DIFFICULTIES[want]}"),
    }

    def test_only_harmless_presses_are_eager(self):
        found = set()
        for path in SRC.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "eager=True" not in text:
                continue
            for node in ast.walk(ast.parse(text)):
                if not isinstance(node, ast.Call) or not any(k.arg == "eager" for k in node.keywords):
                    continue
                if any(isinstance(k.value, ast.Constant) and k.value.value is True for k in node.keywords if k.arg == "eager"):
                    label = ast.unparse(node.args[0]).removeprefix("f").strip("'\"")
                    found.add((path.name, label))
        self.assertEqual(self.EAGER, found)

    def test_the_numbers_leo_agreed_to(self):
        self.assertEqual(
            (100.0, 45.0, 80.0, 25.0, 25.0, 10.0),
            (
                LOADING_MAX_SECONDS,
                MOVING_MAX_SECONDS,
                server_wait.WAIT_MAX_SECONDS,
                PATIENCE_SECONDS,
                CHANGED_LOAD_SECONDS,
                STUCK_SECONDS,
            ),
        )
        self.assertEqual((3.0, (8.0, 15.0)), (press_confirm.EAGER_FIRST_SECONDS, press_confirm.EAGER_PRESSES_AT))


if __name__ == "__main__":
    unittest.main()
