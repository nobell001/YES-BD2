"""Player 2026-12-03 「建议加入推剧情模块若遇到很久屏幕未变化时需求玩家介入提醒，在桌面分身
或原桌面需求玩家介入时加入提示音，并且通过Windows或其他方式弹窗提醒」.

- 推剧情 that has not moved on for long calls the player, whatever the picture
  does (snow and fireflies kept the old 「画面没变化」 check from ever firing,
  and a field, a battle or a loading screen never had one).
- Every wait for the player is a call: the toast carries CALL_TITLE, and the
  tool the player sees (outside when the run is in the 桌面分身) rings and
  shows the 「需要你」 card until the run goes on.
"""

import os
import re
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

from src.tasks import MainStoryTask as story  # noqa: E402
from src.tasks.main_story import screen  # noqa: E402
from src.tasks.main_story.screen import Kind  # noqa: E402
from src.ui.shell import clone_flow, player_call_card  # noqa: E402
from src.utils import player_call  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def own_settings(case):
    """configs/player_call.json in a folder of the test's own."""
    import tempfile

    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    patch = mock.patch.object(player_call, "SETTINGS_FILE", Path(folder.name) / "configs" / "player_call.json")
    patch.start()
    case.addCleanup(patch.stop)
    return Path(folder.name)
BLACK = np.zeros((1080, 1920, 3), np.uint8)


class Stop(Exception):
    pass


