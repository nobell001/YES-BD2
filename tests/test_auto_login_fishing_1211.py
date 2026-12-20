"""Live 4K clone 2026-12-11 (自动钓鱼 round 10): the tool was opened again
while the game stood on the fishing boat; 自动钓鱼 waited the clone's full
ten minutes for the auto-login (19:28:44 → 19:38:49), twice.  The boat and
the 码头 have no login words, no page title and none of the navigator's
pages; only the 180 s quiet check with a 一键日常 waiting ever looked.

Now on the boat or the 码头 the login ends at once for a single task, and a
waiting batch is taken home as before."""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import recovery
from src.tasks.trigger import AutoLoginTask as module
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, MatchResult

FRAME = np.zeros((1080, 1920, 3), dtype=np.uint8)
MISS = MatchResult(-1.0, (0, 0), (0, 0), pixel_score=-1.0)


class AlreadyFishingTest(unittest.TestCase):
    def setUp(self):
        self.now = 5_000.0
        self.where = "scene"
        self.batch_waiting = False
        self.looks = 0
        patches = (
            (module, "monotonic", lambda: self.now),
            (recovery, "Vision", lambda task: SimpleNamespace()),
            (recovery, "fishing_screen", self._fishing),
        )
        for target, name, value in patches:
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        task = AutoLoginTask.__new__(AutoLoginTask)
        task.config = {}
        task._finished = False
        task._state = "waiting"
        task._no_login_signal_since = None
        task.info = {}
        task.logs = []
        task.home_trips = 0
        task.logged_in = False
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda message, **_k: task.logs.append(message)
        task.log_warning = lambda message, **_k: task.logs.append(message)
        task._gated_batch_waiting = lambda: self.batch_waiting
        task._login_page_ocr = lambda _frame: ([], "")
        task._maintenance_blocks = lambda *_a: False
        task._terms_dialog_blocks = lambda *_a: False
        task._find_update_download_button = lambda *_a: None
        task._download_progress_text = lambda *_a: ""
        task._match = lambda _frame, _spec: MISS
        task._is_browndustx_confirm = lambda *_a: False
        task._find_browndustx_confirm_ocr_box = lambda *_a: None
        task._is_browndustx_present = lambda *_a: False
        task._title_without_touch = lambda *_a: False
        task._quiet_prelogin_recovery = lambda: False
        task._rest_when_nobody_waits = lambda: False
        task._release_login_gated_batch = lambda: None
        task._set_stage = lambda stage: task.info.__setitem__("stage", stage)
        task._set_action = lambda action: task.info.__setitem__("action", action)
        task.mark_logged_in = lambda: setattr(task, "logged_in", True)

        def home():
            task.home_trips += 1
            task._finished = True
            return True

        task._finish_by_recovery = home
        self.task = task

    def _fishing(self, _vision, _frame):
        self.looks += 1
        return self.where

    def test_on_the_boat_a_single_task_goes_on_at_once(self):
        for where in ("scene", "dock"):
            with self.subTest(where=where):
                self.setUp()
                self.where = where
                self.task._wait_browndustx_then_login(FRAME)
                self.assertTrue(self.task._finished)
                self.assertTrue(self.task.logged_in)
                self.assertEqual("done", self.task._state)
                self.assertEqual(0, self.task.home_trips)

    def test_a_waiting_batch_is_taken_home(self):
        self.batch_waiting = True
        self.task._wait_browndustx_then_login(FRAME)
        self.assertEqual(1, self.task.home_trips)

    def test_elsewhere_keeps_waiting_and_looks_every_few_seconds(self):
        self.where = ""
        self.task._wait_browndustx_then_login(FRAME)
        self.task._wait_browndustx_then_login(FRAME)
        self.assertFalse(self.task._finished)
        self.assertEqual(1, self.looks)
        self.now += module.FISHING_LOOK_SECONDS
        self.task._wait_browndustx_then_login(FRAME)
        self.assertEqual(2, self.looks)
