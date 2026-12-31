"""快速狩猎 狩猎场: a chosen stage that is locked in this 难度 (YES-BD2 #206).

Player 12-28 and 12-30 (v0.6.17, 简中 1080p full screen): on 史莱姆 days the
rice goes to 狩猎场 极难.  The ☰ window opened on another 难度, 极难 was
pressed, the first look at the list found a chosen stage, 确认 was grey, and
the row was skipped as 「极难关卡未解锁」: no rice used, event task 「使用米饭
0/60」, while the 问题摘要 said 「全部完成 · 没有失败」 (log lines; no picture).

Every stage has its own lock per 难度 (settle_1203_cn_menu_hunt: 8 locked,
6 7 9 open) and the radio can sit on a locked one (seen on the caves, #125),
so the note must say which stage it is and which are open.  The tool takes no
other stage or 难度 instead (Leo 12-30 「不要直接挑戰低難度的」「直接停下來說明」).
"""

import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication

from src.tasks import problem_report, run_report
from src.tasks import settle_quick_hunt as sqh
from src.ui.shell import problem_image
from src.utils import player_fix, report_upload
from tests.test_problem_report import Task
from tests.test_settle_quick_hunt import WindowFlow, frame, inside, read

NAMES = (
    "1.洛雷恩森林", "2.废弃矿山", "3.巨岩峡谷", "4.北部雪原", "5.沉没神殿",
    "6.封印指定室", "7.蜥蜴人祭坛", "8.角斗士竞技场", "9.守山人休息处", "10.黑色沼泽",
)
ROWS_Y = (421, 521, 621, 721)
WINDOW = cv2.resize(frame("settle_1203_cn_menu_hunt"), sqh.REFERENCE_SIZE)
TITLE = [("狩猎场 设置", 886, 252, 150, 32)]
# Notes of things done, or of nothing to do: no picture needed.
PLAIN_NOTES = {
    "BaseBD2Task.py": 1,  # 派遣已领
    "FreeDiamondTask.py": 1,  # claimed today already
    "GluTalkTask.py": 2,  # used up; the regulars' diamonds taken
    "JunkGearTask.py": 1,  # what was kept and why
    "PVPTask.py": 2,  # the movement setting; the count fought
    "RedemptionTowerTask.py": 1,  # swept
    "RewardClaimTasks.py": 5,  # nothing to claim; no vote now, or it is over
    "trader_buy.py": 1,  # bought already
    "trader_sell.py": 5,  # the player's own sale settings, no sale today
}
LOCK = "消灭该难度的首领后即可进行"


class StageFlow(WindowFlow):
    """The 狩猎场 window with its list: per-难度 locks, one radio, 确认 grey
    while the chosen stage is locked."""

    def __init__(self, chosen, open_stages, top=0, lock_read=True):
        super().__init__(WINDOW, TITLE, (805, 840))
        self.config = {sqh.HUNTING_GROUND.difficulty_key: "中游"}  # the picture's lit tab
        self.chosen = chosen
        self.open_stages = set(open_stages)
        self.top = top
        self.lock_read = lock_read
        self.logs = []

    def visible(self):
        return list(zip(range(self.top + 1, self.top + 5), ROWS_Y))

    def capture_frame(self):
        if not self.open:
            return self._page
        image = WINDOW.copy()
        for number, y in self.visible():
            colour = (215,) * 3 if number == self.chosen else (31,) * 3
            cv2.circle(image, (sqh.RADIO_X, y), 9, colour, -1)
        if self.chosen not in self.open_stages:
            image[800:845, 970:1175] = 80
        return image

    def _reference_boxes(self, frame, roi, name):
        if not self.open or roi != sqh.LIST_ROI:
            return super()._reference_boxes(frame, roi, name)
        rows = []
        for number, y in self.visible():
            rows.append((NAMES[number - 1], 638, y - 11, 140, 22))
            if number not in self.open_stages and self.lock_read:
                rows.append((LOCK, 965, y - 10, 262, 22))
        return inside(read(rows), roi)

    @staticmethod
    def _boxes_text(boxes):
        return " ".join(box.name for box in boxes)

    def scroll_client(self, _point, notches, after_sleep=0.0):
        self.top = max(0, min(len(NAMES) - 4, self.top + (1 if notches < 0 else -1)))

    def _click_reference(self, x, y, after_sleep=0.0):
        if self.open and x == sqh.RADIO_X:
            self.clicks.append((x, y))
            self.chosen = next(n for n, row_y in self.visible() if abs(row_y - y) < 20)
            return
        if self.open and abs(x - sqh.CANCEL_X) < 40:
            self.open = False
        if self.open and abs(x - sqh.CONFIRM_X) < 40 and self.chosen not in self.open_stages:
            self.clicks.append((x, y))
            return  # grey: nothing happens
        super()._click_reference(x, y, after_sleep)

    def log_info(self, line, *_args, **_kwargs):
        self.logs.append(line)

    def setup(self):
        with mock.patch.object(sqh.run_report, "add_current_note") as note:
            done = self._settle_hunt_setup(sqh.HUNTING_GROUND, 116)
        self.said = [call.args[0] for call in note.call_args_list]
        return done

    def radio_clicks(self):
        return [click for click in self.clicks if click[0] == sqh.RADIO_X]


