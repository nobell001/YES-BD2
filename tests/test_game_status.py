"""The status bar on top of the game (YES-BD2 #60, Leo 2026-10-28).

「不要干擾到辨識和判定」: the bar must never count as a window covering the
game, and it stays off unless the player turns it on.
"""

import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest import mock

from src.tasks import run_report
from src.ui.shell import game_status, hotkeys
from src.utils import game_status_bar


def _report(current="b", states=("done", "run", "wait")):
    rows = [
        {"key": key, "name": name, "state": state, "note": ""}
        for key, name, state in zip("abc", ("广场女神像", "每日跑图", "每日跑商"), states)
    ]
    return {"label": "一键完成日常", "started": 1000.0, "current": current, "rows": rows}


class _Task:
    name = "每日跑图"
    paused = False
    enabled = True

    def __init__(self, info=None):
        self.info = info or {}


class RunningLineTest(unittest.TestCase):
    def test_batch_shows_item_step_log_and_count(self):
        child = _Task({"当前阶段": "每日跑图：第 13 章", "Log": "战斗区域 2：压制"})
        status = game_status.running_status(_report(), None, child, False, False, 1000.0 + 768)
        self.assertEqual(status.tone, game_status.RUN)
        self.assertEqual(status.title, "每日跑图 · 第 13 章")
        self.assertEqual(status.detail, "战斗区域 2：压制")
        self.assertEqual(status.clock, "12:48")
        self.assertEqual(status.count, "第 2 / 3 项")
        self.assertAlmostEqual(status.progress, 1 / 3)

    def test_keys_come_from_the_settings(self):
        # Leo 2026-10-28: the keys set in 设置, 「无」 for one turned off.
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(_report(), None, _Task(), False, False, 1100.0)
        self.assertEqual(status.buttons, (("pause", "暂停", "F9"), ("stop", "停止", "F10")))
        keys = {hotkeys.PAUSE: hotkeys.NONE, hotkeys.STOP: "F12"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(_report(), None, _Task(), False, False, 1100.0)
        self.assertEqual(status.buttons, (("pause", "暂停", "无"), ("stop", "停止", "F12")))

    def test_paused_says_the_keys(self):
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(_report(), None, _Task(), True, False, 1100.0)
        self.assertEqual(status.tone, game_status.PAUSE)
        self.assertEqual(status.title, "已暂停 · 每日跑图")
        self.assertEqual(status.buttons[0], ("pause", "继续", "F9"))

    def test_plain_task_shows_only_its_step(self):
        # Leo 2026-11-07: 推主线's bar, no repeated words, no scores or points.
        task = SimpleNamespace(
            name="推主线", status_bar_plain=True, start_time=0,
            info={"状态": "战斗中", "Log": "推主线：跳过对话（跳过图示 0.98）→ F2"},
        )
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(None, task, None, False, False, 1100.0)
            paused = game_status.running_status(None, task, None, True, False, 1100.0)
        # Leo 2026-11-07 「a就好」: one capsule, the task then what it does now.
        self.assertTrue(status.compact)
        self.assertEqual(status.title, "推主线")
        self.assertEqual(status.detail, "战斗中")
        self.assertNotIn("0.98", status.title + status.detail)
        # Leo 2026-11-07 「膠囊右邊多一個置頂的圖案」
        self.assertEqual(status.buttons, (("pause", "暂停", "F9"), ("stop", "停止", "F10"), ("pin", "置顶", ""), ("hide", "隐藏", "")))
        self.assertEqual(paused.tone, game_status.PAUSE)
        self.assertEqual(paused.detail, "已暂停 · 战斗中")
        self.assertEqual(paused.buttons[0], ("pause", "继续", "F9"))

    def test_capsule_buttons_sit_inside_the_window(self):
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        bar = game_status.StatusBar()
        bar.set_status(
            game_status.Status(
                game_status.RUN, "推主线", "自动寻路", "03:12",
                buttons=(("pause", "暂停", "F9"), ("stop", "停止", "F10")), compact=True,
            )
        )
        area = QRect(0, 0, 1920, 1080)
        bar.place(area, game_status.font_px(area))
        bar.grab()  # paints, which lays out the buttons the mouse can press
        self.assertEqual([action for action, _rect in bar._button_rects], ["pause", "stop"])
        inside = bar.rect()
        for _action, rect in bar._button_rects:
            self.assertTrue(inside.contains(rect.toRect()), rect)
        self.assertLess(bar.height(), 100)  # one line, not the old card

    def _capsule(self):
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(game_status_bar, "SETTINGS_FILE", Path(folder.name) / "bar.json")
        patch.start()
        self.addCleanup(patch.stop)
        bar = game_status.StatusBar()
        bar.set_status(
            game_status.Status(
                game_status.RUN, "推主线", "自动寻路", "03:12",
                buttons=(("pause", "暂停", "F9"), ("stop", "停止", "F10")) + game_status.PIN_BUTTON, compact=True,
            )
        )
        area = QRect(0, 0, 1920, 1080)
        bar.place(area, game_status.font_px(area))
        bar.grab()
        return bar, area

    def test_capsule_keeps_one_length(self):
        # Leo 2026-11-07 「膠囊不要一直改變長度」
        bar, area = self._capsule()
        widths = set()
        for step in ("开始", "战斗中", "等你做完这一步", "商店或花费页面，已暂停", ""):
            bar.set_status(game_status.Status(
                game_status.RUN, "推主线", step, "03:12",
                buttons=(("pause", "暂停", "F9"), ("stop", "停止", "F10")) + game_status.PIN_BUTTON, compact=True,
            ))
            bar.place(area, game_status.font_px(area))
            widths.add(bar.width())
        self.assertEqual(len(widths), 1, widths)

    def test_waiting_for_the_player_flashes_in_its_own_colour(self):
        # Leo 2026-11-07 「要玩家手動時膠囊要稍微閃一下 且字體用不同顏色」
        task = SimpleNamespace(name="推主线", status_bar_plain=True, start_time=0, info={"状态": "等你做完这一步"})
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(None, task, None, False, False, 1100.0)
        self.assertEqual(status.tone, game_status.WAIT)
        bar, _area = self._capsule()
        self.assertEqual(bar.flash_level(), 0.0)
        bar.set_status(status)
        self.assertIsNotNone(bar._flash_at)
        bar._flash_at -= game_status.FLASH_MS / 6000  # half way into the first pulse
        self.assertGreater(bar.flash_level(), 0.5)
        bar.grab()  # paints the glow
        bar._flash_at -= game_status.FLASH_MS / 1000
        self.assertEqual(bar.flash_level(), 0.0)

    def test_a_lost_battle_flashes_like_a_manual_step(self):
        # Leo 2026-11-07 「戰鬥失敗的話也要在膠囊提醒」
        task = SimpleNamespace(
            name="推剧情", status_bar_plain=True, start_time=0, waiting_for_player=True,
            info={"状态": "战斗失败"},
        )
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(None, task, None, False, False, 1100.0)
        self.assertEqual(status.tone, game_status.WAIT)
        self.assertEqual(status.detail, "战斗失败")
        bar, _area = self._capsule()
        bar.set_status(status)
        self.assertIsNotNone(bar._flash_at)

    def test_quick_skip_steps_are_not_shown(self):
        # Leo 2026-11-07 「跳過對話 跳過對話確認 膠囊不用顯示出來」
        task = SimpleNamespace(name="推主线", status_bar_plain=True, start_time=0, info={"状态": "自动移动中"})
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            first = game_status.running_status(None, task, None, False, False, 1100.0)
            task.info["状态"] = "跳过对话"
            skip = game_status.running_status(None, task, None, False, False, 1101.0)
            task.info["状态"] = "跳过对话确认"
            confirm = game_status.running_status(None, task, None, False, False, 1102.0)
            # 「不要跳等鼠標停下」
            task.info["状态"] = "等鼠标停下"
            mouse = game_status.running_status(None, task, None, False, False, 1103.0)
        self.assertEqual(mouse.detail, "自动移动中")
        self.assertEqual(first.detail, "自动移动中")
        self.assertEqual(skip.detail, "自动移动中")
        self.assertEqual(confirm.detail, "自动移动中")

    def test_capsule_has_the_pin_button(self):
        bar, _area = self._capsule()
        self.assertEqual([action for action, _rect in bar._button_rects], ["pause", "stop", "pin", "hide"])
        for _action, rect in bar._button_rects:
            self.assertTrue(bar.rect().contains(rect.toRect()), rect)

    def test_dragged_off_the_game_it_stays_on_it_unless_pinned(self):
        # Leo 2026-11-07 「膠囊要可以拖動」; without 置顶 it is kept on the game.
        from PySide6.QtCore import QPoint

        bar, area = self._capsule()
        self.assertTrue(bar.pinned)  # Leo 2026-11-07 「預設膠囊置頂」
        bar.pinned = False
        bar.offset = QPoint(5000, 40)
        bar.place(area, game_status.font_px(area))
        card_right = bar.geometry().right() - game_status.SHADOW
        self.assertLessEqual(card_right, area.right() + 1)
        self.assertEqual(bar.y(), bar._home.y() + 40)
        # 置顶 「也可以蓋住瀏覽器」: it may sit anywhere.
        bar.pinned = True
        bar.offset = QPoint(5000, 40)
        bar.place(area, game_status.font_px(area))
        self.assertEqual(bar.x(), bar._home.x() + 5000)

    def test_unpinning_flies_it_back_onto_the_game(self):
        # 「取消置頂 就做個小動畫提示膠囊回遊戲了」
        from PySide6.QtCore import QPoint

        bar, area = self._capsule()
        bar.pinned = True
        bar.offset = QPoint(3000, 0)
        bar.place(area, game_status.font_px(area))
        with mock.patch.object(bar, "isVisible", return_value=True):
            bar.set_pinned(False)
        self.assertIsNotNone(bar._slide)
        end = bar._slide.endValue()
        self.assertLessEqual(end.x() + bar.width() - game_status.SHADOW, area.right() + 1)
        self.assertFalse(game_status_bar.pinned())
        self.assertEqual(game_status_bar.offset(), (bar.offset.x(), bar.offset.y()))

    def test_stopping(self):
        status = game_status.running_status(_report(), None, _Task(), False, True, 1100.0)
        self.assertEqual(status.tone, game_status.STOP)
        self.assertEqual(status.detail, "正在收尾，请稍等")


class EndLineTest(unittest.TestCase):
    def test_failed_item_gives_its_reason(self):
        report = _report(None, ("done", "fail", "done"))
        report["rows"][1]["note"] = "第 13 章找不到传送阵"
        report.update(finished=1000.0 + 2465, ended=run_report.ENDED_DONE)
        status = game_status.finished_status(report, "", None, 3500.0)
        self.assertEqual(status.tone, game_status.FAIL)
        self.assertEqual(status.title, "跑完：完成 2 · 失败 1")
        self.assertEqual(status.detail, "每日跑图 · 第 13 章找不到传送阵")
        self.assertEqual(status.clock, "41:05")
        self.assertEqual(status.count, "2 / 3 项")

    def test_all_done(self):
        report = _report(None, ("done", "done", "skip"))
        report.update(finished=1060.0, ended=run_report.ENDED_DONE)
        status = game_status.finished_status(report, "", None, 1100.0)
        self.assertEqual(status.tone, game_status.DONE)
        self.assertEqual(status.title, "跑完：完成 2 · 跳过 1")

    def test_one_task_alone(self):
        status = game_status.finished_status(None, "每日跑商", 1000.0, 1062.0)
        self.assertEqual((status.tone, status.title, status.clock), (game_status.DONE, "跑完 · 每日跑商", "1:02"))


class SettingTest(unittest.TestCase):
    def test_off_until_turned_on(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "configs" / "game_status_bar.json"
            with mock.patch.object(game_status_bar, "SETTINGS_FILE", path):
                self.assertFalse(game_status_bar.enabled())
                game_status_bar.set_enabled(True)
                self.assertTrue(game_status_bar.enabled())
                game_status_bar.set_enabled(False)
                self.assertFalse(game_status_bar.enabled())


class StoryHideTest(unittest.TestCase):
    """Leo 2026-11-17 「過劇情功能的懸浮視窗可以隱藏嗎」: the capsule's eye hides
    推剧情's capsule; the run goes on and the page shows it again."""

    def setUp(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(game_status_bar, "SETTINGS_FILE", Path(folder.name) / "bar.json")
        patch.start()
        self.addCleanup(patch.stop)

    def _watch(self, task):
        from PySide6.QtCore import QRect

        watch = game_status.Watch(None)
        watch._timer.stop()
        status = game_status.Status(game_status.RUN, "推剧情", "自动移动中", "01:00",
                                    buttons=game_status.buttons(False) + game_status.PIN_BUTTON, compact=True)
        patches = (
            mock.patch.object(game_status.data, "busy", return_value=True),
            mock.patch.object(game_status.data, "current_task", return_value=task),
            mock.patch.object(watch, "_status", return_value=status),
            mock.patch.object(game_status, "game_area_why", return_value=(QRect(0, 0, 1920, 1080), "")),
            mock.patch.object(game_status.data, "og", return_value=None),
            mock.patch.object(game_status.StatusBar, "prepare", return_value=True),
        )
        for each in patches:
            each.start()
            self.addCleanup(each.stop)
        return watch

    def test_shown_by_default_even_with_the_setting_off(self):
        self.assertTrue(game_status_bar.story_shown())
        self.assertFalse(game_status_bar.enabled())
        watch = self._watch(SimpleNamespace(status_bar_always=True, enabled=True, paused=False))
        watch.tick()
        self.assertTrue(watch.bar.isVisible())

    def test_eye_hides_it_and_the_run_is_not_touched(self):
        task = SimpleNamespace(status_bar_always=True, enabled=True, paused=False)
        keys = []
        watch = self._watch(task)
        watch._on_key = keys.append
        watch.tick()
        watch._on_press(game_status.HIDE)
        self.assertFalse(game_status_bar.story_shown())
        self.assertFalse(watch.bar.isVisible())
        self.assertEqual(keys, [])  # no pause, no stop
        self.assertTrue(task.enabled)
        watch.tick()
        self.assertFalse(watch.bar.isVisible())
        game_status_bar.set_story_shown(True)  # the 推剧情 page's switch
        watch.tick()
        self.assertTrue(watch.bar.isVisible())

    def test_other_tasks_keep_the_settings_switch(self):
        game_status_bar.set_story_shown(False)
        game_status_bar.set_enabled(True)
        watch = self._watch(SimpleNamespace(enabled=True, paused=False))
        watch.tick()
        self.assertTrue(watch.bar.isVisible())


class GachaCapsuleTest(unittest.TestCase):
    """无限抽抽乐's capsule (Leo 2026-12-04): only 「抽取中」 and, when it got
    what the player asked for, 「抽取完成」; its own eye and page switch."""

    def setUp(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(game_status_bar, "SETTINGS_FILE", Path(folder.name) / "bar.json")
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def _task(got_it=False):
        return SimpleNamespace(
            name="无限抽抽乐", start_time=1000.0, enabled=True, paused=False,
            status_bar_always=True, status_bar_plain=True, status_bar_key=game_status_bar.GACHA_KEY,
            status_bar_linger=1800.0, info={"状态": "无限抽抽乐：第 3 次结果 SSR 1 张"},
            status_bar_step=lambda: "抽取中", status_bar_end=lambda: "抽取完成" if got_it else None,
        )

    def _statuses(self, task, now=1060.0):
        """The bar during the run, then just after it ended."""
        watch = game_status.Watch(None)
        watch._timer.stop()
        with mock.patch.object(game_status.run_report, "active", return_value=None), \
                mock.patch.object(game_status.data, "busy", return_value=True), \
                mock.patch.object(game_status.data, "current_task", return_value=task):
            running = watch._status(now)
        with mock.patch.object(game_status.run_report, "active", return_value=None), \
                mock.patch.object(game_status.data, "busy", return_value=False), \
                mock.patch.object(game_status.data, "current_task", return_value=None):
            ended = watch._status(now + 1)
            later = watch._status(now + 600)
        return running, ended, later

    def test_running_says_only_drawing(self):
        running, _ended, _later = self._statuses(self._task())
        self.assertTrue(running.compact)
        self.assertEqual("抽取中", running.detail)

    def test_done_only_when_it_got_what_was_asked(self):
        _running, ended, later = self._statuses(self._task(got_it=True))
        self.assertEqual("抽取完成", ended.detail)
        self.assertEqual("抽取完成", later.detail)  # stays until the player moves on
        _running, ended, _later = self._statuses(self._task(got_it=False))
        self.assertIsNone(ended)  # stopped for the limit / stuck: no 「完成」

    def test_its_eye_hides_only_its_own_capsule(self):
        self.assertTrue(game_status_bar.shown(game_status_bar.GACHA_KEY))
        game_status_bar.set_shown(game_status_bar.GACHA_KEY, False)
        self.assertFalse(game_status_bar.shown(game_status_bar.GACHA_KEY))
        self.assertTrue(game_status_bar.story_shown())  # 推剧情's stays

    def test_the_real_task_words(self):
        from src.tasks import InfiniteGachaTask as task_file

        task = object.__new__(task_file.InfiniteGachaTask)
        task.got_it = False
        self.assertEqual("抽取中", task.status_bar_step())
        self.assertIsNone(task.status_bar_end())
        task.got_it = True
        self.assertEqual("抽取完成", task.status_bar_end())
        self.assertEqual(game_status_bar.GACHA_KEY, task.status_bar_key)
        self.assertTrue(task.status_bar_always and task.status_bar_plain)


class LooksThroughBarTest(unittest.TestCase):
    """「游戏被遮住」 and the takeover check never stop at the bar."""

    BAR, GAME, OTHER = 0xB0, 0x60, 0x70

    def _gui(self, under_point):
        gui = mock.MagicMock()
        gui.WindowFromPoint.return_value = under_point
        gui.GetAncestor.side_effect = lambda hwnd, _flag: hwnd
        below = {self.BAR: self.OTHER, self.OTHER: self.GAME, self.GAME: 0}
        gui.GetWindow.side_effect = lambda hwnd, _flag: below[hwnd]
        gui.IsWindowVisible.return_value = True
        rects = {self.OTHER: (5000, 0, 5100, 100), self.GAME: (0, 0, 1920, 1080)}
        gui.GetWindowRect.side_effect = lambda hwnd: rects[hwnd]
        return gui

    def test_bar_under_point_gives_the_window_below_it(self):
        game_status_bar.register(self.BAR)
        self.addCleanup(game_status_bar.unregister, self.BAR)
        gui = self._gui(self.BAR)
        with mock.patch.dict("sys.modules", {"win32gui": gui}):
            self.assertEqual(game_status_bar.window_at((960, 80)), self.GAME)

    def test_a_live_button_is_the_bar_not_the_game(self):
        # The player pressing 暂停 on the bar is not playing the game.
        game_status_bar.register(self.BAR)
        self.addCleanup(game_status_bar.unregister, self.BAR)
        game_status_bar.set_live(self.BAR, [(900, 60, 1000, 100)])
        gui = self._gui(self.BAR)
        with mock.patch.dict("sys.modules", {"win32gui": gui}):
            self.assertEqual(game_status_bar.window_at((950, 80)), self.BAR)
            self.assertEqual(game_status_bar.window_at((800, 80)), self.GAME)

    def test_buttons_stay_off_while_the_tool_presses(self):
        game_status_bar.register(self.BAR)
        self.addCleanup(game_status_bar.unregister, self.BAR)
        game_status_bar.set_live(self.BAR, [(900, 60, 1000, 100)])
        with game_status_bar.hold_clicks():
            self.assertEqual(game_status_bar.live_rects(self.BAR), [])
            self.assertFalse(game_status_bar.set_live(self.BAR, [(900, 60, 1000, 100)]))
        self.assertTrue(game_status_bar.set_live(self.BAR, [(900, 60, 1000, 100)]))

    def test_other_windows_are_left_alone(self):
        gui = self._gui(self.OTHER)
        with mock.patch.dict("sys.modules", {"win32gui": gui}):
            self.assertEqual(game_status_bar.window_at((960, 80)), self.OTHER)


class CoveredGameTest(unittest.TestCase):
    """推主线 keeps its bar while the player uses another window, unless that
    window lies over the bar's spot (Leo 2026-11-07 「就算被蓋住也能繼續運行」)."""

    GAME, BROWSER = 0x60, 0x70

    def _gui(self, under):
        gui = mock.MagicMock()
        gui.IsWindow.return_value = True
        gui.IsIconic.return_value = False
        gui.GetForegroundWindow.return_value = self.BROWSER
        gui.GetAncestor.side_effect = lambda hwnd, _flag: hwnd
        gui.GetClientRect.return_value = (0, 0, 1920, 1080)
        gui.ClientToScreen.side_effect = lambda _hwnd, point: point
        gui.WindowFromPoint.side_effect = under
        gui.GetWindowText.return_value = "browser"
        return gui

    def _area(self, gui, covered_ok):
        with (
            mock.patch.dict("sys.modules", {"win32gui": gui}),
            mock.patch.object(game_status, "game_handles", return_value={self.GAME}),
            mock.patch.object(game_status, "native_to_qt", side_effect=lambda rect: rect),
        ):
            return game_status.game_area_why(self.GAME, covered_ok=covered_ok)

    def test_browser_on_the_other_screen_keeps_the_bar(self):
        area, _why = self._area(self._gui(lambda _point: self.GAME), covered_ok=True)
        self.assertIsNotNone(area)

    def test_window_over_the_bar_spot_hides_it(self):
        area, why = self._area(self._gui(lambda point: self.BROWSER if point[0] > 900 else self.GAME), True)
        self.assertIsNone(area)
        self.assertIn("covers", why)

    def test_other_tasks_still_need_the_game_in_front(self):
        area, why = self._area(self._gui(lambda _point: self.GAME), covered_ok=False)
        self.assertIsNone(area)
        self.assertIn("in front", why)


class PlaceTest(unittest.TestCase):
    def test_font_follows_the_game_height(self):
        from PySide6.QtCore import QRect

        self.assertEqual(game_status.font_px(QRect(0, 0, 1920, 1080)), 19)
        self.assertEqual(game_status.font_px(QRect(0, 0, 1280, 720)), 13)
        self.assertEqual(game_status.font_px(QRect(0, 0, 3840, 2160)), 24)


class UpdateNoticeTest(unittest.TestCase):
    """Leo 2026-10-28: off by default, but after the update the player is
    shown once where to turn it on."""

    def _load(self, saved):
        from types import SimpleNamespace

        from ok import BaseTask

        from src.tasks import DailyBatchTask as batch_module

        task = batch_module.DailyBatchTask(executor=SimpleNamespace(scene=None), app=SimpleNamespace())

        def load(_self):
            _self.config = {**_self.default_config, **(saved or {})}

        def read(path):
            return dict(saved or {}) if "DailyBatchTask" in str(path) else {}

        with (
            mock.patch.object(batch_module, "_read_json", side_effect=read),
            mock.patch.object(BaseTask, "load_config", load),
        ):
            task.load_config()
        return task

    def test_shown_to_players_from_before_only(self):
        from src.tasks.DailyBatchTask import STATUS_BAR_NOTICE_KEY

        self.assertFalse(self._load(None).config[STATUS_BAR_NOTICE_KEY])
        self.assertTrue(self._load({"启用": True}).config[STATUS_BAR_NOTICE_KEY])
        saved = {"启用": True, STATUS_BAR_NOTICE_KEY: False}
        self.assertFalse(self._load(saved).config[STATUS_BAR_NOTICE_KEY])

    def test_points_at_the_switch_on_settings(self):
        from types import SimpleNamespace

        from src.ui.shell import new_setting_notice

        row, item = object(), object()
        shell = mock.Mock()
        shell.pages = {"settings": SimpleNamespace(status_bar_row=row)}
        shell.sidebar.items = {"settings": item}
        first, second = new_setting_notice.status_bar_steps(shell)
        self.assertIs(item, first.target())
        second.before()
        shell.navigate.assert_called_once_with("settings")
        self.assertIs(row, second.target())
        self.assertIn(new_setting_notice.show_status_bar_notice, new_setting_notice.NOTICES)

    def test_texts_are_translated(self):
        import gettext

        from src.ui.shell import new_setting_notice

        root = Path(__file__).resolve().parents[1] / "i18n"
        for language in ("en_US", "ja_JP", "ko_KR"):
            translation = gettext.translation("ok", root, languages=[language])
            for step in new_setting_notice.status_bar_steps(mock.Mock()):
                for text in (step.title, step.body):
                    self.assertNotEqual(text, translation.gettext(text), (language, text))


class StagePickerTest(unittest.TestCase):
    """塔洛斯教材 (Leo 2026-10-28 「暫停後可以在上面切換關卡」)."""

    class Picker:
        count, current, cleared, chosen = 9, 2, {1}, None

        def pick(self, n):
            self.chosen = n

    def _paused(self):
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}
        task = _Task({"当前阶段": "第 2 关 · 第 5 回合"})
        task.name = "塔洛斯教材"
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            running = game_status.running_status(None, task, None, False, False, 1100.0)
            paused = game_status.running_status(None, task, None, True, False, 1100.0)
        return running, paused

    def test_title_has_stage_and_turn(self):
        running, _paused = self._paused()
        self.assertEqual(running.title, "塔洛斯教材 · 第 2 关 · 第 5 回合")
        self.assertIsNone(game_status.with_picker(running, self.Picker()).picker)

    def test_arrows_go_round_and_say_what_resume_does(self):
        _running, paused = self._paused()
        picker = self.Picker()
        self.assertEqual(game_status.with_picker(paused, picker).picker, (2, 9, False))
        game_status.step_stage(picker, game_status.PREV)
        status = game_status.with_picker(paused, picker)
        self.assertEqual(status.picker, (1, 9, True))
        self.assertEqual(status.detail, "按继续改打第 1 关")
        game_status.step_stage(picker, game_status.PREV)
        self.assertEqual(picker.chosen, 9)
        game_status.step_stage(picker, game_status.NEXT)
        self.assertEqual(picker.chosen, 1)

    def test_other_tasks_have_no_picker(self):
        _running, paused = self._paused()
        self.assertIsNone(game_status.with_picker(paused, None).picker)


class ButtonLookTest(unittest.TestCase):
    """Leo 2026-10-28 「暫停 停止 不用寫中文 用圖示即可」: the buttons show their
    icon and key, never the word."""

    def _drawn(self, paused: bool) -> tuple[list[str], list[str]]:
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])
        keys = {hotkeys.PAUSE: "F9", hotkeys.STOP: hotkeys.NONE}
        with mock.patch.object(hotkeys, "keys", return_value=keys):
            status = game_status.running_status(_report(), None, _Task(), paused, False, 1100.0)
        bar = game_status.StatusBar()
        self.addCleanup(bar.deleteLater)
        bar.place(QRect(0, 0, 2560, 1440), 24)
        bar.set_status(status)
        texts, icons = [], []
        real_paint = game_status.icons.paint

        def text(_painter, _font, _colour, words, _rect, *_align):
            texts.append(words)

        def paint(painter, rect, name, *rest):
            icons.append(name)
            real_paint(painter, rect, name, *rest)

        with (
            mock.patch.object(game_status.StatusBar, "_text", staticmethod(text)),
            mock.patch.object(game_status.icons, "paint", paint),
        ):
            bar.grab()
        shown = [action for action, _rect in bar._button_rects]
        self.assertEqual(shown, [hotkeys.PAUSE, hotkeys.STOP])
        return texts, icons

    def test_running_shows_pause_and_stop_icons_with_their_keys(self):
        texts, icons = self._drawn(paused=False)
        for word in ("暂停", "继续", "停止"):
            self.assertNotIn(word, texts)
        self.assertIn("F9", texts)
        self.assertIn("无", texts)  # a key turned off in 设置 still says so
        self.assertIn("pause", icons)
        self.assertIn("square", icons)

    def test_paused_shows_the_play_icon(self):
        texts, icons = self._drawn(paused=True)
        self.assertNotIn("继续", texts)
        self.assertIn("play", icons)
        self.assertNotIn("pause", icons)



class QuickPressTest(unittest.TestCase):
    """Leo's 4K 2026-10-28 16:02: a quick press on ▶ came before the cursor
    had rested on it, went through to the game and counted as playing it."""

    def _bar(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])
        bar = game_status.StatusBar()
        self.addCleanup(bar.deleteLater)
        bar.resize(400, 100)
        bar._button_rects = [(hotkeys.PAUSE, QRectF(100, 50, 50, 30))]
        hwnd = int(bar.winId())
        game_status_bar.register(hwnd)
        self.addCleanup(game_status_bar.unregister, hwnd)
        return bar, hwnd

    def _watch(self, bar, cursor):
        gui = mock.MagicMock()
        gui.GetWindowRect.return_value = (1000, 0, 1400, 100)
        api = mock.MagicMock()
        api.GetCursorPos.return_value = cursor
        with (
            mock.patch.dict("sys.modules", {"win32gui": gui, "win32api": api}),
            mock.patch.object(game_status_bar, "_set_click_through"),
        ):
            bar._watch_mouse()

    def test_the_first_look_with_the_cursor_on_a_button_takes_the_click(self):
        bar, hwnd = self._bar()
        self._watch(bar, (1120, 60))
        self.assertTrue(bar._live)
        self.assertEqual([(1100, 50, 1150, 80)], game_status_bar.live_rects(hwnd))

    def test_the_buttons_are_known_even_while_the_tool_presses(self):
        # a press there is the bar's, never the player using the game
        bar, _hwnd = self._bar()
        with game_status_bar.hold_clicks():
            self._watch(bar, (1120, 60))
            self.assertFalse(bar._live)
        self.assertTrue(game_status_bar.on_button((1120, 60)))
        self.assertFalse(game_status_bar.on_button((1050, 60)))

    def test_off_the_buttons_the_mouse_goes_through(self):
        bar, hwnd = self._bar()
        self._watch(bar, (1050, 60))
        self.assertFalse(bar._live)
        self.assertEqual([], game_status_bar.live_rects(hwnd))


if __name__ == "__main__":
    unittest.main()
