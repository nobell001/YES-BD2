"""Player 2026-12-03 「桌面分身推剧情卡住了需要手操不会推送通知」.

A run's notification is a Windows toast in the session that sends it; in the
桌面分身 that is the clone's own desktop, which nobody sees.  The tool in the
clone now keeps its last notices in the status it publishes and the tool
outside shows each new one once.  推剧情 also says so when it pauses on 主页
or a spend page in the clone (the clone's game always opens on 主页)."""

import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.ui.shell import clone_flow  # noqa: E402
from src.utils import player_call  # noqa: E402


def _clear():
    with clone_flow._notices_lock:
        clone_flow._notices.clear()
    clone_flow._notice_watch["since"] = None


class CloneSideTest(unittest.TestCase):
    def setUp(self):
        _clear()
        self.addCleanup(_clear)

    def test_tray_notices_are_kept_in_order(self):
        clone_flow.remember_notice("推剧情：游戏说这一步无法自动进行，要你自己做。", None, False, True)
        clone_flow.remember_notice("推剧情：战斗输了", "", True, True)
        notices = clone_flow.recent_notices()
        self.assertEqual([n["message"][:4] for n in notices], ["推剧情：", "推剧情："])
        self.assertLess(notices[0]["at"], notices[1]["at"])
        self.assertTrue(notices[1]["error"])

    def test_in_window_notes_stay_in_the_clone(self):
        clone_flow.remember_notice("Pause Success.", None, False, False)
        clone_flow.remember_notice("", None, False, True)
        self.assertEqual(clone_flow.recent_notices(), [])

    def test_only_the_last_few_and_not_old_ones(self):
        for index in range(clone_flow.NOTICE_MAX + 3):
            clone_flow.remember_notice(f"n{index}", None, False, True)
        notices = clone_flow.recent_notices()
        self.assertEqual(len(notices), clone_flow.NOTICE_MAX)
        self.assertEqual(notices[-1]["message"], f"n{clone_flow.NOTICE_MAX + 2}")
        later = time.time() + clone_flow.NOTICE_KEEP_SECONDS + 1
        self.assertEqual(clone_flow.recent_notices(later), [])

    def test_the_task_notification_signal_reaches_the_status(self):
        """The real path: Task.notification → communicate.notification."""
        from ok.core.events import communicate

        clone_flow._notices_hooked["on"] = False
        self.addCleanup(lambda: communicate.notification.disconnect(clone_flow.remember_notice))
        clone_flow._hook_notices()
        communicate.notification.emit("推剧情：卡住了，停在：主线引导。", None, False, True, None, None, [])
        self.assertEqual(
            [n["message"] for n in clone_flow.recent_notices()], ["推剧情：卡住了，停在：主线引导。"]
        )


class OutsideTest(unittest.TestCase):
    def setUp(self):
        _clear()
        self.addCleanup(_clear)
        for name, value in (("in_clone", False),):
            patch = mock.patch.object(clone_flow.clone_desktop, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        self.status = {"at": time.time(), "running": True, "notices": []}
        patch = mock.patch.object(clone_flow.clone_desktop, "read_status", side_effect=lambda _age: self.status)
        patch.start()
        self.addCleanup(patch.stop)
        self.window = mock.Mock()

    def _notice(self, message, at=None, error=False):
        notice = {"at": time.time() if at is None else at, "message": message, "title": "", "error": error}
        self.status["notices"].append(notice)
        return notice

    def test_a_new_notice_is_shown_here_once(self):
        clone_flow._notice_watch["since"] = time.time() - 1
        self._notice("推剧情：「找来东西塞住凹槽」E 走不下去了，要你自己做。")
        self.assertEqual(clone_flow.relay_notices(self.window), 1)
        self.window.show_notification.assert_called_once()
        args, kwargs = self.window.show_notification.call_args
        self.assertIn("要你自己做", args[0])
        self.assertTrue(kwargs["tray"])  # the Windows toast on this desktop
        self.assertEqual(clone_flow.relay_notices(self.window), 0)
        self.assertEqual(self.window.show_notification.call_count, 1)

    def test_two_at_once_both_shown_oldest_first(self):
        clone_flow._notice_watch["since"] = time.time() - 5
        now = time.time()
        self._notice("second", now)
        self._notice("first", now - 1, error=True)
        self.assertEqual(clone_flow.relay_notices(self.window), 2)
        shown = [call.args[0] for call in self.window.show_notification.call_args_list]
        self.assertEqual(shown, ["first", "second"])
        self.assertTrue(self.window.show_notification.call_args_list[0].kwargs["error"])

    def test_notices_from_before_watching_are_not_shown(self):
        self._notice("old", time.time() - 30)
        self.assertEqual(clone_flow.relay_notices(self.window), 0)
        self.window.show_notification.assert_not_called()

    def test_no_clone_status_nothing_shown(self):
        self.status = None
        self.assertEqual(clone_flow.relay_notices(self.window), 0)

    def test_the_tool_in_the_clone_does_not_relay_to_itself(self):
        clone_flow.clone_desktop.in_clone.return_value = True
        clone_flow._notice_watch["since"] = time.time() - 1
        self._notice("x")
        self.assertEqual(clone_flow.relay_notices(self.window), 0)


class StoryPauseInCloneTest(unittest.TestCase):
    def _task(self, in_clone: bool):
        from src.tasks.MainStoryTask import MainStoryTask

        task = MainStoryTask.__new__(MainStoryTask)
        task.info_set = mock.Mock()
        task.log_info = mock.Mock()
        task.log_warning = mock.Mock()
        task.notification = mock.Mock()
        task.pause = mock.Mock()
        task._in_clone = mock.Mock(return_value=in_clone)
        return task

    def test_home_pause_in_the_clone_notifies(self):
        task = self._task(True)
        task._pause_on_home(from_story=True)
        task.pause.assert_called_once()
        task.log_warning.assert_called_once()
        # A call now (player 2026-12-03): the toast carries the call title.
        self.assertEqual(task.notification.call_args.kwargs.get("title"), player_call.CALL_TITLE)
        self.assertTrue(task.notification.call_args.kwargs.get("tray"))
        self.assertIn("桌面分身", task.notification.call_args.args[0])

    def test_started_on_home_says_to_go_into_the_story_first(self):
        """YES-BD2 #226: 「按继续接着推」 alone, 继续 pressed on 主页 again and again."""
        for in_clone in (False, True):
            task = self._task(in_clone)
            task._pause_on_home()
            task.pause.assert_called_once()
            told = task.notification.call_args
            self.assertEqual(told.kwargs.get("title"), player_call.CALL_TITLE)
            self.assertIn("进到要推的剧情", told.args[0])
            self.assertEqual(in_clone, "桌面分身" in told.args[0])
            self.assertTrue(any("【需要你处理】" in call.args[0] for call in task.log_warning.call_args_list))

    def test_spend_pause_in_the_clone_notifies(self):
        task = self._task(True)
        task._pause_on_spend("购买")
        task.pause.assert_called_once()
        self.assertEqual(task.notification.call_args.kwargs.get("title"), player_call.CALL_TITLE)

    def test_on_the_desktop_the_pauses_stay_quiet(self):
        for pause in ("_pause_on_home", "_pause_on_spend"):
            task = self._task(False)
            getattr(task, pause)(**({"word": "购买"} if pause == "_pause_on_spend" else {"from_story": True}))
            task.pause.assert_called_once()
            task.log_warning.assert_not_called()
            task.notification.assert_not_called()
            self.assertFalse(task.log_info.call_args.kwargs.get("notify", False))


if __name__ == "__main__":
    unittest.main()
