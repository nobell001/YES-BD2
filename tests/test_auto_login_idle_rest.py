"""A player 2026-12-06 「全屏游戏打开工具会掉帧」.

Live 4K 2026-12-06 (PresentMon, 4K@240 fullscreen, game on 珍藏集): with the
tool open and its executor running, the auto-login looked every ~1.2 s,
each look reading the whole picture, for as long as the game stayed off the
login screen and 主页.  The game's 1% low fell from 240 to 48 fps and the
PC's CPU went from 26 % to 59 %.  Nobody was waiting for a login: the player
was playing.  Leo 「沒在登入當然要停掉阿」.

Now with no run waiting, the game opened longer ago than its opening may
take, and no login screen for IDLE_REST_QUIET_SECONDS, the auto-login stops
looking (no picture taken at all) until the game is opened again, a run
waits for the login, or 开始 starts it over.
"""

import unittest
from unittest import mock

import numpy as np

from src.tasks.trigger import AutoLoginTask as module
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, MatchResult

FRAME = np.zeros((1080, 1920, 3), dtype=np.uint8)
MISS = MatchResult(-1.0, (0, 0), (0, 0), pixel_score=-1.0)
GAME = frozenset({4242})
OPENED_LONG_AGO = 1_000.0  # time.time() of the game's start
WALL_NOW = 100_000.0  # wall clock during the test: opened ~27 h ago


class IdleRestTest(unittest.TestCase):
    def setUp(self):
        self.now = 5_000.0
        self.wall = WALL_NOW
        self.opened = (GAME, OPENED_LONG_AGO)
        self.batch_waiting = False
        self.looks = 0
        for target, name, value in (
            (module, "monotonic", lambda: self.now),
            (module, "wall_time", lambda: self.wall),
            (module.game_process, "game_opened", lambda: self.opened),
            (module, "game_running", lambda: None if self.opened is None else bool(self.opened[0])),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        task = AutoLoginTask.__new__(AutoLoginTask)
        task.config = {}
        task._finished = False
        task._state = "waiting"
        task.trigger_interval = 0
        task.last_trigger_time = 0
        task._no_login_signal_since = None
        task._rest_pids = None
        task.info = {}
        task.logs = []
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda message, **_k: task.logs.append(message)
        task.log_warning = lambda message, **_k: task.logs.append(message)
        task._gated_batch_waiting = lambda: self.batch_waiting
        task._game_gone_limit = lambda: 420.0
        task._login_page_ocr = self._ocr
        task._maintenance_blocks = lambda *_a: False
        task._terms_dialog_blocks = lambda *_a: False
        task._find_update_download_button = lambda *_a: None
        task._download_progress_text = lambda *_a: ""
        task._match = lambda _frame, _spec: MISS
        task._is_browndustx_confirm = lambda *_a: False
        task._find_browndustx_confirm_ocr_box = lambda *_a: None
        task._is_browndustx_present = lambda *_a: False
        task._title_without_touch = lambda *_a: False
        self.task = task

    def _ocr(self, _frame):
        self.looks += 1
        return [], ""

    def tick(self, seconds=1.0):
        """One trigger round: the executor asks, and when allowed, it looks."""
        self.now += seconds
        self.wall += seconds
        if AutoLoginTask.should_trigger(self.task):
            AutoLoginTask._wait_browndustx_then_login(self.task, FRAME)
            return True
        return False

    def play(self, seconds):
        return sum(1 for _ in range(int(seconds)) if self.tick())

    def test_playing_with_nobody_waiting_stops_the_looks_after_a_minute(self):
        looked = self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.assertLessEqual(looked, module.IDLE_REST_QUIET_SECONDS + 2)
        self.assertEqual(GAME, self.task._rest_pids)
        self.assertEqual("暂停识别", self.task.info["阶段"])
        before = self.looks
        # An hour of play: not one more picture read.
        self.assertEqual(0, self.play(3600))
        self.assertEqual(before, self.looks)

    def test_a_game_still_opening_is_looked_at_as_before(self):
        self.opened = (GAME, WALL_NOW - 30.0)  # opened 30 s ago
        self.assertEqual(200, self.play(200))
        self.assertIsNone(self.task._rest_pids)

    def test_a_run_waiting_for_the_login_keeps_looking(self):
        self.batch_waiting = True
        self.assertEqual(300, self.play(300))
        self.assertIsNone(self.task._rest_pids)

    def test_opening_time_unknown_keeps_looking(self):
        self.opened = (GAME, None)
        self.assertEqual(120, self.play(120))
        self.opened = None
        self.assertEqual(60, self.play(60))
        self.assertIsNone(self.task._rest_pids)

    def test_the_game_opened_again_is_looked_at_again(self):
        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.assertIsNotNone(self.task._rest_pids)
        self.opened = (frozenset({777}), self.wall)  # closed and opened again
        self.assertTrue(self.tick())
        self.assertIsNone(self.task._rest_pids)
        self.assertTrue(any("游戏重新打开了" in line for line in self.task.logs))

    def test_a_run_waiting_wakes_the_rest(self):
        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.batch_waiting = True
        self.assertTrue(self.tick())
        self.assertIsNone(self.task._rest_pids)

    def test_the_game_closed_wakes_the_rest_and_does_the_closed_game_step(self):
        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.opened = (frozenset(), None)
        self.assertFalse(self.tick())  # closed game: never looked at
        self.assertIsNone(self.task._rest_pids)
        self.assertEqual("等待游戏启动", self.task.info["阶段"])

    def test_start_over_clears_the_rest(self):
        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.task._title_held = module.HeldFor()
        AutoLoginTask._reset_login_state(self.task)
        self.assertIsNone(self.task._rest_pids)
        self.assertTrue(self.tick())

    def test_start_pressed_wakes_the_rest(self):
        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.assertTrue(AutoLoginTask.wake_from_rest(self.task))
        self.assertIsNone(self.task._rest_pids)
        self.assertTrue(self.tick())
        # Not resting: nothing to wake.
        self.assertFalse(AutoLoginTask.wake_from_rest(self.task))

    def test_the_press_paths_reach_the_rest(self):
        """actions.start / 桌面分身 job (actions.wake_login) and a run that saw
        the title screen (recovery._rearm_auto_login) all wake it."""
        from src.tasks import recovery
        from src.ui.shell import actions

        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.task.wake_from_rest = lambda *a: AutoLoginTask.wake_from_rest(self.task, *a)
        with mock.patch.object(actions, "_login_task", return_value=self.task):
            actions.wake_login()
        self.assertIsNone(self.task._rest_pids)

        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.assertIsNotNone(self.task._rest_pids)
        self.task._enabled = True
        holder = mock.Mock()
        holder.executor.get_task_by_class.return_value = self.task
        self.assertTrue(recovery._rearm_auto_login(holder))
        self.assertIsNone(self.task._rest_pids)

    def test_a_login_screen_signal_keeps_it_looking(self):
        # A confirm / update / download step seen: the login screen is up.
        for _ in range(200):
            self.task._state = "waiting_update"
            self.tick()
        self.assertIsNone(self.task._rest_pids)


if __name__ == "__main__":
    unittest.main()