class LockedStageTest(unittest.TestCase):
    def assert_left_alone(self, flow, chosen):
        self.assertEqual(chosen, flow.chosen)  # Leo 12-30: no other stage instead
        self.assertEqual([], flow.radio_clicks())
        self.assertFalse(any(abs(x - sqh.CONFIRM_X) < 40 for x, _y in flow.clicks), flow.clicks)
        self.assertFalse(flow.open)
        self.assertEqual([], flow.notes)  # skipped, not failed

    def test_locked_choice_stops_and_says_which(self):
        for top in (0, 3, 6):  # wherever the list opens
            with self.subTest(top=top):
                flow = StageFlow(chosen=top + 4, open_stages={1, 2}, top=top)
                self.assertFalse(flow.setup(), flow.logs)
                self.assert_left_alone(flow, top + 4)
                note = flow._settle_row_skip
                self.assertTrue(player_fix.is_fix(note))
                self.assertIn(f"中游选着的「{NAMES[top + 3]}」没解锁", note)
                self.assertIn(f"能打的：{NAMES[0]}、{NAMES[1]}）", note)

    def test_lock_line_unread_the_grey_confirm_tells(self):
        flow = StageFlow(chosen=9, open_stages={1, 2, 3, 4, 5, 6}, top=6, lock_read=False)
        self.assertFalse(flow.setup(), flow.logs)
        self.assert_left_alone(flow, 9)
        self.assertIn(NAMES[8], flow._settle_row_skip)
        self.assertNotIn("能打的：", flow._settle_row_skip)  # the other locks may be unread too

    def test_open_choice_is_kept(self):
        flow = StageFlow(chosen=3, open_stages=range(1, 11), top=1)
        self.assertTrue(flow.setup(), flow.logs)
        self.assertEqual(3, flow.chosen)
        self.assertEqual([], flow.radio_clicks())
        self.assertEqual([], flow.said)

    def test_open_choice_above_the_page_is_kept(self):
        flow = StageFlow(chosen=1, open_stages=range(1, 11), top=5)
        self.assertTrue(flow.setup(), flow.logs)
        self.assertEqual(1, flow.chosen)

    def test_no_choice_takes_the_last_open_stage(self):
        flow = StageFlow(chosen=None, open_stages={1, 2, 3})
        self.assertTrue(flow.setup(), flow.logs)
        self.assertEqual(3, flow.chosen)
        self.assertEqual([], flow.said)

    def test_nothing_open_is_skipped_not_failed(self):
        flow = StageFlow(chosen=4, open_stages=())
        self.assertFalse(flow.setup())
        self.assertIn("关卡未解锁，米饭未消耗", flow._settle_row_skip)
        self.assertEqual([], flow.notes)
        self.assertEqual([], flow.radio_clicks())
        self.assertFalse(flow.open)
        listed = next(line for line in flow.logs if "名单" in line)
        self.assertEqual(len(NAMES), listed.count("锁着"))


