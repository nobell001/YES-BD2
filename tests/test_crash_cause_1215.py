"""Crash notices that blame a harmless dump (players 2026-12-15: 「上次跑到
「活動每日戰鬥」/「每日跑商」时工具意外关闭了…程序当掉时写了 crash-…log」).

faulthandler on Windows also writes exceptions Windows hands on and someone
handles: COM's 0x8001010d (RPC_E_CANTCALLOUT_ININPUTSYNCCALL).  Leo's own PC
wrote one from the Qt main loop a day after the start, the tool running on;
4 of its 6 crash logs are only that.  The notice must not call that a crash,
and for a real one it says where, so a photo of the 问题摘要 is enough."""

import tempfile
import time
import unittest
from pathlib import Path

from src.tasks import problem_report, run_alive, run_report

LABEL = "一键完成日常"
ROWS = [("领取邮件", "领取邮件"), ("活动每日战斗", "活动每日战斗")]
ROOT = "\\".join(["C:", "Users", "somebody", "AppData", "Local", "yes-bd2", "data", "apps",
                  "yes-bd2"])


def frame(path: str, line: int, func: str) -> str:
    return f'  File "{ROOT}\\{path}", line {line} in {func}\n'


# The shape of Leo's crash-20261208-170929.log (user folder replaced).
HARMLESS = (
    "Windows fatal exception: code 0x8001010d\n\n"
    "Thread 0x00008ba0 (most recent call first):\n"
    + frame("working\\src\\ui\\shell\\hotkeys.py", 305, "_run")
    + frame("python\\Lib\\threading.py", 1012, "run")
    + "\nCurrent thread 0x000055bc (most recent call first):\n"
    + frame("working\\ok\\__init__.py", 484, "exec")
    + frame("working\\main.py", 333, "<module>")
)

REAL = (
    "Windows fatal exception: access violation\n\n"
    "Thread 0x00000b14 (most recent call first):\n"
    + frame("python\\Lib\\threading.py", 355, "wait")
    + "\nCurrent thread 0x00002fa0 (most recent call first):\n"
    + frame("working\\src\\capture\\hdr_wgc.py", 211, "convert_dx_frame")
    + frame("working\\src\\compat\\windows_graphics.py", 230, "process_next_frame")
    + frame("working\\src\\compat\\windows_graphics.py", 405, "pull_frame")
)


class CrashCauseTest(unittest.TestCase):
    def test_handled_com_dump_is_no_crash(self):
        self.assertIsNone(run_alive.crash_cause(HARMLESS))
        self.assertIsNone(run_alive.crash_cause(HARMLESS + "\n" + HARMLESS))

    def test_real_crash_says_where(self):
        cause = run_alive.crash_cause(REAL)
        self.assertEqual("access violation", cause["kind"])
        self.assertEqual(
            ["hdr_wgc.py:211 convert_dx_frame", "windows_graphics.py:230 process_next_frame"],
            cause["frames"],
        )

    def test_last_real_dump_wins_over_harmless_ones(self):
        cause = run_alive.crash_cause(HARMLESS + "\n" + REAL + "\n" + HARMLESS)
        self.assertEqual("access violation", cause["kind"])
        self.assertEqual("hdr_wgc.py:211 convert_dx_frame", cause["frames"][0])

    def test_dump_written_into_another_threads_line(self):
        # crash-20261022-095936.log: two dumps at once, the second one starts
        # in the middle of the first one's 「  File 」.
        text = (
            HARMLESS.split("\nCurrent")[0]
            + "  File Windows fatal exception: access violation\n\n"
            + "Current thread 0x1 (most recent call first):\n"
            + frame("python\\Lib\\site-packages\\psutil\\_pswindows.py", 684, "wrapper")
        )
        cause = run_alive.crash_cause(text)
        self.assertEqual("access violation", cause["kind"])
        self.assertEqual(["_pswindows.py:684 wrapper"], cause["frames"])

    def test_crash_outside_python(self):
        text = ("Windows fatal exception: code 0xc0000374\n\n"
                "Current thread 0x1 (most recent call first):\n  <no Python frame>\n")
        cause = run_alive.crash_cause(text)
        self.assertEqual("code 0xc0000374", cause["kind"])
        self.assertEqual([], cause["frames"])


class CrashNoticeTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.logs = root / "logs"
        self.logs.mkdir()
        run_report.set_report_file(str(root / "run_reports.json"))
        run_alive.set_mark_file(str(root / "run_in_progress.json"))
        problem_report.set_root(str(root / "problem_report"))

    def tearDown(self):
        run_report.finish(run_report.ENDED_STOPPED)
        run_report.set_report_file(None)
        run_alive.set_mark_file(None)
        problem_report.set_root(None)
        self.folder.cleanup()

    def _forget_own_pid(self):
        """The mark looks written by another (gone) process."""
        import json

        mark = run_alive.mark_path()
        data = json.loads(mark.read_text(encoding="utf-8"))
        data["pid"] = 999999
        mark.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with run_report._lock:
            run_report._active = None

    def _record(self, crash_text: str) -> dict:
        run_report.begin(LABEL, "all", ROWS)
        run_report.row_started("领取邮件")
        run_report.row_ended("领取邮件", run_report.DONE)
        run_report.row_started("活动每日战斗")
        (self.logs / "crash-20261215-092613.log").write_text(crash_text, encoding="utf-8")
        self._forget_own_pid()
        report = run_alive.recover(logs=self.logs, own_started=time.time() + 5,
                                   alive=lambda pid, started: False)
        self.assertIsNotNone(report)
        return problem_report.find(LABEL, report["finished"])

    def test_harmless_dump_is_not_called_a_crash(self):
        record = self._record(HARMLESS)
        note = record["problem"]["note"]
        self.assertNotIn("程序当掉时写了", note)
        self.assertIn("没有当掉记录", note)
        self.assertIn("crash-20261215-092613.log", note)
        self.assertNotIn("crash_cause", record["problem"])
        # The file still goes to the author with the record.
        whole = Path(record["log_path"]).read_text(encoding="utf-8")
        self.assertIn("0x8001010d", whole)
        self.assertNotIn("somebody", whole)

    def test_real_crash_note_says_where(self):
        record = self._record(REAL)
        note = record["problem"]["note"]
        self.assertIn("程序当掉时写了 crash-20261215-092613.log", note)
        self.assertIn("access violation", note)
        self.assertIn("hdr_wgc.py:211 convert_dx_frame", note)
        self.assertNotIn("somebody", note)
        self.assertLessEqual(len(note), problem_report.NOTE_CHARS)
        self.assertIn("hdr_wgc.py:211", record["problem"]["crash_cause"])


if __name__ == "__main__":
    unittest.main()
