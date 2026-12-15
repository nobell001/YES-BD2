"""The start watchdog also says where the other threads stand.

Leo's 4K 桌面分身 2026-12-14 23:48: 「找游戏视窗」 waited 61 s on the capture
lock (hdr_wgc.start_or_stop, ``with self.lock``) and the log showed only the
waiting thread; whoever held the lock was never logged."""

import threading
import unittest
from unittest import mock

from src.compat import start_watchdog


class OtherThreadsTest(unittest.TestCase):
    def test_holder_of_a_lock_shows_up(self):
        lock = threading.Lock()
        holding = threading.Event()
        release = threading.Event()

        def holder_holds_the_capture_lock():
            with lock:
                holding.set()
                release.wait(5)

        thread = threading.Thread(target=holder_holds_the_capture_lock, name="TaskExecutor")
        thread.start()
        try:
            self.assertTrue(holding.wait(5))
            text = start_watchdog.other_threads_stacks(skip_ident=None)
        finally:
            release.set()
            thread.join(5)
        self.assertIn("[TaskExecutor]", text)
        self.assertIn("holder_holds_the_capture_lock", text)

    def test_skips_the_stuck_thread_itself_and_the_watchdog(self):
        frames = {1: None, 2: None}
        fake_threads = [
            mock.Mock(ident=1, spec=["ident", "name"]),
            mock.Mock(ident=2, spec=["ident", "name"]),
        ]
        fake_threads[0].name = "ok.core.start_controller"
        fake_threads[1].name = "ok-bd2-start-watchdog"
        with mock.patch.object(start_watchdog.threading, "enumerate", return_value=fake_threads), \
                mock.patch.object(start_watchdog.traceback, "format_stack", return_value=["  line\n"]):
            self.assertEqual("", start_watchdog.other_threads_stacks(1, frames))

    def test_stack_is_cut_short(self):
        with mock.patch.object(
            start_watchdog.traceback, "format_stack", return_value=[f"l{i}\n" for i in range(40)]
        ):
            text = start_watchdog.other_threads_stacks(None, {12345: object()})
        self.assertIn("l39", text)
        self.assertNotIn("l27\n", text)


if __name__ == "__main__":
    unittest.main()
