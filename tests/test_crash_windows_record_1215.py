"""Crash records carry Windows' own record of the crash (Leo 2026-12-15
「最少以後用戶反饋 你要能明確拿到原因」).

Players' crash logs (YES-BD2 #122 #128 #129) show only the Python line that
was running (our paintEvent), never which DLL broke.  Windows writes every
crash to the Application event log (event 1000: module, offset, exception
code), readable without admin; the next start puts it on the 问题摘要 and at
the top of the full record.  Also: ok-script writes logs/ok-script.log, not
src/config.py's ok-bd2.log, so the crashed run's own lines were never found."""

import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from src.tasks import problem_report, run_alive, run_report

LABEL = "一键完成日常"
ROWS = [("领取邮件", "领取邮件"), ("每周跑图", "每周跑图")]
USER_PATH = "\\".join(["C:", "Users", "somebody", "AppData", "Local", "yes-bd2", "data", "apps",
                        "yes-bd2", "python"])


def event(pid: int, at: float, module="Qt6Gui.dll", offset="0x0000000000068af0",
          app="pythonw.exe", named=True) -> str:
    stamp = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f0Z")
    values = [
        ("AppName", app), ("AppVersion", "3.12.10150.1013"), ("AppTimeStamp", "67f4a1b2"),
        ("ModuleName", module), ("ModuleVersion", "6.9.1.0"), ("ModuleTimeStamp", "6823c0de"),
        ("ExceptionCode", "c0000005"), ("FaultingOffset", offset), ("ProcessId", hex(pid)),
        ("ProcessCreationTime", "0x1dc6d5e1a2b3c4d"), ("AppPath", f"{USER_PATH}\\{app}"),
        ("ModulePath", f"{USER_PATH}\\Lib\\site-packages\\PySide6\\{module}"),
    ]
    data = "".join(
        f"<Data Name='{name}'>{value}</Data>" if named else f"<Data>{value}</Data>"
        for name, value in values
    )
    return (
        "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
        "<Provider Name='Application Error'/><EventID Qualifiers='0'>1000</EventID>"
        f"<TimeCreated SystemTime='{stamp}'/><Channel>Application</Channel></System>"
        f"<EventData>{data}</EventData></Event>"
    )


class WindowsRecordParseTest(unittest.TestCase):
    def test_reads_named_fields(self):
        now = time.time()
        events = run_alive.windows_crashes(event(0x5944, now) + "\r\n" + event(7, now - 9))
        self.assertEqual(2, len(events))
        self.assertEqual("Qt6Gui.dll", events[0]["ModuleName"])
        self.assertEqual("c0000005", events[0]["ExceptionCode"])
        self.assertAlmostEqual(now, events[0]["at"], delta=1.5)

    def test_reads_unnamed_fields_of_older_windows(self):
        events = run_alive.windows_crashes(event(0x5944, time.time(), named=False))
        self.assertEqual("Qt6Gui.dll", events[0]["ModuleName"])
        self.assertEqual("0x5944", events[0]["ProcessId"])

    def test_picks_the_crashed_process_inside_the_run(self):
        now = time.time()
        xml = (event(0x1111, now, module="ntdll.dll")            # another process
               + event(0x5944, now - 7200, module="old.dll")     # same pid, long before
               + event(0x5944, now - 30))
        found = run_alive.windows_crash(0x5944, now - 600, now, xml)
        self.assertEqual("Qt6Gui.dll", found["ModuleName"])
        self.assertIsNone(run_alive.windows_crash(0x2222, now - 600, now, xml))

    def test_no_event_log_off_windows_or_garbage(self):
        self.assertEqual([], run_alive.windows_crashes(""))
        self.assertEqual([], run_alive.windows_crashes("<Event>broken"))
        self.assertIsNone(run_alive.windows_crash(1, 0, time.time(), ""))

    def test_words(self):
        words = run_alive._windows_words(run_alive.windows_crashes(event(1, time.time()))[0])
        self.assertEqual("Windows 记录：当在 Qt6Gui.dll 6.9.1.0 +0x68af0，错误码 0xc0000005", words)


