"""偷窃 then 跑图: ch5 stuck in 坠入爱河的青年's 天赋技能 panel (4K live 2026-12-06).

Log (4K .local-dev\\batch-1206\\steal\\ch5-excerpt.txt): no circle hand in 3.5 s
→ F slot 「非感叹号」 → 「画面上有一群头顶「!」的跟随角色挡着…按一次 F 领掉」 → F
(15:07:54.599) → minimap no longer opens; F pressed twice more the same way;
home failed, ch6-7 skipped.  Frame 150953-854.jpg: 天赋技能 with three
「偷窃 选择」 cards, C/H/M/Q gone; Esc closed it and the F slot read
「F 坠入爱河的青年」.  The F slot was the NPC's talk, the "crowd" his 「对话」
balloon and the townsfolk.

Fix: the map run no longer presses F for 派遣 (Leo 12-06 「派遣已經不用管了」),
and any F still sent for 派遣 elsewhere closes an NPC panel it opened with Esc.
"""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.utils import game_text, npc_panel

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "npc_panel" / "talent_panel_ocr_1206.json"
# Frames of the fixture with no panel: the field next to the NPC.
FIELD_FRAMES = {
    "tw_07_card1_shop_arrived",
    "tw_40_card1_youth_approach",
    "cn_c4_r130_reached@panel",
    "cn_c8_001@panel",
    "cn_c8r3_reached@panel",
}


def frames():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["frames"]


class PanelReadTest(unittest.TestCase):
    def test_every_panel_frame_reads_as_open_both_clients(self):
        for name, boxes in frames().items():
            raw = [text for _x, _y, text in boxes]
            fixed = [game_text.to_tool_text(text, name.startswith("tw_")) for text in raw]
            expected = name not in FIELD_FRAMES
            with self.subTest(name):
                self.assertEqual(expected, npc_panel.talent_panel_shown(raw))
                self.assertEqual(expected, npc_panel.talent_panel_shown(fixed))

    def test_both_clients_are_in_the_fixture(self):
        names = set(frames())
        self.assertTrue(any(n.startswith("tw_") and n not in FIELD_FRAMES for n in names))
        self.assertTrue(any(n.startswith("cn_") and n not in FIELD_FRAMES for n in names))

    def test_one_cue_alone_is_not_the_panel(self):
        self.assertFalse(npc_panel.talent_panel_shown(["天赋技能"]))
        self.assertFalse(npc_panel.talent_panel_shown(["选择"]))
        self.assertFalse(npc_panel.talent_panel_shown(["对话", "F", "坠入爱河的青年"]))

    def test_crop_is_the_bottom_left(self):
        frame = np.zeros((2160, 3840, 3), dtype=np.uint8)
        part = npc_panel.crop(frame)
        self.assertEqual((840, 1520), part.shape[:2])


def _task(reads, esc_ok=True):
    """A BaseBD2Task whose OCR of the panel area gives ``reads`` in turn."""
    from src.tasks.BaseBD2Task import BaseBD2Task

    task = object.__new__(BaseBD2Task)
    task.name = "跑图"
    task.config = {}
    task.info_set = lambda *_a, **_k: None
    task.log_info = mock.Mock()
    task.log_warning = mock.Mock()
    task.sleep = lambda *_a, **_k: None
    task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
    reads = list(reads)
    task.events = []

    def ocr(**kwargs):
        task.events.append("look")
        texts = reads.pop(0) if len(reads) > 1 else reads[0]
        if isinstance(texts, Exception):
            raise texts
        return [SimpleNamespace(name=text) for text in texts]

    def esc(after_sleep=0.0):
        task.events.append("esc")
        return esc_ok

    task.ocr = ocr
    task.tap_escape = esc
    task._save_flow_diagnostic = mock.Mock()
    return task


PANEL_CN = ["天赋技能", "偷窃", "偷窃", "偷窃", "选择", "选择", "选择", "升星", "达人"]
PANEL_TW = ["天賦技能", "偷竊", "偷竊", "選擇", "選擇", "達人"]


