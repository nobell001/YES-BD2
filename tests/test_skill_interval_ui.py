"""跑图 技能间隔: a slider by the skill counts, and players who had the tool before are shown the new place once (Leo
2026-10-20)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.MapCollectionTask import MAP_NOTICE_KEY, MapCollectionTask
from src.ui.shell import data, map_page, new_setting_notice


def _load(saved: dict | None) -> MapCollectionTask:
    task = MapCollectionTask(executor=SimpleNamespace(scene=None), app=SimpleNamespace())
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "MapCollectionTask.json"
        if saved is not None:
            path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")

        def load(_self):
            _self.config = {**_self.default_config, **(saved or {})}

        with mock.patch(
            "src.tasks.MapCollectionTask.get_relative_path", return_value=str(path)
        ), mock.patch.object(BaseBD2Task, "load_config", load):
            task.load_config()
    return task


class NoticeTest(unittest.TestCase):
    def test_saved_settings_from_before_ask_once(self):
        self.assertTrue(_load({"技能间隔秒数": 1.5}).config[MAP_NOTICE_KEY])

    def test_new_install_does_not_ask(self):
        self.assertFalse(_load(None).config[MAP_NOTICE_KEY])

    def test_after_it_was_shown_it_stays_off(self):
        self.assertFalse(_load({"技能间隔秒数": 1.5, MAP_NOTICE_KEY: False}).config[MAP_NOTICE_KEY])

    def test_shown_once_after_the_others(self):
        from src.tasks.EventBattleTask import EVENT_NOTICE_KEY
        from src.tasks.QuickHuntTask import QUICK_HUNT_NOTICE_KEY

        tasks = {
            "QuickHuntTask": SimpleNamespace(config={QUICK_HUNT_NOTICE_KEY: False}),
            "EventBattleTask": SimpleNamespace(config={EVENT_NOTICE_KEY: True}),
            "MapCollectionTask": SimpleNamespace(config={MAP_NOTICE_KEY: True}),
        }
        with mock.patch.object(
            new_setting_notice.data, "task_by_class_name", side_effect=tasks.get
        ), mock.patch.object(new_setting_notice, "CoachMarks") as tour:
            self.assertTrue(new_setting_notice.show_pending(mock.Mock()))
            self.assertEqual(1, tour.call_count)
            self.assertTrue(tasks["MapCollectionTask"].config[MAP_NOTICE_KEY])
            tour.call_args.args[2]()  # the 活动战斗 walk-through closed
            self.assertEqual(2, tour.call_count)
            self.assertFalse(new_setting_notice.show_pending(mock.Mock()))
        self.assertFalse(tasks["MapCollectionTask"].config[MAP_NOTICE_KEY])

    def test_tour_points_at_the_sidebar_then_the_slider(self):
        shell = mock.Mock()
        first, second = new_setting_notice.skill_interval_steps(shell)
        self.assertIs(shell.sidebar.items.get.return_value, first.target())
        second.before()
        shell.navigate.assert_called_once_with("map")


class PageTest(unittest.TestCase):
    """The settings on the 跑图 page are the task's own."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.task = _load(None)
        self.batch = SimpleNamespace(name=data.DAILY_BATCH, config={map_page.BATCH_KEY: True})
        cards = [
            data.CardProgress("a", "S1", 1, "血骑士", True, 3, 3, True),
            data.CardProgress("b", "S2", 2, "苍蓝魔女", True, 3, 1, False),
            data.CardProgress("c", "R1", 1, "杰登之门", False, 2, 0, False, "character"),
        ]
        progress = data.MapProgress(
            cards, {"吸收": 21, "召集": 3, "压制": 0}, {"吸收": 21, "召集": 21, "压制": 80}
        )
        tasks = {map_page.TASK_NAME: self.task, data.DAILY_BATCH: self.batch}
        for name, value in (
            ("task_by_name", tasks.get),
            ("map_progress", lambda: progress),
            ("current_task", lambda: None),
        ):
            patcher = mock.patch.object(data, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.page = map_page.MapPage()
        self.addCleanup(self.page.deleteLater)
        self.page.refresh()

    def test_interval_moves_in_tenths_and_resets_to_the_default(self):
        page = self.page
        self.assertEqual("1.2 秒", page.interval_value.full_text())
        self.assertFalse(page.interval_reset.isEnabled())
        page.interval_slider.setValue(1.53)
        self.assertEqual(1.5, self.task.config[map_page.INTERVAL_KEY])
        self.assertEqual("1.5 秒", page.interval_value.full_text())
        page.interval_slider.setValue(99)
        self.assertEqual(2.0, self.task.config[map_page.INTERVAL_KEY])
        page.interval_reset.click()
        self.assertEqual(1.2, self.task.config[map_page.INTERVAL_KEY])
        self.assertEqual(1.2, page.interval_slider.value())

    def test_banner_counts_and_chips_write_the_settings(self):
        page = self.page
        self.assertEqual("1", page.banner.number.text())
        self.assertEqual("/ 3", page.banner.number._of)
        self.assertTrue(page.batch_chip.isChecked())
        page.batch_chip.click()
        self.assertFalse(self.batch.config[map_page.BATCH_KEY])
        page.steal_chip.click()
        self.assertTrue(self.task.config[map_page.STEAL_IN_MAP_RUN_KEY])
        page.refresh()
        self.assertTrue(page.steal_chip.isChecked())
        self.assertFalse(page.batch_chip.isChecked())

    def test_cartridges_and_limit(self):
        page = self.page
        page._tiles["S2"].clicked.emit("S2")
        self.assertEqual("1,R1", self.task.config[map_page.RANGE_KEY])
        self.assertFalse(page._tiles["S2"]._in_range)
        self.assertFalse(page.reset_range.isHidden())
        page.reset_range.click()
        self.assertEqual("全部", self.task.config[map_page.RANGE_KEY])
        self.assertTrue(page.reset_range.isHidden())
        page.limit.button("3").click()
        self.assertEqual(3, self.task.config[map_page.LIMIT_KEY])

    def test_used_up_skills_say_so(self):
        self.assertEqual("今天的次数用完了", self.page.skill_foot.full_text())
        self.assertEqual("21 / 21", self.page.meters["吸收"].value.full_text())

    def test_a_long_name_breaks_into_even_lines(self):
        card = data.CardProgress("d", "S19", 19, "被遗忘的战争", True, 3, 0, False)
        tile = map_page.CartridgeTile(card)
        self.addCleanup(tile.deleteLater)
        _left, lines, room, _size = tile._name_box(88)
        self.assertEqual(2, lines)
        self.assertLess(room, 62)
        self.assertGreater(tile.heightForWidth(88), tile.heightForWidth(200) - 80)

    def test_a_very_long_name_gets_smaller_letters_not_a_third_line(self):
        """「ナイトメア・ウィンター」 was cut under its second line.  And the
        height never raises: an error inside a layout takes the tool down."""
        for name in ("ナイトメア・ウィンター", "Homunculus", "Beauty Impossible"):
            tile = map_page.CartridgeTile(data.CardProgress("d", "E2", 2, name, False, 2, 0, False))
            self.addCleanup(tile.deleteLater)
            _left, lines, _room, size = tile._name_box(88)
            self.assertLessEqual(lines, 2)
            self.assertLessEqual(size, 13)
            self.assertGreater(tile.heightForWidth(88), 40)


if __name__ == "__main__":
    unittest.main()
