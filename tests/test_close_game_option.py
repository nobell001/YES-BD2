"""一键日常's 完成日常后关闭游戏 (Leo 2026-10-20 「全部完成無異常錯誤才關 讓用戶選擇
預設做完不關 更新後提醒用戶有改動」): the one-time notice and the close itself."""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ok import BaseTask

from src.tasks import DailyBatchTask as batch_module
from src.tasks.DailyBatchTask import CLOSE_GAME_KEY, CLOSE_GAME_NOTICE_KEY, DailyBatchTask
from src.ui.shell import new_setting_notice
from src.utils import game_process


def _load(saved: dict | None) -> DailyBatchTask:
    task = DailyBatchTask(executor=SimpleNamespace(scene=None), app=SimpleNamespace())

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


class NoticeTest(unittest.TestCase):
    def test_new_install_is_off_and_not_asked(self):
        config = _load(None).config
        self.assertIs(False, config[CLOSE_GAME_KEY])
        self.assertFalse(config[CLOSE_GAME_NOTICE_KEY])

    def test_player_from_before_is_asked_once_and_stays_off(self):
        config = _load({"启用": True, "完成日常后自动关机": False}).config
        self.assertIs(False, config[CLOSE_GAME_KEY])
        self.assertTrue(config[CLOSE_GAME_NOTICE_KEY])

    def test_not_asked_again_once_saved(self):
        config = _load({CLOSE_GAME_KEY: True, CLOSE_GAME_NOTICE_KEY: False}).config
        self.assertTrue(config[CLOSE_GAME_KEY])
        self.assertFalse(config[CLOSE_GAME_NOTICE_KEY])

    def test_walk_through_shows_once(self):
        batch = SimpleNamespace(config={CLOSE_GAME_NOTICE_KEY: True})
        tasks = {"DailyBatchTask": batch}
        with (
            mock.patch.object(new_setting_notice.data, "task_by_class_name", side_effect=tasks.get),
            mock.patch.object(new_setting_notice, "CoachMarks") as tour,
        ):
            self.assertTrue(new_setting_notice.show_pending(mock.Mock()))
            self.assertFalse(new_setting_notice.show_pending(mock.Mock()))
        self.assertEqual(1, tour.return_value.start.call_count)
        self.assertFalse(batch.config[CLOSE_GAME_NOTICE_KEY])

    def test_notice_points_at_the_choices_on_home(self):
        button = object()
        shell = mock.Mock()
        shell.pages = {"home": SimpleNamespace(options=button)}
        (step,) = new_setting_notice.close_game_steps(shell)
        step.before()
        shell.navigate.assert_called_once_with("home")
        self.assertIs(button, step.target())


class RunOptionsTest(unittest.TestCase):
    """Leo 2026-10-21: the choice sits where 一键日常 starts; since 2026-12-22
    in sight on 今天, no window over the button."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _options(self, config):
        from src.ui.shell.today_strip import RunOptions

        options = RunOptions(lambda: SimpleNamespace(config=config), lambda: None)
        self.addCleanup(options.deleteLater)
        options.sync()
        return options

    def test_shows_the_saved_choice_and_keeps_a_click(self):
        from src.ui.shell.today_strip import CLOSE, KEEP

        self.assertEqual(CLOSE, self._options({CLOSE_GAME_KEY: True}).close_here.value())
        config = {CLOSE_GAME_KEY: False}
        options = self._options(config)
        self.assertEqual(KEEP, options.close_here.value())
        options.close_here.button(CLOSE).click()
        self.assertIs(True, config[CLOSE_GAME_KEY])

    def test_when_to_close_shows_only_while_it_closes_and_is_kept(self):
        from src.tasks.DailyBatchTask import (
            CLOSE_GAME_WHEN_KEY,
            CLOSE_WHEN_ALWAYS,
            CLOSE_WHEN_CLEAN,
        )
        from src.ui.shell.today_strip import CLOSE

        config = {CLOSE_GAME_KEY: False, CLOSE_GAME_WHEN_KEY: CLOSE_WHEN_CLEAN}
        options = self._options(config)
        self.assertTrue(options.when.isHidden())
        options.close_here.button(CLOSE).click()
        self.assertFalse(options.when.isHidden())
        options.when.button(CLOSE_WHEN_ALWAYS).click()
        self.assertEqual(CLOSE_WHEN_ALWAYS, config[CLOSE_GAME_WHEN_KEY])

    def test_shutdown_and_go_on_are_kept(self):
        config = {"完成日常后自动关机": False, "失败后继续": True}
        options = self._options(config)
        options.shutdown.click()
        options.go_on.click()
        self.assertEqual({"完成日常后自动关机": True, "失败后继续": False}, config)


class CloseGameTest(unittest.TestCase):
    def test_nothing_running_counts_as_closed(self):
        with mock.patch.object(game_process, "_game_processes", return_value=[]):
            self.assertTrue(game_process.close_game())

    def test_cannot_tell_is_not_closed(self):
        with mock.patch.object(game_process, "_game_processes", return_value=None):
            self.assertFalse(game_process.close_game())

    def test_presses_alt_f4_and_waits_until_gone(self):
        import psutil

        game = mock.Mock(pid=42)
        with (
            mock.patch.object(game_process, "_game_processes", return_value=[game]),
            mock.patch.object(game_process, "_press_alt_f4", return_value=1) as press,
            mock.patch.object(psutil, "wait_procs", return_value=([game], [])),
        ):
            self.assertTrue(game_process.close_game(wait=0))
        press.assert_called_once_with({42})
        game.terminate.assert_not_called()
        game.kill.assert_not_called()

    def test_sound_comes_back_before_the_game_is_closed(self):
        # 跑的时候静音 (2026-12-08): a game closed while muted opens muted next
        # time (Windows remembers), so its sound is given back first.
        import psutil

        from src.utils import game_sound

        order = []
        game = mock.Mock(pid=42)
        with (
            mock.patch.object(game_process, "_game_processes", return_value=[game]),
            mock.patch.object(game_sound, "before_close", lambda pids: order.append(("sound", pids))),
            mock.patch.object(
                game_process, "_press_alt_f4", side_effect=lambda pids: order.append(("alt+f4", pids)) or 1
            ),
            mock.patch.object(psutil, "wait_procs", return_value=([game], [])),
        ):
            self.assertTrue(game_process.close_game(wait=0))
        self.assertEqual(order, [("sound", {42}), ("alt+f4", {42})])

    def test_game_still_open_is_never_forced(self):
        import psutil

        game = mock.Mock(pid=42)
        with (
            mock.patch.object(game_process, "_game_processes", return_value=[game]),
            mock.patch.object(game_process, "_press_alt_f4", return_value=1),
            mock.patch.object(psutil, "wait_procs", return_value=([], [game])),
        ):
            self.assertFalse(game_process.close_game(wait=0))
        game.terminate.assert_not_called()
        game.kill.assert_not_called()

    def test_no_window_to_press_is_not_closed(self):
        with (
            mock.patch.object(game_process, "_game_processes", return_value=[mock.Mock(pid=42)]),
            mock.patch.object(game_process, "_press_alt_f4", return_value=0),
        ):
            self.assertFalse(game_process.close_game(wait=0))


if __name__ == "__main__":
    unittest.main()