class CloseNpcPanelTest(unittest.TestCase):
    def close(self, task):
        from src.tasks.BaseBD2Task import BaseBD2Task

        return BaseBD2Task.close_npc_panel_after_f(task)

    def test_no_panel_no_esc(self):
        task = _task([["F", "坠入爱河的青年"]])
        self.assertTrue(self.close(task))
        self.assertEqual(["look"], task.events)

    def test_panel_closed_by_one_esc_cn(self):
        task = _task([PANEL_CN, []])
        self.assertTrue(self.close(task))
        self.assertEqual(["look", "esc", "look"], task.events)

    def test_panel_closed_by_one_esc_tw_raw(self):
        task = _task([PANEL_TW, []])
        self.assertTrue(self.close(task))
        self.assertEqual(["look", "esc", "look"], task.events)

    def test_never_two_esc_without_a_look_and_a_cap(self):
        task = _task([PANEL_CN])
        self.assertFalse(self.close(task))
        self.assertEqual(["look", "esc", "look", "esc", "look"], task.events)
        task._save_flow_diagnostic.assert_called_once_with("npc_panel_still_open")

    def test_esc_not_sent_stops(self):
        task = _task([PANEL_CN], esc_ok=False)
        self.assertFalse(self.close(task))
        self.assertEqual(["look", "esc"], task.events)

    def test_read_error_presses_nothing(self):
        task = _task([RuntimeError("ocr down")])
        self.assertFalse(self.close(task))
        self.assertEqual(["look"], task.events)


class DispatchPressThenCloseTest(unittest.TestCase):
    """Every F for 派遣 that still exists (广场, 末日之书, 救赎之塔, 跑商, 镜中之战)
    looks for an NPC panel after it."""

    def setUp(self):
        from src.utils.field_followers import reset_dismissed

        reset_dismissed()
        self.addCleanup(reset_dismissed)

    def run_outcome(self, outcome):
        from src.tasks.BaseBD2Task import BaseBD2Task
        from src.utils import field_followers

        task = _task([[]])
        task.close_npc_panel_after_f = mock.Mock(return_value=True)
        task.note_dispatch = mock.Mock()
        with (
            mock.patch.object(field_followers, "dismiss_field_followers", lambda *_a, **_k: outcome),
            mock.patch.object(field_followers, "mark_dismissed", lambda *_a, **_k: None),
        ):
            BaseBD2Task.dismiss_field_followers(task, even_if_done_today=True)
        return task.close_npc_panel_after_f

    def test_after_a_press(self):
        from src.utils.field_followers import FOLLOWERS_DISMISSED, FOLLOWERS_STILL_VISIBLE

        for outcome in (FOLLOWERS_DISMISSED, FOLLOWERS_STILL_VISIBLE):
            with self.subTest(outcome):
                self.run_outcome(outcome).assert_called_once_with()

    def test_no_press_no_look(self):
        from src.utils.field_followers import FOLLOWERS_ABSENT

        self.run_outcome(FOLLOWERS_ABSENT).assert_not_called()


class MapEntryNoDispatchTest(unittest.TestCase):
    def test_story_card_field_presses_no_f_for_dispatch(self):
        from src.tasks.map_trade.navigator import Navigator
        from src.tasks.map_trade.models import NavigationResult, ScreenState

        task = SimpleNamespace(
            clear_field_followers=mock.Mock(),
            dismiss_field_followers=mock.Mock(),
            clear_followers_in_way=mock.Mock(),
        )
        navigator = Navigator(task, SimpleNamespace())
        navigator._wait_for_field_hud = lambda **_k: NavigationResult(True, ScreenState.SANDBOX, "Q_sp5")
        self.assertTrue(navigator._wait_for_story_sandbox(5, timeout=5.0).success)
        task.clear_field_followers.assert_not_called()
        task.dismiss_field_followers.assert_not_called()
        task.clear_followers_in_way.assert_not_called()


if __name__ == "__main__":
    unittest.main()
