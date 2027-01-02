"""活动每日战斗 「战斗前换回预设队伍」 (Leo 2026-12-22 「活动每日战斗也可以加入 切预设
队伍的功能」): the preset goes in on the stage page's 「角色」 page, then the
game's chain fights every battle.  (Put in on a battle's TURN 1 it brought
the field's HP into an event battle, 2K 2026-12-23.)"""

import os
import unittest
from unittest import mock

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.tasks import event_battle_preset as event_preset
from src.tasks.claim_page import BACK_BUTTON_POINT
from src.tasks.EventBattleTask import NORMAL_MODE, EventBattleTask
from src.tasks.main_story import preset
from src.utils.press_confirm import wait_for
from tests.test_main_story_preset import CN, TW, FakeGame, box, used_name


class Game(FakeGame):
    """The event's stage page, its 「角色」 page and FakeGame's preset list."""

    def __init__(self, words, presets, *, drops=0, back_drops=0, stage_button=True, **kwargs):
        super().__init__(words, presets, **kwargs)
        self.screen = "stage"
        self.drops = drops  # 「角色」 presses the game does not take
        self.back_drops = back_drops
        self.stage_button = stage_button

    def _boxes(self):
        if self.screen == "stage":
            row = [box("快速战斗", 1124, 990), box("战斗1", 1476, 990), box("OFF", 1726, 984)]
            return ([box("角色", 872, 989)] if self.stage_button else []) + row
        # 「更換角色」 stays readable under the list: its buttons, no board.
        page = [
            box("更换角色", 348, 52),
            box("推荐配置", 1283, 1018),
            box(self.w["button"], 1497, 1019),
            box("更换", 1708, 1019),
        ]
        if self.screen == "board":
            return page
        board = ("TURN.1", "更換", "查看使用", self.w["button"])
        return page + [
            b for b in super()._boxes() if not (b.name in board and b.y > 960 or b.name == "TURN.1")
        ]

    def click(self, x, y):
        if self.screen == "stage":
            self.clicks.append((x, y))
            assert abs(x - 872) < 60 and abs(y - 989) < 20, "only 「角色」 on the stage page"
            if self.drops:
                self.drops -= 1
            else:
                self.screen = "board"
        elif self.screen == "board" and (x, y) == BACK_BUTTON_POINT:
            self.clicks.append((x, y))
            if self.back_drops:
                self.back_drops -= 1
            else:
                self.screen = "stage"
        elif self.screen == "board":
            assert (x, y) == event_preset.PRESET_BUTTON_POINT, "推荐配置 / 更换 are never pressed"
            super().click(*preset.PRESET_BUTTON_POINT)
        else:
            super().click(x, y)


def make_task(game, **config):
    task = object.__new__(EventBattleTask)
    task.config = {event_preset.PRESET_ON_KEY: True, **config}
    task.info = {}
    task.info_set = task.info.__setitem__
    task.log_info = lambda message, **_k: game.logs.append(message)
    task.log_warning = mock.Mock()
    task.sleep = game.sleep
    task._battles_done = 0
    task.capture_frame = lambda *_a: game._frame()

    def read(_frame, roi, name):
        return game.look(roi, name)[1]

    task._reference_boxes = read
    task._roi_boxes = lambda frame, roi, name, **_k: read(frame, roi, name)
    task._click_reference = lambda x, y, after_sleep=0: (game.click(x, y), game.sleep(after_sleep))
    task._click_box = lambda b, after_sleep=0: task._click_reference(
        b.x + b.width / 2, b.y + b.height / 2, after_sleep
    )
    task.scroll_client = lambda _point, notches, **_k: game.scroll(notches)
    task._sleep_after_recognition = lambda: None
    task.look_again = lambda look, _label="": look()
    task._wait_for_stage_page = lambda mode, timeout=0, quiet=False: game.screen == "stage"
    task._reset_preset()
    return task


STATE = {"stage": 11, "free_ap": 5, "bonus_ap": 0, "auto": True, "quick": False}


