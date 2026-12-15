"""人气投票 voting-ticket claim (Leo 2026-12-03 「多一個限時日常 … 只要點領取就好」)."""

import unittest
from types import SimpleNamespace

from src.tasks.RewardClaimTasks import (
    VOTE_CLAIM_BUTTON,
    VOTE_ENTRY_ROI,
    VOTE_PAGE_BUTTONS_ROI,
    VoteRewardTask,
    vote_entry_point,
)
from src.utils import game_text


def boxes(rows, traditional=True):
    return [
        SimpleNamespace(name=game_text.to_tool_text(text, traditional), x=x, y=y, width=w, height=h)
        for text, x, y, w, h in rows
    ]


# Leo's 4K 繁中 home frame (12-03), right column labels in 1080p boxes.
HOME_RIGHT = [
    ("戰術教材", 1520, 293, 82, 22),
    ("通行證", 1630, 293, 60, 22),
    ("快速狩獵", 1718, 293, 82, 22),
    ("人氣投票", 1510, 408, 66, 22),
]
VOTE_BUTTONS = [
    ("榮譽殿堂", 604, 962, 80, 26),
    ("人氣投票", 814, 962, 80, 26),
    ("總排名", 1036, 962, 62, 26),
    ("投票券任務", 1228, 962, 100, 26),
]


class EntryTest(unittest.TestCase):
    def test_icon_above_its_label_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                self.assertEqual((1543, 368), vote_entry_point(boxes(HOME_RIGHT, traditional)))

    def test_no_label_is_no_entry(self):
        self.assertIsNone(vote_entry_point(boxes(HOME_RIGHT[:3])))

    def test_rois_hold_the_measured_controls(self):
        x, y, w, h = VOTE_ENTRY_ROI
        label = HOME_RIGHT[3]
        self.assertTrue(x <= label[1] and label[1] + label[3] <= x + w and y <= label[2] <= y + h)
        x, y, w, h = VOTE_PAGE_BUTTONS_ROI
        for _text, bx, by, bw, _bh in VOTE_BUTTONS:
            self.assertTrue(x <= bx and bx + bw <= x + w and y <= by <= y + h)
        # 全部领取 at (1080, 814), 取消 at (840, 814) stays outside the button ROI.
        x, y, w, h = VOTE_CLAIM_BUTTON.roi
        self.assertTrue(x <= 1080 <= x + w and y <= 814 <= y + h)
        self.assertFalse(x <= 840 <= x + w)


class FlowTest(unittest.TestCase):
    def task(self, home_boxes):
        task = object.__new__(VoteRewardTask)
        task.name = "领取人气投票"
        task._why = ""
        task.calls = []
        task.config = {}
        task.info_set = lambda *_args: None
        task.log_info = lambda *_args: None
        task._wait_for_home_confirmation = lambda *_args, **_kw: True
        reads = {VOTE_ENTRY_ROI: home_boxes, VOTE_PAGE_BUTTONS_ROI: boxes(VOTE_BUTTONS, False)}
        task._wait_boxes = lambda roi, *_args, **_kw: reads.get(roi, [])
        task._open_page_from_home = lambda label, point, _keys: task.calls.append(("open", label, point)) or True
        popup = {"open": False}
        task._popup_open = lambda: popup["open"]

        def press(label, press_fn, confirmed, **_kw):
            task.calls.append(("press", label))
            popup["open"] = label == "投票券任务"
            return True

        task.press_and_confirm = press
        task._claim_all = lambda label, button, _keys: task.calls.append(("claim", label)) or True
        task.capture_frame = lambda: None
        # A red ◆ on 投票券任务: something to claim (no ◆: tests in test_vote_stuck_1214).
        task._missions_badge_shown = lambda: True
        task._reference_boxes = lambda *_args: boxes([("取消", 800, 800, 60, 28)], False)
        task._click_reference = lambda x, y, after_sleep=0.0: task.calls.append(("click", x, y))
        task._save_flow_diagnostic = lambda *_args: None
        task._clear_home_popup = lambda label: task.calls.append(("clear popup", label))
        return task, popup

    def test_no_icon_ends_without_a_press(self):
        task, _popup = self.task(boxes(HOME_RIGHT[:3]))
        notes = []
        import src.tasks.RewardClaimTasks as module

        original = module.run_report.add_current_note
        module.run_report.add_current_note = notes.append
        try:
            self.assertTrue(task.run_claim())
        finally:
            module.run_report.add_current_note = original
        # One more look after closing a popup that may cover it; no press.
        self.assertEqual([("clear popup", "人气投票")], task.calls)
        self.assertTrue(notes)

    def test_unread_missions_word_presses_the_measured_point(self):
        task, _popup = self.task(boxes(HOME_RIGHT))
        reads = {VOTE_ENTRY_ROI: boxes(HOME_RIGHT), VOTE_PAGE_BUTTONS_ROI: boxes(VOTE_BUTTONS[:3], False)}
        task._wait_boxes = lambda roi, *_args, **_kw: reads.get(roi, [])
        pressed = []

        def press(label, press_fn, confirmed, **_kw):
            press_fn()
            pressed.append(label)
            return label != "投票券任务"

        task.press_and_confirm = press
        task.log_warning = lambda *_args: None
        task.info_set = lambda *_args: None
        self.assertFalse(task.run_claim())
        self.assertIn(("click", 1275, 973), task.calls)

    def test_claims_the_tickets_and_goes_home(self):
        task, _popup = self.task(boxes(HOME_RIGHT))
        self.assertTrue(task.run_claim())
        self.assertEqual(
            [
                ("open", "人气投票", (1543, 368)),
                ("press", "投票券任务"),
                ("claim", "投票券任务"),
                ("press", "关闭投票券任务"),
                ("click", 130, 72),
            ],
            task.calls,
        )


if __name__ == "__main__":
    unittest.main()
