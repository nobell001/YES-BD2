"""With nothing to do, the tool sleeps between looks.

Once the login was done AutoLoginTask answered 「no」 before the base class
noted its turn, ok-script worked out a sleep of 0 s from the old note, and the
loop ran ~860 times a second for as long as the tool stood open (2026-12-22).
"""

from __future__ import annotations

import threading
import time
import unittest
from types import SimpleNamespace

from ok.task.TaskExecutor import TaskExecutor

from src.tasks.trigger.AutoLoginTask import AutoLoginTask


class LoggedIn(AutoLoginTask):
    enabled = True

    def __init__(self):  # none of the real set-up
        self.trigger_interval = 1.0
        self.last_trigger_time = time.time() - 60
        self._finished = True


class IdleLoopTest(unittest.TestCase):
    def test_a_finished_login_leaves_a_real_sleep(self):
        executor = object.__new__(TaskExecutor)
        executor.trigger_tasks = [LoggedIn()]
        for _ in range(3):
            self.assertFalse(executor.trigger_tasks[0].should_trigger())
            self.assertGreater(executor.next_trigger_delay(), 0.9)

    def test_the_real_loop_turns_about_once_a_second(self):
        executor = object.__new__(TaskExecutor)
        turns = []
        interaction = SimpleNamespace(should_capture=lambda: True, on_destroy=lambda: None)
        executor.__dict__.update(
            _wake_condition=threading.Condition(), _wake_version=0,
            exit_event=threading.Event(), paused=False, lock=threading.Lock(),
            onetime_task_queue=[], onetime_tasks=[], trigger_tasks=[LoggedIn()],
            trigger_task_index=-1, basic_options={"Trigger Interval": 1}, current_task=None,
            debug_mode=False, _frame=None, scene=None,
            device_manager=SimpleNamespace(interaction=interaction),
        )
        look = executor.next_task
        executor.next_task = lambda: (turns.append(1), look())[1]
        loop = threading.Thread(target=executor.execute, daemon=True)
        loop.start()
        time.sleep(1.2)
        executor.exit_event.set()
        with executor._wake_condition:
            executor._wake_condition.notify_all()
        loop.join(5)
        self.assertFalse(loop.is_alive())
        self.assertLessEqual(len(turns), 10)


if __name__ == "__main__":
    unittest.main()
