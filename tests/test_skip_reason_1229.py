"""一键日常 says why an item was not run (YES-BD2 #202).

A 定时启动 slot's own list with two 周常 done the day before: the row said
「上次失败，约 8619 分钟后再试」, the last line 「跳过 7 项」, and nothing
named the five items that the slot's list did not have.
"""

import os
import tempfile
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.tasks import run_report, scheduler
from src.tasks.DailyBatchTask import RUN_MODE_INCOMPLETE, DailyBatchChild, DailyBatchTask
from src.tasks.run_history import RunHistoryStore, set_default_store
from src.utils import scheduled_start as ss


class Mail:
    pass


class Book:
    pass


class Talk:
    pass


class SkipReasonTest(unittest.TestCase):
    def ran(self, slot, book_ok=True, ticks=None, book_in_history=False):
        self.lines, self.calls = [], []

        def child(name):
            return SimpleNamespace(
                name=name,
                config={},
                info_clear=lambda: None,
                run=lambda: self.calls.append(name) or True,
            )

        children = {Mail: child("领取邮件"), Book: child("末日之书"), Talk: child("格鲁Talk")}
        task = object.__new__(DailyBatchTask)
        task.untick_weekly_done = False
        task.child_tasks = (
            DailyBatchChild("末日之书", Book, weekly=True),
            DailyBatchChild("格鲁Talk", Talk),
            DailyBatchChild("领取邮件", Mail),
        )
        task.config = ticks or {"领取邮件": True, "末日之书": True, "格鲁Talk": True}
        task.info = {}
        task.info_set = task.info.__setitem__
        task.log_info = lambda text, **_k: self.lines.append(text)
        task.log_warning = task.log_error = lambda *_a, **_k: None
        task._executor = SimpleNamespace(
            get_task_by_class=children.get, reset_scene=lambda **_kwargs: None
        )
        ended = {}
        task._maybe_close_game_after_daily = lambda done, before: ended.update(before=before)
        task._maybe_shutdown_after_daily = lambda *_: None
        task._plan_close_clone = lambda *_, **__: None
        if slot is not None:
            ss.mark_run_pending(True, tasks=slot)
        self.addCleanup(ss.mark_run_pending, False)
        with tempfile.TemporaryDirectory() as folder:
            due = scheduler.TaskScheduleStore(f"{folder}/schedule.json")
            due._records["末日之书"] = {
                "next_run": time.time() + 8619 * 60,
                "ok": book_ok,
                "failures": 0 if book_ok else 1,
            }
            history = RunHistoryStore(f"{folder}/history.json")
            if book_in_history:
                history.record_task_done(
                    SimpleNamespace(name="末日之书", start_time=0, info={"状态": "完成。"})
                )
            set_default_store(history)
            scheduler.set_default_store(due)
            run_report.set_report_file(f"{folder}/reports.json")
            try:
                self.assertTrue(task.run(RUN_MODE_INCOMPLETE))
                rows = run_report.latest()["rows"]
            finally:
                set_default_store(None)
                scheduler.set_default_store(None)
                run_report.set_report_file(None)
        self.before = ended["before"]
        return {row["key"]: row for row in rows}

    def test_a_weekly_item_done_this_week_is_not_called_failed(self):
        rows = self.ran(["末日之书", "领取邮件"])
        self.assertEqual("本周已经做完", rows["末日之书"]["note"])
        self.assertEqual(["领取邮件"], self.calls)
        self.assertEqual(["末日之书"], self.before)  # done, for 做完关机
        self.assertIn("一键完成日常：末日之书 本周已经做完，跳过。", self.lines)

    def test_a_real_failure_keeps_its_wait(self):
        rows = self.ran(["末日之书", "领取邮件"], book_ok=False)
        self.assertIn("上次失败", rows["末日之书"]["note"])
        self.assertEqual([], self.before)

    def test_what_the_slot_did_not_pick_is_named(self):
        self.ran(["末日之书", "领取邮件"])
        text = "\n".join(self.lines)
        self.assertIn("没选、所以没跑：格鲁Talk。", text)
        self.assertIn("其中首页有勾的：格鲁Talk。", text)
        self.assertIn("一键完成日常完成：已执行 1 项，跳过 1 项。", self.lines)

    def test_unticked_items_are_named_and_not_counted(self):
        self.ran(None, ticks={"领取邮件": True, "末日之书": False, "格鲁Talk": False})
        text = "\n".join(self.lines)
        self.assertIn("没有勾选、所以没跑：末日之书、格鲁Talk。", text)
        self.assertNotIn("首页有勾", text)
        self.assertIn("一键完成日常完成：已执行 1 项，跳过 0 项。", self.lines)

    def test_a_tick_the_tool_took_away_is_not_called_unticked(self):
        self.ran(
            None,
            ticks={"领取邮件": True, "末日之书": False, "格鲁Talk": False},
            book_in_history=True,
        )
        text = "\n".join(self.lines)
        self.assertIn("末日之书 本周已经做完，这次不用跑。", text)
        self.assertIn("没有勾选、所以没跑：格鲁Talk。", text)

    def test_one_item_run_alone_names_nothing(self):
        ss.set_run_tasks(["领取邮件"])
        self.ran(None)
        self.assertNotIn("没跑", "\n".join(self.lines))


if __name__ == "__main__":
    unittest.main()
