"""2K 2026-12-24: the 桌面分身's connection dropped, came back by itself, and
the game in it stood still until the clone was closed and opened again.  The
tool now proves that and opens the game again itself; a game that is only busy
is never ended."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.ui.shell import clone_flow
from src.utils import clone_frozen_game, game_process
from src.utils.clone_frozen_game import FrozenGame, FrozenGameWatch
from src.utils.wait_limits import STUCK_SECONDS

START = 1_000_000.0


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.time = START
        self.disconnected = False
        self.last_drop = None
        self.hung = None
        self.watch = FrozenGameWatch(
            state=lambda: (self.disconnected, self.last_drop),
            hung=lambda: self.hung,
            clock=lambda: self.time,
            now=lambda: self.time,
        )

    def run_for(self, seconds):
        """Seconds until the watch names a game, None when it does not."""
        for second in range(int(seconds)):
            self.time += 1
            if self.watch.look() is not None:
                return second + 1
        return None

    def drop(self, seconds=3):
        self.disconnected = True
        self.assertIsNone(self.run_for(seconds))
        self.disconnected = False

    def test_a_game_frozen_by_a_drop_is_found(self):
        game = FrozenGame(7, START - 600)
        self.assertIsNone(self.run_for(5))
        self.drop()
        self.assertIsNone(self.run_for(2))
        self.hung = game
        self.assertEqual(STUCK_SECONDS + 1, self.run_for(60))
        self.assertEqual(game, self.watch.look())

    def test_no_drop_no_matter_how_long_it_does_not_answer(self):
        self.hung = FrozenGame(7, START - 600)
        self.assertIsNone(self.run_for(600))

    def test_a_drop_too_short_to_be_seen_counts(self):
        self.hung = FrozenGame(7, START - 600)
        self.assertIsNone(self.run_for(5))
        self.last_drop = self.time + 0.2
        self.assertIsNotNone(self.run_for(60))

    def test_a_game_opened_after_the_drop_is_left_alone(self):
        self.drop()
        self.last_drop = self.time - 1
        self.hung = FrozenGame(8, self.time + 1)
        self.assertIsNone(self.run_for(600))

    def test_still_disconnected_waits(self):
        self.hung = FrozenGame(7, START - 600)
        self.disconnected = True
        self.assertIsNone(self.run_for(600))

    def test_an_answer_in_between_starts_the_count_again(self):
        game = FrozenGame(7, START - 600)
        self.drop()
        for _ in range(4):
            self.hung = game
            self.assertIsNone(self.run_for(STUCK_SECONDS - 1))
            self.hung = None
            self.assertIsNone(self.run_for(1))

    def test_a_game_that_came_through_the_drop_is_not_ended_later(self):
        self.drop()
        self.assertIsNone(self.run_for(clone_frozen_game.UNHARMED_SECONDS + 2))
        self.hung = FrozenGame(7, START - 600)
        self.assertIsNone(self.run_for(600))
        self.hung = None
        self.drop()
        self.hung = FrozenGame(7, START - 600)
        self.assertIsNotNone(self.run_for(60))


class Stop(Exception):
    pass


class LoopTests(unittest.TestCase):
    def loop(self, looks, end):
        calls = []
        rounds = iter(range(len(looks)))

        def sleep(_seconds):
            if next(rounds, None) is None:
                raise Stop

        source = iter(looks + [None])

        def look():
            value = next(source)
            if isinstance(value, Exception):
                raise value
            return value

        with (
            mock.patch.object(
                game_process, "end_frozen_game", lambda pid: calls.append(("end", pid)) or end
            ),
            self.assertRaises(Stop),
        ):
            clone_frozen_game.watch(
                lambda: None,
                lambda game, _dropped_at: calls.append(("note", game.pid)),
                lambda gone: calls.append(("ended", gone)),
                lambda text: calls.append(("log", text)),
                watch_=SimpleNamespace(look=look, dropped_at=1.0),
                sleep=sleep,
            )
        return calls

    def test_notes_what_ran_before_the_game_is_ended(self):
        game = FrozenGame(7, 1.0)
        self.assertEqual(
            [("note", 7), ("end", 7), ("ended", True)], self.loop([None, game, None], True)
        )

    def test_a_game_that_cannot_be_ended_is_tried_once(self):
        game = FrozenGame(7, 1.0)
        self.assertEqual(
            [("note", 7), ("end", 7), ("ended", False)], self.loop([game, game, game], False)
        )

    def test_a_failed_look_does_not_end_the_watch(self):
        error = OSError("x")
        calls = self.loop([error, error, FrozenGame(7, 1.0)], True)
        self.assertEqual(["log", "note", "end", "ended"], [name for name, _ in calls])


class EndFrozenGameTests(unittest.TestCase):
    def test_only_the_named_game_of_this_session(self):
        killed = []
        games = [
            SimpleNamespace(pid=pid, kill=lambda pid=pid: killed.append(pid)) for pid in (7, 8)
        ]
        with (
            mock.patch.object(game_process, "_game_processes", lambda: games),
            mock.patch("src.utils.game_sound.before_close"),
            mock.patch("psutil.wait_procs", lambda found, timeout: (found, [])),
        ):
            self.assertTrue(game_process.end_frozen_game(7))
        self.assertEqual([7], killed)

    def test_still_there_is_said(self):
        game = SimpleNamespace(pid=7, kill=lambda: None)
        with (
            mock.patch.object(game_process, "_game_processes", lambda: [game]),
            mock.patch("src.utils.game_sound.before_close"),
            mock.patch("psutil.wait_procs", lambda found, timeout: ([], found)),
        ):
            self.assertFalse(game_process.end_frozen_game(7))


class OpenAgainTests(unittest.TestCase):
    def setUp(self):
        clone_flow._frozen_game.clear()
        clone_flow._waiting_job.clear()
        clone_flow._started_job.clear()
        clone_flow._run_seen.update(task=None, at=0.0, stopped=0.0)
        self.addCleanup(clone_flow._run_seen.update, task=None, at=0.0, stopped=0.0)
        self.addCleanup(clone_flow._frozen_game.clear)
        self.addCleanup(clone_flow._waiting_job.clear)
        self.task = SimpleNamespace(name="跑图")
        self.current = None
        self.busy = False
        self.batch_waits = False
        self.starting = False
        self.job_there = False
        self.jobs, self.opened, self.told = [], [], []
        self.login = SimpleNamespace(resets=[])
        self.login._reset_login_state = self.login.resets.append
        for patch in (
            mock.patch.object(clone_flow.data, "current_task", lambda: self.current),
            mock.patch.object(clone_flow.data, "onetime_tasks", lambda: [self.task]),
            mock.patch.object(clone_flow.data, "busy", lambda: self.busy),
            mock.patch.object(clone_flow.data, "waiting_for_login", lambda: self.batch_waits),
            mock.patch.object(clone_flow, "_login_task", lambda: self.login),
            mock.patch.object(clone_flow, "log_in_this_run"),
            mock.patch.object(clone_flow, "_open_game_only", lambda: self.opened.append(1)),
            mock.patch.object(
                clone_flow, "_tell_player", lambda text, error=False: self.told.append((text, error))
            ),
            mock.patch.object(
                clone_flow.clone_desktop,
                "request_job",
                lambda task, **kwargs: self.jobs.append((task, kwargs)),
            ),
            mock.patch.object(
                clone_flow.clone_desktop, "JOB_FILE", SimpleNamespace(exists=lambda: self.job_there)
            ),
            mock.patch.object(clone_flow, "_publish_for_a_stuck_window_thread"),
            mock.patch("src.ui.shell.actions.game_running", lambda: False),
            mock.patch("src.ui.shell.actions.wake_login"),
            mock.patch("src.compat.start_watchdog.start_in_progress", lambda: self.starting),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def freeze(self, gone=True):
        """The connection dropped 15 s ago; now the game is known to be frozen."""
        clone_flow._note_run()
        clone_flow._note_frozen_game(FrozenGame(7, 1.0), time.time() - 15)
        clone_flow._frozen_game_ended(gone)

    def test_nothing_ran_opens_the_game_and_goes_home(self):
        self.freeze()
        self.assertFalse(clone_flow._open_after_frozen_game())
        self.assertEqual([("回到主页", {"by_player": False})], self.jobs)
        self.assertFalse(clone_flow._open_after_frozen_game())
        self.assertEqual(1, len(self.jobs))

    def test_waits_for_the_run_to_end(self):
        self.current, self.busy = self.task, True
        self.freeze()
        self.assertTrue(clone_flow._open_after_frozen_game())
        self.assertEqual([], self.jobs)

    def test_a_task_that_could_spend_twice_is_not_started_again(self):
        self.current = self.task
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertEqual(["回到主页"], [name for name, _ in self.jobs])
        self.assertIn("跑图", self.told[0][0])

    def test_story_goes_on(self):
        from src.tasks.MainStoryTask import MainStoryTask

        self.task.starts_again_after_freeze = MainStoryTask.starts_again_after_freeze
        self.current = self.task
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertEqual(["跑图"], [name for name, _ in self.jobs])

    def test_a_run_that_opens_the_game_itself_is_left_to_it(self):
        self.task._start_after_login = True
        self.current = self.task
        self.starting = True
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertEqual(([], []), (self.jobs, self.opened))
        self.assertEqual(1, len(self.told))

    def test_a_run_that_only_waits_for_the_login_gets_the_game_opened(self):
        # 自动魂之盘 waits for the login but never opens a closed game.
        self.task._start_after_login = True
        self.current = self.task
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertEqual(([], [1]), (self.jobs, self.opened))
        self.assertEqual(1, len(self.login.resets))

    def test_a_run_waiting_for_the_login_waits_for_the_new_game(self):
        clone_flow._waiting_job.update(task=self.task, run_mode=None, until=0)
        self.freeze()
        self.assertTrue(clone_flow._open_after_frozen_game())
        self.assertEqual(([], [1]), (self.jobs, self.opened))
        self.assertEqual(1, len(self.login.resets))
        self.assertGreater(clone_flow._waiting_job["until"], 0)
        clone_flow._waiting_job.clear()
        self.batch_waits = True
        self.freeze()
        self.assertTrue(clone_flow._open_after_frozen_game())
        self.assertEqual(([], [1, 1]), (self.jobs, self.opened))

    def test_stop_is_not_undone(self):
        self.task.starts_again_after_freeze = True
        self.current = self.task
        self.freeze()
        clone_flow.drop_waiting_job()
        clone_flow._open_after_frozen_game()
        self.assertEqual(["回到主页"], [name for name, _ in self.jobs])

    def test_stop_between_the_drop_and_the_end_of_the_game(self):
        self.task.starts_again_after_freeze = True
        self.current = self.task  # stands still on the frozen window
        clone_flow.drop_waiting_job()
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertEqual(["回到主页"], [name for name, _ in self.jobs])

    def test_a_run_that_ended_on_the_frozen_picture_was_cut_off(self):
        # 2K 2026-12-25 02:04: 回到主页 「已回到主页」 9 s before the verdict.
        self.current = self.task
        clone_flow._note_run()
        self.current = None
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertIn("跑图", self.told[0][0])

    def test_a_run_too_short_for_a_look_was_cut_off_too(self):
        # 2K 2026-12-25 10:19: 回到主页 ran 0.13 s on the frozen picture.
        self.task.start_time = time.time() - 9
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertIn("跑图", self.told[0][0])

    def test_a_run_that_ended_before_the_drop_was_not(self):
        self.current = self.task
        with mock.patch.object(clone_flow.time, "time", return_value=time.time() - 60):
            clone_flow._note_run()
        self.current = None
        self.freeze()
        clone_flow._open_after_frozen_game()
        self.assertNotIn("跑图", self.told[0][0])

    def test_a_new_press_goes_first(self):
        self.job_there = True
        self.freeze()
        self.assertFalse(clone_flow._open_after_frozen_game())
        self.assertEqual([], self.jobs)

    def test_a_game_that_stays_is_told(self):
        self.freeze(gone=False)
        self.assertFalse(clone_flow._open_after_frozen_game())
        self.assertEqual([True], [error for _, error in self.told])
        self.assertEqual([], self.jobs)


class StuckWindowThreadTests(unittest.TestCase):
    TEXT = "关不掉"

    def setUp(self):
        with clone_flow._notices_lock:
            kept = list(clone_flow._notices)
            clone_flow._notices.clear()
        self.addCleanup(clone_flow._notices.__setitem__, slice(None), kept)
        self.addCleanup(clone_flow._kept_ahead.update, text="")

    def publish(self, age):
        with tempfile.TemporaryDirectory() as folder:
            status = Path(folder) / "status.json"
            status.write_text("old", encoding="utf-8")
            os.utime(status, (time.time() - age,) * 2)
            with (
                mock.patch.object(clone_flow.clone_desktop, "STATUS_FILE", status),
                mock.patch.object(clone_flow.clone_desktop, "DATA_DIR", Path(folder)),
                mock.patch.object(
                    clone_flow, "run_status", lambda: {"notices": clone_flow.recent_notices()}
                ),
                mock.patch.object(clone_flow.time, "sleep"),
            ):
                clone_flow._publish_for_a_stuck_window_thread(self.TEXT)
            return status.read_text(encoding="utf-8")

    def test_the_notice_goes_out_without_the_window_thread(self):
        # 2K 2026-12-25 10:20: the file was written, but without the notice.
        sent = json.loads(self.publish(age=9))
        self.assertEqual([self.TEXT], [notice["message"] for notice in sent["notices"]])

    def test_it_is_not_told_twice_when_the_thread_goes_on(self):
        self.publish(age=9)
        clone_flow.remember_notice(self.TEXT, "桌面分身", True, True)  # the queued one
        self.assertEqual(1, len(clone_flow.recent_notices()))
        clone_flow.remember_notice(self.TEXT, "桌面分身", True, True)  # another time
        self.assertEqual(2, len(clone_flow.recent_notices()))

    def test_left_to_the_window_thread_when_it_works(self):
        self.assertEqual("old", self.publish(age=0.5))
        self.assertEqual([], clone_flow.recent_notices())


class NoticesWhileReopeningTests(unittest.TestCase):
    """2K 2026-12-28: each time, three red English notices came outside too."""

    OK_WORDS = (
        "Game Exited",
        "Resolution 0x0 check failed, some tasks might not work correctly!",
    )

    def setUp(self):
        with clone_flow._notices_lock:
            kept = list(clone_flow._notices)
            clone_flow._notices.clear()
        self.addCleanup(clone_flow._notices.__setitem__, slice(None), kept)
        self.addCleanup(clone_flow._reopening.update, until=0.0)
        self.addCleanup(clone_flow._frozen_game.clear)
        clone_flow._reopening["until"] = 0.0

    def told(self):
        for text in (*self.OK_WORDS, "领取任务奖励：失败"):
            clone_flow.remember_notice(text, None, True, True)
        return [notice["message"] for notice in clone_flow.recent_notices()]

    def test_only_the_tools_own_notices_while_it_reopens(self):
        clone_flow._note_frozen_game(FrozenGame(7, 1.0), time.time() - 15)
        clone_flow._frozen_game_ended(True)
        self.assertEqual(["领取任务奖励：失败"], self.told())

    def test_a_game_that_closes_by_itself_is_told_as_before(self):
        self.assertEqual([*self.OK_WORDS, "领取任务奖励：失败"], self.told())


class WordsDuringADropTests(unittest.TestCase):
    """4K 2026-12-25, 2K 12-28: 「电脑锁屏了」 while the clone reconnected."""

    def words(self, in_clone, state):
        from src.tasks import BaseBD2Task as base

        looks = iter([False, True])
        said = []
        task = SimpleNamespace(
            info_set=lambda key, value: said.append(value),
            log_warning=lambda text, notify=False: said.append(text),
            log_info=said.append,
            sleep=lambda _seconds: None,
        )
        with (
            mock.patch.object(base, "_input_desktop_open", lambda: next(looks, True)),
            mock.patch("src.utils.clone_desktop.in_clone", lambda: in_clone),
            mock.patch.object(clone_frozen_game, "session_state", lambda: state),
        ):
            self.assertTrue(base.BaseBD2Task._wait_unlocked(task))
        return "".join(said)

    def test_the_clone_reconnects(self):
        for state in ((True, None), (False, time.time() - 3)):
            said = self.words(True, state)
            self.assertIn("桌面分身断线了", said)
            self.assertNotIn("锁屏", said)

    def test_a_locked_pc_is_still_a_locked_pc(self):
        for in_clone, state in (
            (False, (True, None)),
            (True, (False, None)),
            (True, (False, time.time() - 600)),
            (True, None),
        ):
            said = self.words(in_clone, state)
            self.assertIn("电脑锁屏了", said)
            self.assertNotIn("断线", said)


class NoFrontOfAFrozenGameTests(unittest.TestCase):
    """_set_foreground_attached waits for a frozen window, and the tool's
    window thread with it."""

    def test_resume_after_pause_leaves_a_frozen_game(self):
        fronts = []
        clone_flow._window_pause["at"] = 0.0
        clone_flow.remember_notice(clone_flow.WINDOW_PAUSE_TEXT, None, True, True)
        self.addCleanup(clone_flow._window_pause.update, at=0.0)
        with (
            mock.patch.object(clone_flow.data, "executor", lambda: SimpleNamespace(paused=True)),
            mock.patch.object(clone_flow, "_game_window", lambda: 42),
            mock.patch.object(clone_flow, "_game_hung", lambda _hwnd: True),
            mock.patch.dict(sys.modules, {"win32gui": SimpleNamespace(IsIconic=lambda _h: True)}),
            mock.patch("src.tasks.BaseBD2Task._set_foreground_attached", fronts.append),
        ):
            clone_flow._resume_after_window_pause()
        self.assertEqual([], fronts)


if __name__ == "__main__":
    unittest.main()
