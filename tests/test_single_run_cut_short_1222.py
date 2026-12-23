"""YES-BD2 #172 (v0.5.69, 2026-12-22): the log of a 推剧情 stops dead 60 s in
and nothing said so afterwards; only 一键日常 left a mark.  A task run on its
own leaves one too, and the next start says whether the PC was started again,
with Windows' record of the bad shutdown."""

import json
import logging
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ok.task.exceptions import TaskDisabledException

from src.tasks import problem_report, run_alive, run_report

NAME = "推剧情"


def shutdown_event(at: float, code: int = 0) -> str:
    when = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
    return (
        "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
        "<Provider Name='Microsoft-Windows-Kernel-Power'/><EventID>41</EventID>"
        f"<TimeCreated SystemTime='{when}'/></System><EventData>"
        f"<Data Name='BugcheckCode'>{code}</Data>"
        "<Data Name='PowerButtonTimestamp'>0</Data></EventData></Event>"
    )


class SingleRunCutShortTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.mark = root / "run_in_progress.json"
        self.reports = root / "run_reports.json"
        self.logs = root / "logs"
        self.logs.mkdir()
        run_report.set_report_file(str(self.reports))
        run_alive.set_mark_file(str(self.mark))
        problem_report.set_root(str(root / "problem_report"))
        ring = problem_report._Ring()
        patch = mock.patch.object(problem_report, "_ring", ring)
        patch.start()
        self.addCleanup(patch.stop)
        # run_scope puts it on the "ok" logger, where it would outlive the test.
        self.addCleanup(logging.getLogger("ok").removeHandler, ring)

    def tearDown(self):
        run_report.finish(run_report.ENDED_STOPPED)
        run_report.set_report_file(None)
        run_alive.set_mark_file(None)
        problem_report.set_root(None)
        self.folder.cleanup()

    # ------------------------------------------------------------ the mark

    def test_marked_while_it_runs_and_gone_after(self):
        with problem_report.run_scope(SimpleNamespace(name=NAME)):
            data = json.loads(self.mark.read_text(encoding="utf-8"))
            self.assertEqual(os.getpid(), data["pid"])
            self.assertEqual(NAME, data["report"]["label"])
            self.assertTrue(data["report"]["single"])
        self.assertFalse(self.mark.exists())

    def test_stop_and_error_leave_no_mark(self):
        for error in (TaskDisabledException, RuntimeError):
            with self.subTest(error=error.__name__):
                with self.assertRaises(error):
                    with problem_report.run_scope(SimpleNamespace(name=NAME)):
                        self.assertTrue(self.mark.exists())
                        raise error()
                self.assertFalse(self.mark.exists())

    def test_a_trigger_task_leaves_no_mark(self):
        with problem_report.run_scope(SimpleNamespace(name=NAME), keep=False):
            self.assertFalse(self.mark.exists())

    def test_a_batch_keeps_its_own_mark(self):
        batch = SimpleNamespace(name="一键完成日常", child_tasks=[object()])
        with problem_report.run_scope(batch):
            self.assertFalse(self.mark.exists())
            run_report.begin("一键完成日常", "all", [("领取邮件", "领取邮件")])
            with problem_report.run_scope(SimpleNamespace(name="领取邮件")):
                pass
            data = json.loads(self.mark.read_text(encoding="utf-8"))
            self.assertEqual("一键完成日常", data["report"]["label"])

    def test_a_task_started_under_a_running_report_does_not_replace_it(self):
        run_report.begin("一键完成日常", "all", [("领取邮件", "领取邮件")])
        self.assertFalse(run_alive.begin_single(NAME))
        data = json.loads(self.mark.read_text(encoding="utf-8"))
        self.assertEqual("一键完成日常", data["report"]["label"])

    # ------------------------------------------------------- the next start

    def _cut_short(self, boot_after: float | None, events: str = ""):
        """A run begun 600 s ago whose log stops 60 s later; the PC started
        ``boot_after`` s after its last line (None: it was never restarted)."""
        started = time.time() - 600
        last = started + 60
        with mock.patch.object(run_alive.time, "time", return_value=started):
            self.assertTrue(run_alive.begin_single(NAME))
        data = json.loads(self.mark.read_text(encoding="utf-8"))
        data["pid"] = 999999
        self.mark.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        stamp = datetime.fromtimestamp(last).strftime("%Y-%m-%d %H:%M:%S")
        (self.logs / "ok-script.log").write_text(
            f"{stamp},440 INFO Thread-5 StoryTask:当前画面 跳过对话确认\n", encoding="utf-8")
        boot = started - 5000 if boot_after is None else last + boot_after
        with (
            mock.patch.object(run_alive, "_boot_time", return_value=boot),
            mock.patch.object(run_alive, "_read_windows_events",
                              side_effect=lambda log="Application", *_: events if log == "System" else ""),
        ):
            report = run_alive.recover(logs=self.logs, own_started=time.time() - 10,
                                       alive=lambda pid, started: False)
        self.assertIsNotNone(report)
        self.assertTrue(report["single"])
        self.assertAlmostEqual(last, report["finished"], delta=2)
        self.assertFalse(self.mark.exists())
        self.assertFalse(self.reports.exists(), "a single run has no 结算")
        record = problem_report.find(NAME, report["finished"])
        self.assertIsNotNone(record)
        self.assertIn("跳过对话确认", Path(record["log_path"]).read_text(encoding="utf-8"))
        self.assertLess(len(record["problem"]["note"]), problem_report.NOTE_CHARS)
        return report, record["problem"]

    def test_tool_gone_pc_kept_running(self):
        report, problem = self._cut_short(None)
        self.assertFalse(report["pc_restarted"])
        self.assertIn("工具意外关闭", problem["note"])
        self.assertNotIn("重新开过机", problem["note"])

    def test_pc_restarted_without_a_windows_record_claims_no_cause(self):
        report, problem = self._cut_short(100)
        self.assertTrue(report["pc_restarted"])
        self.assertIn("重新开过机", problem["note"])
        self.assertNotIn("多半是电脑自己断的", problem["note"])
        self.assertNotIn("pc_down", problem)

    def test_power_lost_or_frozen(self):
        _report, problem = self._cut_short(100, shutdown_event(time.time() - 400))
        self.assertIn("没有正常关机", problem["note"])
        self.assertIn("多半是电脑自己断的", problem["note"])

    def test_blue_screen_gives_its_code(self):
        _report, problem = self._cut_short(100, shutdown_event(time.time() - 400, 0x133))
        self.assertIn("蓝屏，代码 0x00000133", problem["note"])
        self.assertIn("0x00000133", problem["pc_down"])

    def test_an_older_bad_shutdown_is_not_this_one(self):
        _report, problem = self._cut_short(100, shutdown_event(time.time() - 90000))
        self.assertNotIn("pc_down", problem)


if __name__ == "__main__":
    unittest.main()