class DoneRunSaysItTest(unittest.TestCase):
    """The note of a part left out reaches the summary of a run that ended well."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        problem_report.set_root(folder.name)
        self.addCleanup(problem_report.set_root, None)

    def record(self, rows):
        with mock.patch.object(run_report, "load") as load:
            task = Task("一键完成日常")
            task.child_tasks = [object()]
            problem_report.begin(task)
            load.return_value = {
                "finished": problem_report.time.time(), "ended": "done", "rows": rows,
            }
            return problem_report.end(task, None)

    def test_marked_notes_lead_the_summary(self):
        rice = sqh.RICE_LOCKED_NOTE.format(row="狩猎场", difficulty="极难")
        record = self.record([
            {"name": "快速狩猎", "state": "done", "note": rice},
            {"name": "公会、小屋、酒馆", "state": "done", "note": "没有可领的"},
            {"name": "每日跑商", "state": "done", "note": player_fix.mark("没放制作料理")},
        ])
        self.assertIsNone(record["problem"])
        self.assertEqual(
            "快速狩猎：狩猎场极难关卡未解锁，米饭未消耗，请至设置页修改关卡\n每日跑商：没放制作料理",
            problem_image.fix_text(record),
        )
        lines = problem_image.summary_text(record).splitlines()
        self.assertIn("全部完成", lines[0])
        self.assertIn("狩猎场极难关卡未解锁", lines[1])
        self.assertIn("没放制作料理", lines[2])

    def run_with(self, keep, rows):
        """A done run that keeps pictures while it runs; its saved record."""
        with mock.patch.object(run_report, "load") as load:
            task = Task("一键完成日常")
            task.child_tasks = [object()]
            problem_report.begin(task)
            keep()
            load.return_value = {
                "finished": problem_report.time.time(), "ended": "done", "rows": rows,
            }
            problem_report.end(task, None)
        return problem_report.records()[0]

    def test_the_skipped_screen_is_in_the_report(self):
        rice = sqh.RICE_LOCKED_NOTE.format(row="狩猎场", difficulty="极难")
        record = self.run_with(
            lambda: problem_report.keep_skip_frame(rice, WINDOW),
            [{"name": "快速狩猎", "state": "done", "note": f"金币用完，{rice}"}],
        )
        [item] = record["skip_paths"]
        self.assertEqual(WINDOW.shape, cv2.imread(item["path"]).shape)
        packed = report_upload.bundle(record, names=[], picture=lambda _record: None)
        with zipfile.ZipFile(io.BytesIO(packed)) as archive:
            self.assertIn("skipped-1.jpg", archive.namelist())
            self.assertNotIn("skip_paths", archive.read("report.json").decode("utf-8"))

    def test_a_try_that_worked_later_leaves_no_picture(self):
        record = self.run_with(
            lambda: problem_report.keep_skip_frame(player_fix.mark("没放制作料理"), WINDOW),
            [{"name": "每日跑商", "state": "done", "note": ""}],
        )
        self.assertNotIn("skip_paths", record)

    def test_few_pictures_one_per_note(self):
        notes = [player_fix.mark(f"第{n}件") for n in range(problem_report.SKIP_FRAMES + 3)]

        def keep():
            for note in notes + notes:
                problem_report.keep_skip_frame(note, WINDOW)

        record = self.run_with(keep, [{"name": "跑图", "state": "done", "note": "，".join(notes)}])
        self.assertEqual(problem_report.SKIP_FRAMES, len(record["skip_paths"]))

    def test_old_pictures_go_with_their_record(self):
        note = player_fix.mark("没放制作料理")
        record = self.run_with(
            lambda: problem_report.keep_skip_frame(note, WINDOW),
            [{"name": "每日跑商", "state": "done", "note": note}],
        )
        self.assertEqual(1, len(problem_report._frame_files(record)))

    def test_any_skip_note_keeps_the_last_screen(self):
        note = "没换预设队伍：没打开「角色」页"

        def keep():
            problem_report.note_frame(WINDOW)
            run_report.add_skip_note(note)

        record = self.run_with(keep, [{"name": "活动每日战斗", "state": "done", "note": note}])
        self.assertEqual([note], [item["note"] for item in record["skip_paths"]])
        self.assertIn(f"跳过：{note}", problem_image.summary_text(record))
        self.app = QApplication.instance() or QApplication([])
        self.assertFalse(problem_image.render(record).isNull())

    def test_the_screen_a_step_gave_up_on_wins_over_the_way_home(self):
        home = np.full_like(WINDOW, 255)

        def keep():
            problem_report.note_give_up(Task("一键完成日常"), WINDOW)
            problem_report.note_frame(home)
            problem_report.keep_skip_frame("我的小屋没打开，跳过", own=True)

        record = self.run_with(keep, [{"name": "公会", "state": "done", "note": ""}])
        shown = cv2.imread(record["skip_paths"][0]["path"])
        self.assertLess(abs(float(shown.mean()) - float(WINDOW.mean())), 3)

    def test_a_part_done_again_leaves_only_the_new_try(self):
        def keep():
            problem_report.keep_skip_frame("第3章回主城失败", WINDOW, own=True)
            problem_report.keep_skip_frame("第4章回主城失败", WINDOW, own=True)
            problem_report.forget_skip_frames("第3章")

        record = self.run_with(keep, [{"name": "跑图", "state": "done", "note": ""}])
        self.assertEqual(["第4章回主城失败"], [item["note"] for item in record["skip_paths"]])

    def test_player_fix_say_keeps_the_screen(self):
        def keep():
            problem_report.note_frame(WINDOW)
            player_fix.say(mock.Mock(), "技能栏是空的", "请放上去")

        record = self.run_with(keep, [{"name": "跑图", "state": "done", "note": ""}])
        self.assertEqual(1, len(record["skip_paths"]))

    def test_every_plain_note_is_one_about_something_done(self):
        """A new ``add_current_note`` must be looked at: something left out
        goes through ``add_skip_note``, which keeps the screen."""
        found = {}
        for path in sorted(Path("src").rglob("*.py")):
            count = path.read_text(encoding="utf-8").count("run_report.add_current_note(")
            if count:
                found[path.name] = count
        self.assertEqual(PLAIN_NOTES, found)

    def test_a_clean_run_says_nothing(self):
        record = self.record([{"name": "快速狩猎", "state": "done", "note": "米饭 0"}])
        self.assertEqual("", problem_image.fix_text(record))


if __name__ == "__main__":
    unittest.main()