class PutPresetInTest(unittest.TestCase):
    def _run(self, game, **config):
        task = make_task(game, **config)
        clock = lambda: game.time  # noqa: E731

        def waiting(check, timeout, **k):
            return wait_for(check, timeout, **{**k, "clock": clock})

        with (
            mock.patch.object(event_preset, "wait_for", waiting),
            mock.patch.object(preset, "wait_for", waiting),
        ):
            return task, task._put_preset_in(NORMAL_MODE)

    def test_both_clients_put_the_preset_in_and_come_back(self):
        for words, name in ((TW, "活動隊"), (CN, "活动队")):
            with self.subTest(name):
                game = Game(words, ["主力", name])
                _task, back = self._run(game, **{event_preset.PRESET_NAME_KEY: name})
                self.assertEqual((True, name, "stage"), (back, used_name(game), game.screen))
                self.assertTrue(any("换上预设" in line for line in game.logs))

    def test_dropped_presses_are_pressed_again(self):
        game = Game(CN, ["主力"], drops=1, back_drops=2)
        _task, back = self._run(game)
        self.assertEqual((True, "主力", "stage"), (back, used_name(game), game.screen))

    def test_no_team_page_fights_with_the_team_there(self):
        for game, presses in ((Game(CN, ["主力"], drops=99), 2), (Game(CN, ["主力"], stage_button=False), 0)):
            with self.subTest(presses):
                _task, back = self._run(game)
                self.assertEqual((True, None, presses), (back, game.used, len(game.clicks)))

    def test_a_page_that_does_not_come_back_is_a_failure(self):
        game = Game(CN, ["主力"], back_drops=99)
        task, back = self._run(game)
        self.assertFalse(back)
        self.assertIn("没回到", task._why)

    def test_a_name_not_found_is_told_and_the_battles_go_on(self):
        game = Game(CN, ["主力"])
        with mock.patch.object(event_preset.run_report, "add_current_note") as note:
            task, back = self._run(game, **{event_preset.PRESET_NAME_KEY: "没有这组"})
        self.assertEqual((True, None, "stage"), (back, game.used, game.screen))
        task.log_warning.assert_called_once()
        note.assert_called_once()

    def test_when_it_is_due(self):
        task = make_task(Game(CN, []))
        self.assertTrue(task._preset_due(dict(STATE)))
        self.assertFalse(task._preset_due(dict(STATE, auto=False)))
        self.assertFalse(task._preset_due(dict(STATE, unread=True)))
        task.config[event_preset.PRESET_ON_KEY] = False
        self.assertFalse(task._preset_due(dict(STATE)))


class RealPagesTest(unittest.TestCase):
    """2K 桌面分身 繁中 2026-12-23: the two pages' bottom rows, read for real."""

    def test_which_page_it_is(self):
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        reader = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)
        folder = os.path.join(os.path.dirname(__file__), "fixtures", "event_preset_1223")
        for name, stage, team in (("stage", True, False), ("team", False, True)):
            with self.subTest(name):
                frame = np.zeros((1080, 1920, 3), np.uint8)
                frame[940:1060] = cv2.imread(os.path.join(folder, f"{name}_bottom.jpg"))

                def read(_frame, roi, _name, frame=frame):
                    x, y, w, h = roi
                    found = reader.ocr(frame[y : y + h, x : x + w])[0] or []
                    return [
                        box(text, x + sum(p[0] for p in at) / 4, y + sum(p[1] for p in at) / 4)
                        for at, (text, _score) in found
                    ]

                task = make_task(Game(TW, []))
                task._reference_boxes = task._roi_boxes = read
                self.assertEqual(stage, task._team_button() is not None)
                self.assertEqual(team, task._on_team_page())