class ProgressWatchTest(unittest.TestCase):
    def setUp(self):
        own_settings(self)

    def feed(self, watch, kinds, seconds, start=0.0, every=0.6, **kwargs):
        calls = []
        now = start
        index = 0
        while now - start < seconds:
            kind = kinds[index % len(kinds)]
            if watch.look(now, kind, **kwargs):
                calls.append(now)
            now += every
            index += 1
        return calls, now

    def test_a_stuck_screen_calls_once_after_the_limit(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(watch, [Kind.FIELD], story.STALL_CALL + 120)
        self.assertEqual(1, len(calls))
        self.assertGreaterEqual(calls[0], story.STALL_CALL)
        self.assertTrue(watch.stalled)

    def test_not_before_the_limit(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(watch, [Kind.OTHER], story.STALL_CALL - 5)
        self.assertEqual([], calls)

    def test_our_own_esc_menu_and_black_moments_are_no_progress(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(
            watch, [Kind.GUIDE, Kind.EXIT_MENU, Kind.GUIDE, Kind.OTHER, Kind.LOADING], story.STALL_CALL + 10
        )
        self.assertEqual(1, len(calls))

    def test_another_known_screen_is_progress_and_clears_the_stall(self):
        watch = story.ProgressWatch()
        _calls, now = self.feed(watch, [Kind.FIELD], story.STALL_CALL + 5)
        self.assertTrue(watch.stalled)
        self.assertFalse(watch.look(now, Kind.GUIDE))
        self.assertFalse(watch.stalled)

    def test_new_dialog_lines_are_progress(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(watch, [Kind.DIALOG], story.STALL_CALL * 3, every=5.0, new_line=True)
        self.assertEqual([], calls)

    def test_the_same_dialog_line_for_long_calls(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(watch, [Kind.DIALOG], story.STALL_CALL + 5)
        self.assertEqual(1, len(calls))

    def test_another_quest_read_twice_is_progress_one_odd_read_is_not(self):
        def reads(odd_at, odd, twice):
            watch = story.ProgressWatch()
            called = False
            now = 0.0
            while now < story.STALL_CALL + 5:
                quest = "前往旅馆"
                if odd_at <= now < odd_at + (1.2 if twice else 0.6):
                    quest = odd
                called = watch.look(now, Kind.GUIDE, quest) or called
                now += 0.6
            return called

        self.assertTrue(reads(story.STALL_CALL - 10, "前往旅舘X", twice=False))  # one odd read
        self.assertFalse(reads(story.STALL_CALL - 10, "找到村长", twice=True))

    def test_a_battle_gets_longer(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(watch, [Kind.BATTLE], story.STALL_CALL + 60)
        self.assertEqual([], calls)
        calls, _now = self.feed(watch, [Kind.BATTLE], story.BATTLE_STALL_CALL + 5)
        self.assertEqual(1, len(calls))

    def test_a_wait_for_the_player_is_not_counted(self):
        watch = story.ProgressWatch()
        calls, _now = self.feed(watch, [Kind.MANUAL], story.STALL_CALL * 3, waiting=True)
        self.assertEqual([], calls)

    def test_a_pause_in_between_starts_over(self):
        watch = story.ProgressWatch()
        self.feed(watch, [Kind.FIELD], story.STALL_CALL - 30)
        # Paused for ten minutes (the loop sleeps in the pause): no call at once.
        self.assertFalse(watch.look(story.STALL_CALL + 600, Kind.FIELD))
        self.assertFalse(watch.stalled)


class StoryLoopTest(unittest.TestCase):
    """The whole 推剧情 loop on a screen whose picture never stands still."""

    def setUp(self):
        own_settings(self)

    def run_on(self, kinds, seconds, moved=True):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        calls, waiting = [], []

        def sleep(sec):
            clock["t"] += sec

        def frame():
            if clock["t"] > seconds:
                raise Stop
            clock["t"] += 0.1
            return BLACK

        def read(_small, _boxes):
            kind = kinds(clock["t"])
            return screen.Reading(kind, (100, 100), "")

        def call(_task, message):
            calls.append((clock["t"], message))

        for name, value in {
            "capture_frame": frame, "sleep": sleep, "_reference_boxes": lambda *a: [], "info_set": lambda *a: None,
            "log_info": lambda *a, **k: None, "log_warning": lambda *a, **k: None, "_test_shot": lambda *a: None,
            "_home_confirmation_ok": lambda *a: False, "pause": lambda: None,
            "tap_key": lambda key, *a: True, "_key": lambda code, label: True,
            "_click_reference": lambda *a, **k: None, "_in_clone": lambda: False,
        }.items():
            setattr(task, name, value)
        real_look = story.ProgressWatch.look

        def look(watch, *args, **kwargs):
            answer = real_look(watch, *args, **kwargs)
            waiting.append((clock["t"], watch.stalled))
            return answer

        with mock.patch.object(screen, "read_pictures", return_value=None), mock.patch.object(screen, "read", read), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]), \
                mock.patch.object(screen, "moved", return_value=moved), \
                mock.patch.object(screen, "party_walking", return_value=False), \
                mock.patch.object(story.ProgressWatch, "look", look), \
                mock.patch.object(player_call, "call", call):
            with self.assertRaises(Stop):
                task.run_state()
        self.stalls = waiting
        return task, calls

    def test_a_field_with_falling_snow_calls_the_player_once(self):
        _task, calls = self.run_on(lambda _t: Kind.FIELD, story.STALL_CALL + 120)
        self.assertEqual(1, len(calls))
        at, message = calls[0]
        self.assertGreaterEqual(at, story.STALL_CALL)
        self.assertIn("没有进展", message)
        self.assertIn(Kind.FIELD.value, message)

    def test_the_card_goes_once_the_story_moves(self):
        def kinds(now):
            return Kind.FIELD if now < story.STALL_CALL + 20 else Kind.GUIDE

        _task, calls = self.run_on(kinds, story.STALL_CALL + 30)
        self.assertEqual(1, len(calls))
        self.assertTrue(any(stalled for at, stalled in self.stalls if at < story.STALL_CALL + 20))
        self.assertFalse(self.stalls[-1][1])  # GUIDE: moved on, waiting_for_player drops

    def test_a_battle_the_player_fights_is_left_alone_for_long(self):
        _task, calls = self.run_on(lambda _t: Kind.BATTLE, story.BATTLE_STALL_CALL - 10)
        self.assertEqual([], calls)

    def test_a_loading_screen_that_never_ends_calls(self):
        _task, calls = self.run_on(lambda _t: Kind.LOADING, story.STALL_CALL + 30)
        self.assertEqual(1, len(calls))


class EveryWaitIsACallTest(unittest.TestCase):
    """No wait for the player is left with a plain toast (no sound, no card)."""

    def test_story_waits_all_go_through_the_call(self):
        source = (ROOT / "src" / "tasks" / "MainStoryTask.py").read_text(encoding="utf-8")
        plain = re.findall(r"log_warning\([^)]*notify=True", source, re.S)
        self.assertEqual([], plain)
        self.assertGreaterEqual(source.count("self._call_player("), 8)

    def test_a_call_is_a_warning_and_a_titled_toast(self):
        task = mock.Mock()
        player_call.call(task, "推剧情：战斗输了")
        task.log_warning.assert_called_once_with("推剧情：战斗输了")
        task.notification.assert_called_once_with("推剧情：战斗输了", title=player_call.CALL_TITLE, tray=True)

    def test_the_stall_message_says_where_in_the_clone(self):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        task.info_set = mock.Mock()
        task._call_player = mock.Mock()
        task._in_clone = mock.Mock(return_value=True)
        task._call_stalled(Kind.FIELD, "1 分钟")
        self.assertIn("桌面分身", task._call_player.call_args.args[0])
        self.assertIn("1 分钟没有进展", task._call_player.call_args.args[0])
        task._in_clone = mock.Mock(return_value=False)
        task._call_stalled(Kind.FIELD, "30 秒")
        self.assertNotIn("桌面分身", task._call_player.call_args.args[0])

    def test_finished_notices_are_no_call(self):
        self.assertFalse(player_call.is_call(None))
        self.assertFalse(player_call.is_call("桌面分身"))
        self.assertTrue(player_call.is_call(player_call.CALL_TITLE))


class LeoThresholdsTest(unittest.TestCase):
    def setUp(self):
        own_settings(self)

    def test_one_minute_and_three_in_a_battle(self):
        """Leo 2026-12-03 「改成1分鐘 3分鐘」."""
        self.assertEqual(60.0, story.STALL_CALL)
        self.assertEqual(60, player_call.stall_seconds())
        self.assertEqual(180.0, story.BATTLE_STALL_CALL)

    def test_the_player_sets_30_s_to_2_min(self):
        """Leo 「1分鐘開放讓用戶設定30秒到2分鐘」."""
        for asked, kept in ((30, 30), (90, 90), (120, 120), (10, 30), (600, 120)):
            player_call.set_stall_seconds(asked)
            self.assertEqual(kept, player_call.stall_seconds())

    def test_the_watch_follows_the_setting(self):
        for seconds in (30, 90, 120):
            player_call.set_stall_seconds(seconds)
            watch = story.ProgressWatch()
            called_at = None
            now = 0.0
            while now < 200 and called_at is None:
                if watch.look(now, Kind.FIELD):
                    called_at = now
                now += 0.6
            self.assertIsNotNone(called_at, seconds)
            self.assertGreaterEqual(called_at, seconds)
            self.assertLess(called_at, seconds + 1)
        player_call.set_stall_seconds(30)
        watch = story.ProgressWatch()
        now = 0.0
        while now < story.BATTLE_STALL_CALL - 5:
            self.assertFalse(watch.look(now, Kind.BATTLE))  # a battle stays at 3 minutes
            now += 0.6

    def test_the_message_says_how_long(self):
        watch = story.ProgressWatch()
        watch.look(0.0, Kind.FIELD)
        self.assertEqual("30 秒", watch.waited(30.2))
        self.assertEqual("1 分钟", watch.waited(60.0))
        self.assertEqual("1 分 30 秒", watch.waited(90.0))


class SoundTest(unittest.TestCase):
    def setUp(self):
        self.folder = own_settings(self)
    def test_the_sound_ships_and_is_short(self):
        self.assertTrue(player_call.SOUND.is_file())
        self.assertTrue(str(player_call.SOUND.relative_to(ROOT)).startswith("assets"))
        with wave.open(str(player_call.SOUND)) as sound:
            seconds = sound.getnframes() / sound.getframerate()
        self.assertLess(seconds, 2.0)
        self.assertGreater(seconds, 0.3)

    def test_the_volume_is_kept_and_kept_in_range(self):
        self.assertEqual(player_call.DEFAULT_VOLUME, player_call.volume())
        player_call.set_volume(35)
        self.assertEqual(35, player_call.volume())
        player_call.set_volume(250)
        self.assertEqual(100, player_call.volume())
        player_call.set_volume(-3)
        self.assertEqual(0, player_call.volume())

    def test_a_lower_volume_is_a_quieter_file(self):
        def peak(path):
            with wave.open(str(path)) as sound:
                return int(np.abs(np.frombuffer(sound.readframes(sound.getnframes()), "<i2")).max())

        full = peak(player_call.sound_at(100, self.folder))
        half = player_call.sound_at(50, self.folder)
        self.assertNotEqual(player_call.SOUND, half)
        self.assertLess(peak(half), full * 0.3)
        self.assertGreater(peak(half), 0)
        self.assertEqual(half, player_call.sound_at(50, self.folder))  # made once

    def test_volume_zero_plays_nothing_not_even_the_beep(self):
        fake = SimpleNamespace(
            SND_FILENAME=0x20000, SND_ASYNC=0x1, SND_NODEFAULT=0x2, MB_ICONEXCLAMATION=0x30,
            PlaySound=mock.Mock(), MessageBeep=mock.Mock(),
        )
        player_call.set_volume(0)
        with mock.patch.object(player_call.sys, "platform", "win32"), mock.patch.dict("sys.modules", {"winsound": fake}):
            self.assertFalse(player_call.play_sound())
        fake.PlaySound.assert_not_called()
        fake.MessageBeep.assert_not_called()

    def test_sound_off_plays_nothing_but_preview_still_plays(self):
        fake = SimpleNamespace(
            SND_FILENAME=0x20000, SND_ASYNC=0x1, SND_NODEFAULT=0x2, MB_ICONEXCLAMATION=0x30,
            PlaySound=mock.Mock(), MessageBeep=mock.Mock(),
        )
        player_call.set_sound_on(False)
        with mock.patch.object(player_call.sys, "platform", "win32"), mock.patch.dict("sys.modules", {"winsound": fake}), \
                mock.patch.object(player_call, "sound_at", return_value=player_call.SOUND):
            self.assertFalse(player_call.play_sound())
            fake.PlaySound.assert_not_called()
            fake.MessageBeep.assert_not_called()
            self.assertTrue(player_call.play_sound(60))  # 试听

    def test_the_sound_does_not_wait(self):
        fake = SimpleNamespace(
            SND_FILENAME=0x20000, SND_ASYNC=0x1, SND_NODEFAULT=0x2, MB_ICONEXCLAMATION=0x30,
            PlaySound=mock.Mock(), MessageBeep=mock.Mock(),
        )
        with mock.patch.object(player_call.sys, "platform", "win32"), mock.patch.dict("sys.modules", {"winsound": fake}):
            self.assertTrue(player_call.play_sound())
        flags = fake.PlaySound.call_args.args[1]
        self.assertTrue(flags & fake.SND_ASYNC)
        fake.MessageBeep.assert_not_called()

    def test_a_broken_sound_falls_back_to_the_windows_beep(self):
        fake = SimpleNamespace(
            SND_FILENAME=0x20000, SND_ASYNC=0x1, SND_NODEFAULT=0x2, MB_ICONEXCLAMATION=0x30,
            PlaySound=mock.Mock(side_effect=RuntimeError("no device")), MessageBeep=mock.Mock(),
        )
        with mock.patch.object(player_call.sys, "platform", "win32"), mock.patch.dict("sys.modules", {"winsound": fake}):
            self.assertTrue(player_call.play_sound())
        fake.MessageBeep.assert_called_once()


class FakeCard:
    def __init__(self):
        self.visible = False
        self.shown = []

    def set_call(self, title, message):
        self.shown.append((title, message))

    def show_card(self):
        self.visible = True

    def isVisible(self):
        return self.visible

    def hide(self):
        self.visible = False


class CallsTest(unittest.TestCase):
    def setUp(self):
        own_settings(self)
        self.clock = {"t": 100.0}
        self.rings = []
        self.cards = []

        def make():
            card = FakeCard()
            self.cards.append(card)
            return card

        self.calls = player_call_card.Calls(
            None, make_card=make, sound=lambda: self.rings.append(self.clock["t"]), clock=lambda: self.clock["t"]
        )
        patch = mock.patch.object(player_call_card.clone_desktop, "in_clone", return_value=False)
        patch.start()
        self.addCleanup(patch.stop)
        self.task = SimpleNamespace(paused=False, waiting_for_player=True)
        patch = mock.patch.object(player_call_card.data, "current_task", side_effect=lambda: self.task)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(player_call_card.shiboken6, "isValid", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_call_rings_and_shows_the_card(self):
        self.calls.on_notification("推剧情：战斗输了", player_call.CALL_TITLE, False, True, None, None, [])
        self.assertEqual(1, len(self.rings))
        self.assertTrue(self.cards[0].visible)
        self.assertEqual("推剧情：战斗输了", self.cards[0].shown[-1][1])

    def test_other_notices_neither_ring_nor_show(self):
        self.calls.on_notification("一键日常完成", None, False, True)
        self.calls.on_notification("Pause Success.", player_call.CALL_TITLE, False, False)
        self.assertEqual([], self.rings)
        self.assertEqual([], self.cards)

    def test_the_tool_in_the_clone_leaves_it_to_the_one_outside(self):
        with mock.patch.object(player_call_card.clone_desktop, "in_clone", return_value=True):
            self.calls.on_notification("推剧情：战斗输了", player_call.CALL_TITLE, False, True)
        self.assertEqual([], self.rings)

    def test_calls_close_together_ring_once(self):
        self.calls.call("a")
        self.clock["t"] += 3
        self.calls.call("b")
        self.assertEqual(1, len(self.rings))
        self.assertEqual("b", self.cards[0].shown[-1][1])
        self.clock["t"] += player_call_card.SOUND_GAP_S
        self.calls.call("c")
        self.assertEqual(2, len(self.rings))

    def test_the_card_stays_while_the_run_waits_and_goes_after(self):
        self.calls.call("推剧情：要你自己做")
        self.clock["t"] += player_call_card.SETTLE_S + 1
        self.calls.tick()
        self.assertTrue(self.cards[0].visible)
        self.task.waiting_for_player = False
        self.calls.tick()
        self.assertFalse(self.cards[0].visible)

    def test_a_pause_keeps_it_and_continue_closes_it(self):
        self.task = SimpleNamespace(paused=True, waiting_for_player=False)
        self.calls.call("推剧情：卡住了")
        self.clock["t"] += player_call_card.SETTLE_S + 1
        self.calls.tick()
        self.assertTrue(self.cards[0].visible)
        self.task.paused = False
        self.calls.tick()
        self.assertFalse(self.cards[0].visible)

    def test_not_closed_before_the_run_marks_its_wait(self):
        self.task = None
        self.calls.call("推剧情：战斗输了")
        self.calls.tick()
        self.assertTrue(self.cards[0].visible)

    def test_card_turned_off_still_rings_but_shows_no_card(self):
        """Leo 「卡片一樣要可以隱藏」: the sound and the toast stay."""
        player_call.set_card_on(False)
        self.calls.call("推剧情：战斗输了")
        self.assertEqual(1, len(self.rings))
        self.assertEqual([], self.cards)
        player_call.set_card_on(True)  # 「設定裡可以開回來」
        self.clock["t"] += player_call_card.SOUND_GAP_S
        self.calls.call("推剧情：战斗输了")
        self.assertTrue(self.cards[0].visible)

    def test_a_clone_call_follows_the_clone_status(self):
        status = {"running": True, "paused": False, "waiting": True}
        with mock.patch.object(player_call_card.clone_desktop, "read_status", side_effect=lambda _age: status):
            self.calls.call("推剧情：看到主页", from_clone=True)
            self.assertIn("·", self.cards[0].shown[-1][0])
            self.clock["t"] += player_call_card.SETTLE_S + 1
            self.calls.tick()
            self.assertTrue(self.cards[0].visible)
            status["waiting"] = False
            self.calls.tick()
            self.assertFalse(self.cards[0].visible)


class CallFromRunThreadTest(unittest.TestCase):
    def test_the_card_is_made_on_the_window_thread(self):
        """A run calls from its own thread; a widget made there would crash."""
        import threading

        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        made_on = []

        def make():
            made_on.append(threading.current_thread())
            return FakeCard()

        calls = player_call_card.Calls(None, make_card=make, sound=lambda: None)
        self.addCleanup(calls.deleteLater)
        with mock.patch.object(player_call_card.clone_desktop, "in_clone", return_value=False), \
                mock.patch.object(player_call_card.shiboken6, "isValid", return_value=True):
            run = threading.Thread(
                target=calls.on_notification, args=("推剧情：战斗输了", player_call.CALL_TITLE, False, True)
            )
            run.start()
            run.join()
            self.assertEqual([], made_on)  # not made on the run's thread
            for _ in range(20):
                QCoreApplication.processEvents()
                app.processEvents()
        self.assertEqual([threading.main_thread()], made_on)


class CloneRelayTest(unittest.TestCase):
    def setUp(self):
        with clone_flow._notices_lock:
            clone_flow._notices.clear()
        clone_flow._notice_watch["since"] = time.time() - 5
        for patch in (
            mock.patch.object(clone_flow.clone_desktop, "in_clone", return_value=False),
            mock.patch.object(player_call_card, "call_from_clone"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(lambda: clone_flow._notice_watch.update(since=None))

    def relay(self, title):
        status = {"notices": [{"at": time.time(), "message": "推剧情：看到主页", "title": title, "error": False}]}
        window = mock.Mock()
        with mock.patch.object(clone_flow.clone_desktop, "read_status", return_value=status):
            clone_flow.relay_notices(window)
        return window

    def test_a_call_from_the_clone_rings_and_shows_the_card_here(self):
        window = self.relay(player_call.CALL_TITLE)
        player_call_card.call_from_clone.assert_called_once_with("推剧情：看到主页")
        self.assertIn("·", window.show_notification.call_args.args[1])

    def test_a_plain_clone_notice_stays_a_toast(self):
        window = self.relay("")
        player_call_card.call_from_clone.assert_not_called()
        window.show_notification.assert_called_once()

    def test_the_clone_publishes_its_wait(self):
        source = (ROOT / "src" / "ui" / "shell" / "clone_flow.py").read_text(encoding="utf-8")
        self.assertIn('"waiting": bool(getattr(current, "waiting_for_player", False))', source)


class CardTest(unittest.TestCase):
    def setUp(self):
        own_settings(self)

    def test_dont_show_again_turns_the_card_off(self):
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        card = player_call_card.CallCard()
        self.addCleanup(card.deleteLater)
        card.set_call("需要你操作", "推剧情：战斗输了")
        card.show_card()
        app.processEvents()
        card.hide_button.click()
        self.assertFalse(card.isVisible())
        self.assertFalse(player_call.card_on())

    def test_the_real_card_shows_and_says_the_message(self):
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        card = player_call_card.CallCard()
        self.addCleanup(card.deleteLater)
        card.set_call("需要你操作", "推剧情：游戏说这一步无法自动进行，要你自己做。做完会自动接着推。")
        card.show_card()
        app.processEvents()
        self.assertTrue(card.isVisible())
        self.assertGreater(card.height(), 80)
        self.assertIn("无法自动进行", card.body.text())
        card.ok_button.click()
        self.assertFalse(card.isVisible())
        self.assertTrue(card.dismissed)


class StoryPageSettingsTest(unittest.TestCase):
    """Leo 「提示音要在推劇情設定頁讓用戶試聽 調音量」「設定裡可以開回來」."""

    def setUp(self):
        own_settings(self)
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])
        from src.ui.shell import story_page

        self.story_page = story_page

    def test_the_slider_sets_the_volume_and_preview_plays_it(self):
        card = self.story_page.CallSoundCard()
        self.addCleanup(card.deleteLater)
        self.assertEqual(player_call.DEFAULT_VOLUME, card.slider.value())
        card.slider.setValue(40)
        self.assertEqual(40, player_call.volume())
        with mock.patch.object(player_call, "play_sound") as play:
            card.listen.click()
        play.assert_called_once_with(40)

    def test_zero_is_off_and_preview_is_greyed(self):
        card = self.story_page.CallSoundCard()
        self.addCleanup(card.deleteLater)
        card.slider.setValue(0)
        self.assertEqual(0, player_call.volume())
        self.assertFalse(card.listen.isEnabled())

    def test_the_sound_switch_turns_it_off_and_back(self):
        """Leo 「設定頁可以選擇要不要跳出 要不要聲音」."""
        card = self.story_page.CallSoundCard()
        self.addCleanup(card.deleteLater)
        self.assertTrue(card.toggle.isChecked())
        card.toggle.setChecked(False)
        self.assertFalse(player_call.sound_on())
        self.assertFalse(card.slider.isEnabled())
        self.assertFalse(card.listen.isEnabled())
        self.assertEqual(player_call.DEFAULT_VOLUME, player_call.volume())  # the volume is kept
        card.toggle.setChecked(True)
        self.assertTrue(player_call.sound_on())
        self.assertTrue(card.listen.isEnabled())

    def test_the_card_switch_brings_a_hidden_card_back(self):
        player_call.set_card_on(False)
        card = self.story_page.CallCardCard()
        self.addCleanup(card.deleteLater)
        self.assertFalse(card.toggle.isChecked())
        card.toggle.setChecked(True)
        self.assertTrue(player_call.card_on())

    def test_the_stall_slider_is_30_to_120_seconds(self):
        card = self.story_page.StallCard()
        self.addCleanup(card.deleteLater)
        self.assertEqual((30, 120), (card.slider.minimum(), card.slider.maximum()))
        self.assertEqual(60, card.slider.value())
        card.slider.setValue(90)
        self.assertEqual(90, player_call.stall_seconds())

    def test_the_page_has_both(self):
        page = self.story_page.StoryPage()
        self.addCleanup(page.deleteLater)
        self.assertIsInstance(page.sound_card, self.story_page.CallSoundCard)
        self.assertIsInstance(page.call_card, self.story_page.CallCardCard)
        player_call.set_card_on(False)
        page.refresh()
        self.assertFalse(page.call_card.toggle.isChecked())


if __name__ == "__main__":
    unittest.main()
