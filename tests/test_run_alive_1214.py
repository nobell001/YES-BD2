"""一键日常 runs the tool did not live to finish (player 2026-12-14
「跑到11项左右的进度的时候自行退出，也没报错」): the next start says where it
broke off and keeps the crash log in the 问题回报."""

import json
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from src.tasks import problem_report, run_alive, run_report

LABEL = "一键完成日常"
ROWS = [("领取邮件", "领取邮件"), ("亲密度谈心", "亲密度谈心"), ("跑商", "每日跑商"), ("领取任务奖励", "领取任务奖励")]


def stamp(ts: float) -> str:
    moment = datetime.fromtimestamp(ts)
    return moment.strftime("%Y-%m-%d %H:%M:%S") + f",{int(ts * 1000) % 1000:03d}"


# A crash path under a Windows user folder, joined here so this public file
# holds no literal user folder (scripts/export_public.py scans for one).
WINDOWS_USER_PATH = "\\".join(
    ["C:", "Users", "somebody", "AppData", "Local", "yes-bd2", "onnxocr", "x.py"]
)


class RunAliveTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.reports = root / "run_reports.json"
        self.mark = root / "run_in_progress.json"
        self.problems = root / "problem_report"
        self.logs = root / "logs"
        self.logs.mkdir()
        run_report.set_report_file(str(self.reports))
        run_alive.set_mark_file(str(self.mark))
        problem_report.set_root(str(self.problems))

    def tearDown(self):
        run_report.finish(run_report.ENDED_STOPPED)  # never leave an active run
        run_report.set_report_file(None)
        run_alive.set_mark_file(None)
        problem_report.set_root(None)
        self.folder.cleanup()

    def _run_until_trade(self):
        run_report.begin(LABEL, "all", ROWS)
        run_report.row_started("领取邮件")
        run_report.row_ended("领取邮件", run_report.DONE)
        run_report.row_started("亲密度谈心")
        run_report.row_ended("亲密度谈心", run_report.SKIP, "今天已经做完")
        run_report.row_started("跑商")

    def _gone(self):
        """The process that wrote the mark died with it (no finish)."""
        data = json.loads(self.mark.read_text(encoding="utf-8"))
        data["pid"] = 999999
        self.mark.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with run_report._lock:
            run_report._active = None

    def test_the_running_report_is_marked_while_it_runs(self):
        self._run_until_trade()
        data = json.loads(self.mark.read_text(encoding="utf-8"))
        self.assertEqual(os.getpid(), data["pid"])
        self.assertEqual("跑商", data["report"]["current"])
        states = {row["key"]: row["state"] for row in data["report"]["rows"]}
        self.assertEqual(run_report.DONE, states["领取邮件"])
        self.assertEqual(run_report.RUN, states["跑商"])

    def test_a_normal_end_removes_the_mark(self):
        self._run_until_trade()
        run_report.finish(run_report.ENDED_FAILED)
        self.assertFalse(self.mark.exists())
        self.assertIsNone(run_alive.recover(alive=lambda pid, started: False))

    def test_next_start_ends_the_run_where_it_broke_off(self):
        started = time.time() - 600
        self._run_until_trade()
        with run_report._lock:
            run_report._active["started"] = started
        run_report.row_started("跑商")  # mark again with the earlier start
        crash = self.logs / "crash-20261214-100000.log"
        crash.write_text(
            "Windows fatal exception: access violation\n\nThread 0x1 (most recent call first):\n"
            f'  File "{WINDOWS_USER_PATH}", line 9 in infer\n',
            encoding="utf-8",
        )
        (self.logs / "crash-20261214-110000.log").write_text("", encoding="utf-8")  # this start's
        log_lines = [
            f"{stamp(started - 100)} INFO MainThread 上一次运行的东西\n",
            f"{stamp(started + 10)} INFO executor 一键完成日常：开始 跑商。\n",
            f"{stamp(started + 20)} WARNING executor 跑商：等商店页\n",
            "Traceback (most recent call last):\n",
            f"{stamp(time.time() + 50)} INFO MainThread 这一次打开工具\n",
        ]
        (self.logs / "ok-bd2.log").write_text("".join(log_lines), encoding="utf-8")
        self._gone()

        report = run_alive.recover(logs=self.logs, own_started=time.time() + 40,
                                   alive=lambda pid, started: False)

        self.assertIsNotNone(report)
        self.assertEqual(run_report.ENDED_ERROR, report["ended"])
        self.assertTrue(report["crashed"])
        self.assertIn("「每日跑商」", report["notice"])
        self.assertIn("意外关闭", report["notice"])
        rows = {row["key"]: row for row in report["rows"]}
        self.assertEqual(run_report.FAIL, rows["跑商"]["state"])
        self.assertEqual(run_alive.CRASH_ROW_NOTE, rows["跑商"]["note"])
        self.assertEqual(run_report.DONE, rows["领取邮件"]["state"])
        self.assertEqual(run_report.WAIT, rows["领取任务奖励"]["state"])
        # Saved like any ended run: the 结算 / 上次运行 read it.
        self.assertEqual(report["finished"], run_report.load(LABEL)["finished"])
        self.assertFalse(self.mark.exists())
        # The 问题回报 has it, with the crash log and the run's lines only.
        record = problem_report.find(LABEL, report["finished"])
        self.assertIsNotNone(record)
        self.assertEqual("error", record["ended"])
        self.assertEqual("每日跑商", record["problem"]["task"])
        self.assertEqual("crash-20261214-100000.log", record["problem"]["crash_log"])
        whole = Path(record["log_path"]).read_text(encoding="utf-8")
        self.assertIn("access violation", whole)
        self.assertNotIn("somebody", whole)  # no Windows user name
        self.assertIn("等商店页", whole)
        self.assertIn("Traceback", whole)
        self.assertNotIn("上一次运行的东西", whole)
        self.assertNotIn("这一次打开工具", whole)

    def test_no_crash_log_says_so(self):
        self._run_until_trade()
        self._gone()
        report = run_alive.recover(logs=self.logs, alive=lambda pid, started: False)
        record = problem_report.find(LABEL, report["finished"])
        self.assertIn("没有当掉记录", record["problem"]["note"])

    def test_a_copy_still_running_is_left_alone(self):
        self._run_until_trade()
        self._gone()
        self.assertIsNone(run_alive.recover(logs=self.logs, alive=lambda pid, started: True))
        self.assertTrue(self.mark.exists())

    def test_this_copy_never_recovers_its_own_run(self):
        self._run_until_trade()
        self.assertIsNone(run_alive.recover(logs=self.logs, alive=lambda pid, started: False))
        self.assertTrue(self.mark.exists())

    def test_closing_the_tool_is_no_crash(self):
        self._run_until_trade()
        run_alive.note_quit()
        self.assertFalse(self.mark.exists())

    def test_ending_never_removes_another_copys_mark(self):
        self._run_until_trade()
        self._gone()
        run_alive.clear()
        self.assertTrue(self.mark.exists())

    def test_a_later_saved_run_is_kept(self):
        self._run_until_trade()
        self._gone()
        later = {"label": LABEL, "started": time.time() + 100, "finished": time.time() + 200,
                 "ended": run_report.ENDED_DONE, "rows": []}
        self.reports.write_text(json.dumps({LABEL: later}, ensure_ascii=False), encoding="utf-8")
        run_alive.recover(logs=self.logs, alive=lambda pid, started: False)
        self.assertEqual(run_report.ENDED_DONE, run_report.load(LABEL)["ended"])

    def test_between_two_items_names_the_last_one_that_ran(self):
        run_report.begin(LABEL, "all", ROWS)
        run_report.row_started("领取邮件")
        run_report.row_ended("领取邮件", run_report.DONE)
        self._gone()
        report = run_alive.recover(logs=self.logs, alive=lambda pid, started: False)
        self.assertIn("跑完「领取邮件」后", report["notice"])
        self.assertFalse(any(row["state"] == run_report.FAIL for row in report["rows"]))

    def test_rotated_log_comes_first(self):
        started = time.time() - 60
        (self.logs / "ok-bd2.log.2026-12-13").write_text(
            f"{stamp(started + 1)} INFO t 旧档\n", encoding="utf-8")
        (self.logs / "ok-bd2.log").write_text(
            f"{stamp(started + 2)} ERROR t 新档\n", encoding="utf-8")
        lines = run_alive.run_lines(self.logs, started, time.time())
        self.assertEqual(["旧档", "新档"], [text.split()[-1] for _at, _level, text in lines])
        self.assertEqual(40, lines[-1][1])


if __name__ == "__main__":
    unittest.main()