class SimplifiedListTest(unittest.TestCase):
    """YES-BD2 #222 (v0.6.31, 简中 1080p): the list is called 「阵形预设」 there,
    so every run said 「按了「预设」没看到「预设阵形」」 with the list open.  Its
    dialog writes the name last (2K 桌面分身 2027-01-02)."""

    @classmethod
    def setUpClass(cls):
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        cls.reader = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)

    def _picture(self, name):
        folder = os.path.join(os.path.dirname(__file__), "fixtures", "event_preset_222")
        return cv2.imread(os.path.join(folder, name))

    def _read(self, frame, roi):
        x, y, w, h = roi
        return [
            box(text, x + sum(p[0] for p in at) / 4, y + sum(p[1] for p in at) / 4)
            for at, (text, _score) in self.reader.ocr(frame[y : y + h, x : x + w])[0] or []
        ]

    def test_the_open_list_and_its_rows_are_read(self):
        frame = self._picture("preset_list_cn_1080.jpg")
        rows = self._read(frame, preset.LIST_ROWS_ROI)
        self.assertTrue(preset.list_up(self._read(frame, preset.LIST_TITLE_ROI)))
        self.assertTrue(preset.rows_up(rows))
        self.assertFalse(preset._recent_tab(rows))
        self.assertEqual(
            [("无名称", "59077"), ("无名称", "55977")],
            [row.key for row in preset.read_icons(frame, preset.preset_rows(rows))],
        )

    def test_the_dialog_names_the_preset(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[690:850, 960:1640] = self._picture("use_dialog_cn_question.png")
        boxes = self._read(frame, (0, 0, 1920, 1080))
        self.assertTrue(preset.dialog_up(boxes))
        self.assertTrue(preset.dialog_names(boxes, "ap推图"))
        self.assertFalse(preset.dialog_names(boxes, "预设"))
        buttons = [b for b in boxes if preset._in_roi(b, preset.DIALOG_BUTTONS_ROI)]
        x, y = preset._centre(preset._find(buttons, preset.CONFIRM_WORDS))
        self.assertLess(abs(x - preset.CONFIRM_POINT[0]) + abs(y - preset.CONFIRM_POINT[1]), 20)


class RunModeTest(unittest.TestCase):
    def _run(self, on, ap=5, back=True):
        task = make_task(Game(CN, []), **{event_preset.PRESET_ON_KEY: on})
        left = {"ap": ap, "stage": 11}
        calls = []

        def chain(_mode, wanted, _state):
            calls.append(wanted)
            left["ap"] -= wanted
            left["stage"] += wanted
            return wanted

        def switch(_mode):
            task._preset_tried = True
            calls.append("preset")
            return back

        task._open_mode = lambda _mode: "ok"
        task._wait_for_stage_page = lambda *_a, **_k: True
        task._stable_stage_state = lambda _mode: dict(STATE, free_ap=left["ap"], stage=left["stage"])
        task._put_preset_in = switch
        task._auto_battle = chain
        results = [task._run_mode(NORMAL_MODE)]
        if ap > 5:  # the other mode's turn with AP left
            results.append(task._run_mode(NORMAL_MODE))
        return results[0], calls, task._battles_done

    def test_the_preset_then_the_whole_chain(self):
        self.assertEqual(("progressed", ["preset", 5], 5), self._run(True))

    def test_once_a_run(self):
        with mock.patch.object(EventBattleTask, "_battle_budget", lambda _self: 3):
            _result, calls, _done = self._run(True, ap=9)
        self.assertEqual(1, calls.count("preset"))
        self.assertGreater(len(calls), 2)

    def test_no_ap_switches_nothing(self):
        self.assertEqual(("no_ap", [], 0), self._run(True, ap=0))

    def test_a_lost_page_fights_nothing(self):
        self.assertEqual(("failed", ["preset"], 0), self._run(True, back=False))

    def test_off_is_the_chain_as_before(self):
        self.assertEqual(("progressed", [5], 5), self._run(False))


class SettingsTest(unittest.TestCase):
    def _panel(self, **config):
        from PySide6.QtWidgets import QApplication

        from src.ui.shell.config_form import ConfigForm

        self.app = QApplication.instance() or QApplication([])

        class Config(dict):
            def get_default(self, key):
                return event_preset.PRESET_DEFAULTS.get(key)

        class Task:
            pass

        task = Task()
        Task.__name__ = "EventBattleTask"
        task.config = Config({**event_preset.PRESET_DEFAULTS, **config})
        task.default_config = dict(event_preset.PRESET_DEFAULTS)
        task.config_type, task.config_description = {}, {}
        form = ConfigForm(task)
        self.assertEqual(1, len(form._panels))
        return task, form, form._panels[0]

    def test_off_by_default_and_the_fields_come_with_the_switch(self):
        self.assertIs(False, event_preset.PRESET_DEFAULTS[event_preset.PRESET_ON_KEY])
        task, _form, panel = self._panel()
        self.assertTrue(panel.fields.isHidden())
        panel._toggled(True)
        self.assertTrue(task.config[event_preset.PRESET_ON_KEY])
        self.assertFalse(panel.fields.isHidden())

    def test_name_and_picture_are_saved_and_reset(self):
        task, form, panel = self._panel(**{event_preset.PRESET_ON_KEY: True})
        panel.fields.edit.setText(" 活动队 ")
        panel.fields.edit.editingFinished.emit()
        panel.fields._picked(5, "blue")
        self.assertEqual("活动队", task.config[event_preset.PRESET_NAME_KEY])
        self.assertEqual((5, "blue"), panel._icon())
        self.assertIn("活动队", panel.fields.target_line.full_text())
        form.reset()
        self.assertEqual(event_preset.PRESET_DEFAULTS, dict(task.config))
        self.assertTrue(panel.fields.isHidden())


if __name__ == "__main__":
    unittest.main()