class CrashRecordTest(unittest.TestCase):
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

    def _record(self, crash_text: str | None, events_xml: str, gone_pid=0x5944) -> dict:
        run_report.begin(LABEL, "all", ROWS)
        run_report.row_started("领取邮件")
        run_report.row_ended("领取邮件", run_report.DONE)
        run_report.row_started("每周跑图")
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        (self.logs / "ok-script.log").write_text(
            f"{stamp},123 INFO Thread-5 map_trade:跑图：走到第 3 格\n", encoding="utf-8")
        if crash_text is not None:
            (self.logs / "crash-20261215-192614.log").write_text(crash_text, encoding="utf-8")
        mark = run_alive.mark_path()
        data = json.loads(mark.read_text(encoding="utf-8"))
        data["pid"] = gone_pid
        mark.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with run_report._lock:
            run_report._active = None
        with mock.patch.object(run_alive, "_read_windows_events", return_value=events_xml):
            report = run_alive.recover(logs=self.logs, own_started=time.time() + 5,
                                       alive=lambda pid, started: False)
        self.assertIsNotNone(report)
        return problem_report.find(LABEL, report["finished"])

    def test_paint_crash_gets_the_dll(self):
        crash = ("Windows fatal exception: access violation\n\n"
                 "Current thread 0x1 (most recent call first):\n"
                 '  File "C:\\x\\working\\src\\ui\\shell\\sidebar.py", line 295 in paintEvent\n')
        record = self._record(crash, event(0x5944, time.time()))
        note = record["problem"]["note"]
        self.assertIn("sidebar.py:295 paintEvent", note)
        self.assertIn("Qt6Gui.dll 6.9.1.0 +0x68af0", note)
        self.assertIn("0xc0000005", note)
        self.assertLessEqual(len(note), problem_report.NOTE_CHARS)
        self.assertIn("Qt6Gui.dll", record["problem"]["crash_windows"])
        whole = Path(record["log_path"]).read_text(encoding="utf-8")
        self.assertTrue(whole.startswith("===== Windows 当机记录"), whole[:80])
        self.assertIn("FaultingOffset: 0x0000000000068af0", whole)
        self.assertNotIn("somebody", whole)
        # The run's own lines come from ok-script.log.
        self.assertIn("跑图：走到第 3 格", whole)

    def test_windows_record_overrides_a_harmless_only_crash_log(self):
        harmless = ("Windows fatal exception: code 0x8001010d\n\n"
                    "Current thread 0x1 (most recent call first):\n"
                    '  File "C:\\x\\working\\main.py", line 345 in <module>\n')
        record = self._record(harmless, event(0x5944, time.time(), module="ucrtbase.dll"))
        note = record["problem"]["note"]
        self.assertIn("工具是当掉的", note)
        self.assertNotIn("不是当掉", note)
        self.assertIn("ucrtbase.dll", note)

    def test_no_windows_record_keeps_old_words(self):
        record = self._record(None, event(0x1111, time.time()))
        self.assertIn("没有当掉记录（crash log）", record["problem"]["note"])
        self.assertNotIn("crash_windows", record["problem"])


class ToolLogNameTest(unittest.TestCase):
    def test_reads_ok_script_log_then_falls_back(self):
        with tempfile.TemporaryDirectory() as folder:
            logs = Path(folder)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            line = "{},00{} INFO MainThread {}\n"
            (logs / "ok-bd2.log").write_text(line.format(stamp, 1, "x:old"), encoding="utf-8")
            since = time.time() - 60

            def texts():
                return [t for _, _, t in run_alive.run_lines(logs, since, time.time() + 5)]

            self.assertEqual(["MainThread x:old"], texts())
            (logs / "ok-script.log").write_text(line.format(stamp, 2, "y:new"), encoding="utf-8")
            self.assertEqual(["MainThread y:new"], texts())


if __name__ == "__main__":
    unittest.main()
