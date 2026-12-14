"""无限抽抽乐 page and costume picker (Leo 2026-12-04: 「無限抽抽樂介面太醜了」
「沒有需要那麼長的拉條」「想要服裝最多5套」「純白聖誕不要在裡面」)."""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.tasks import infinite_gacha as gacha
from src.ui.shell import costume_picker, gacha_page
from src.ui.shell.costume_picker import MAX_CHOSEN, ChosenSlot, CostumePicker, EmptySlot
from src.ui.shell.widgets import Slider, Stepper

FIVE_STARS = ["Mamonir_2", "Justia_1"]


def app():
    return QApplication.instance() or QApplication([])


def slots(row):
    items = [row.grid.itemAt(i).widget() for i in range(row.grid.count())]
    return [w for w in items if isinstance(w, ChosenSlot)], [w for w in items if isinstance(w, EmptySlot)]


class PickerTest(unittest.TestCase):
    def setUp(self):
        app()

    def test_limit_matches_the_task(self):
        self.assertEqual(gacha.MAX_WANTED, MAX_CHOSEN)
        self.assertEqual(5, MAX_CHOSEN)

    def test_sixth_pick_is_refused_with_a_hint(self):
        picker = CostumePicker([])
        ids = [tile.entry.id for tile in picker.tiles][: MAX_CHOSEN + 1]
        for costume_id in ids[:MAX_CHOSEN]:
            picker.toggle(costume_id)
        self.assertEqual(ids[:MAX_CHOSEN], picker.chosen)
        picker.toggle(ids[MAX_CHOSEN])
        self.assertEqual(ids[:MAX_CHOSEN], picker.chosen)
        self.assertTrue(picker.full_hint)
        self.assertEqual("bad", picker.count.property("tone"))
        chosen, empty = slots(picker.row)
        self.assertEqual((MAX_CHOSEN, 0), (len(chosen), len(empty)))
        # Taking one out frees a place again.
        picker.toggle(ids[0])
        self.assertFalse(picker.full_hint)
        picker.toggle(ids[MAX_CHOSEN])
        self.assertIn(ids[MAX_CHOSEN], picker.chosen)

    def test_older_list_of_thirteen_opens_with_five(self):
        many = [entry.id for entry in costume_picker.entries()][:13]
        picker = CostumePicker(many)
        self.assertEqual(many[:MAX_CHOSEN], picker.chosen)
        picker._reset()
        self.assertEqual(many[:MAX_CHOSEN], picker.chosen)

    def test_pure_santa_is_not_offered(self):
        self.assertNotIn("SacredJustia_2", costume_picker.by_id())
        self.assertIn("Mamonir_2", costume_picker.by_id())
        self.assertNotIn("Mamonir_3", costume_picker.by_id())  # not in the pull's list (12-05)
        picker = CostumePicker(["SacredJustia_2", "Mamonir_3", "Mamonir_2"])
        self.assertEqual(["Mamonir_2"], picker.chosen)


class PickerSpeedTest(unittest.TestCase):
    def setUp(self):
        app()

    def test_tile_face_is_made_once(self):
        # Leo 2026-12-04 「選服裝視窗彈出滑動都很卡」: a scroll repaints from the kept face.
        picker = CostumePicker([])
        picker.resize(900, 720)
        costume_picker._faces.clear()
        tile = picker.tiles[0]
        tile.resize(tile.size())
        tile.grab()
        made = len(costume_picker._faces)
        self.assertGreaterEqual(made, 1)
        with mock.patch.object(costume_picker, "_make_face", wraps=costume_picker._make_face) as make:
            tile.grab()
            tile.grab()
        make.assert_not_called()

    def test_dialog_has_no_blurred_shadow(self):
        from PySide6.QtWidgets import QWidget

        window = QWidget()
        window.resize(1200, 900)
        seen = {}

        def fake_exec(box):
            seen["effect"] = box.widget.graphicsEffect()
            return 0

        with mock.patch("qfluentwidgets.MessageBoxBase.exec", fake_exec):
            costume_picker.pick_costumes([], window)
        self.assertIsNone(seen["effect"])


class PageTest(unittest.TestCase):
    def setUp(self):
        app()
        self.config = {"想要的服装": FIVE_STARS + ["SacredJustia_2"], "最少SSR数量": 3, "最多重抽次数": 500}
        self.task = SimpleNamespace(config=self.config, info={})
        patches = [
            mock.patch.object(gacha_page.clone_flow, "remote_task", return_value=None),
            mock.patch.object(gacha_page.data, "task_by_class_name", return_value=self.task),
            mock.patch.object(gacha_page.data, "current_task", return_value=None),
            mock.patch.object(gacha_page.actions, "can_start", return_value=True),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_page_uses_small_steppers_not_long_sliders(self):
        page = gacha_page.GachaPage()
        self.assertIsInstance(page.ssr, Stepper)
        self.assertIsInstance(page.max_draws, Stepper)
        self.assertEqual([], page.findChildren(Slider))
        self.assertEqual(3, page.ssr.value())
        self.assertEqual(500, page.max_draws.value())

    def test_page_shows_picks_and_free_places(self):
        page = gacha_page.GachaPage()
        chosen, empty = slots(page.row)
        self.assertEqual(len(FIVE_STARS), len(chosen))  # 纯白圣诞 dropped
        self.assertEqual(MAX_CHOSEN - len(FIVE_STARS), len(empty))
        self.assertEqual("开始抽", page.start_button.text())
        self.assertTrue(page.start_button.isEnabled())

    def test_start_button_stops_while_drawing(self):
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.data, "current_task", return_value=self.task), mock.patch.object(
            gacha_page.actions, "stop"
        ) as stop:
            page.refresh()
            self.assertEqual("停止抽", page.start_button.text())
            page.toggle()
            stop.assert_called_once_with(self.task)

    def test_start_here_is_never_handed_to_the_clone(self):
        # Leo 2026-12-04 「點下去他直接說是用桌面分身跑 應該要讓人選」.
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.actions, "start") as start, mock.patch.object(
            gacha_page.clone_flow, "remote_task", return_value=None
        ):
            page.toggle()
        start.assert_called_once()
        self.assertTrue(start.call_args.kwargs.get("here"))

    def test_clone_button_hands_to_a_free_clone(self):
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.clone_flow, "busy_in_clone", return_value=False), mock.patch.object(
            gacha_page.clone_flow, "has_clone_target", return_value=True
        ) as hand, mock.patch.object(gacha_page.clone_flow, "open_clone") as open_clone:
            page.start_in_clone()
        hand.assert_called_once()
        open_clone.assert_called_once_with(page.window(), mock.ANY)

    def test_clone_button_opens_the_clone_without_starting(self):
        # The game in a new clone is on 主页: the player goes to the result page first.
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.clone_flow, "busy_in_clone", return_value=False), mock.patch.object(
            gacha_page.clone_flow, "has_clone_target", return_value=False
        ), mock.patch.object(gacha_page.clone_flow, "ready_to_go", return_value=True), mock.patch.object(
            gacha_page.clone_flow, "open_clone", return_value=True
        ) as open_clone, mock.patch.object(gacha_page.clone_flow, "message"):
            page.start_in_clone()
        open_clone.assert_called_once_with(page.window())

    def test_page_names_the_stop_key(self):
        # Leo 2026-12-04 「設定頁要提醒哪個鍵中止」.
        from src.ui.shell import hotkeys

        with mock.patch.object(hotkeys, "keys", return_value={hotkeys.PAUSE: "F9", hotkeys.STOP: "F10"}):
            page = gacha_page.GachaPage()
            self.assertIn("F10", page.stop_chip.text())
        with mock.patch.object(hotkeys, "keys", return_value={hotkeys.PAUSE: "F9", hotkeys.STOP: hotkeys.NONE}):
            page.refresh()
            self.assertNotIn("F10", page.stop_chip.text())

    def test_page_says_both_rules_must_hold(self):
        # Leo 2026-12-04 「ssr至少 和 選中的服裝 兩個都滿足 才會停下」.
        page = gacha_page.GachaPage()
        words = [chip.text() for chip in page.findChildren(gacha_page.Chip)]
        self.assertIn("服装和 SSR 都满足才停", words)

    def test_wheel_icon(self):
        # Leo 2026-12-04 「抽抽樂的icon用轉盤」.
        from pathlib import Path

        from src.ui.shell import icons, sidebar

        self.assertTrue((icons.ICON_DIR / "roulette.svg").exists())
        self.assertIn('("gacha", "无限抽抽乐", "roulette")', Path(sidebar.__file__).read_text(encoding="utf-8"))

    def test_stepper_change_saves(self):
        page = gacha_page.GachaPage()
        page.ssr.setValue(5)
        self.assertEqual(5, self.config["最少SSR数量"])


if __name__ == "__main__":
    unittest.main()


class HereStartTest(unittest.TestCase):
    """actions.start(here=True) never hands the run to the tool in the clone."""

    def _start(self, here):
        from src.ui.shell import actions, data

        task = SimpleNamespace(name="无限抽抽乐", enabled=False, paused=False, config={})
        started, handed = [], []
        og = SimpleNamespace(app=SimpleNamespace(start_controller=SimpleNamespace(start=started.append)))
        with (
            mock.patch.object(data, "busy", lambda: False),
            mock.patch.object(data, "og", lambda: og),
            mock.patch("src.ui.shell.clone_flow.busy_in_clone", lambda: False),
            mock.patch("src.ui.shell.clone_flow.has_clone_target", lambda: True),
            mock.patch(
                "src.ui.shell.clone_flow.open_clone", lambda *a: handed.append("open") or True
            ),
            mock.patch("src.ui.shell.clone_flow.end_idle_clone", lambda *a: True),
            mock.patch.object(actions, "rearm_login_for_closed_game", lambda: None),
            mock.patch.object(actions, "bring_game_to_front", lambda: True),
        ):
            actions.start(task, None, here=here)
        return started, handed

    def test_here_runs_on_this_desktop(self):
        started, handed = self._start(True)
        self.assertEqual(1, len(started))
        self.assertEqual([], handed)

    def test_other_starts_still_go_to_a_clone(self):
        started, handed = self._start(False)
        self.assertEqual([], started)
        self.assertEqual(["open"], handed)


class PoolPageTest(unittest.TestCase):
    """The 范围 card (player 2026-12-06 「选择一个想要的范围(几十套服装)，再限制
    至少抽到多少件才停止」, Leo 「做」)."""

    def setUp(self):
        app()
        self.ids = [entry.id for entry in costume_picker.entries() if entry.star == 5][:30]
        self.config = {"想要的服装": [], "最少SSR数量": 0, "最多重抽次数": 500, "范围服装": self.ids, "范围至少几张": 0, "停止方式": "范围"}
        self.task = SimpleNamespace(config=self.config, info={})
        patches = [
            mock.patch.object(gacha_page.clone_flow, "remote_task", return_value=None),
            mock.patch.object(gacha_page.data, "task_by_class_name", return_value=self.task),
            mock.patch.object(gacha_page.data, "current_task", return_value=None),
            mock.patch.object(gacha_page.actions, "can_start", return_value=True),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_range_needs_a_count_to_start(self):
        page = gacha_page.GachaPage()
        self.assertIsInstance(page.pool_min, Stepper)
        self.assertEqual(30, len(page.pool_faces.ids))
        self.assertFalse(page.start_button.isEnabled())
        page.pool_min.setValue(3)
        self.assertEqual(3, self.config["范围至少几张"])
        self.assertTrue(page.start_button.isEnabled())
        self.assertEqual("开始抽", page.start_button.text())

    def test_range_picker_has_no_five_cap(self):
        page = gacha_page.GachaPage()
        seen = {}

        def pick(chosen, window, limit=MAX_CHOSEN):
            seen["limit"] = limit
            return chosen + ["Maria_1"]

        with mock.patch.object(gacha_page, "pick_costumes", pick):
            page.open_pool_picker()
        self.assertIsNone(seen["limit"])
        self.assertEqual(31, len(self.config["范围服装"]))

    def test_two_ways_one_at_a_time(self):
        # Leo 2026-12-06 「改成二選一」「視覺上要分開來 讓用戶知道是二選一」.
        self.config["想要的服装"] = ["Mamonir_2"]
        page = gacha_page.GachaPage()
        self.assertTrue(page.pool_card.on)
        self.assertFalse(page.wanted_card.on)
        self.assertFalse(page.start_button.isEnabled())  # range without a count; the five don't count here
        self.assertEqual("先选范围和张数", page.start_button.text())
        page.set_mode("指定服装")
        self.assertEqual("指定服装", self.config["停止方式"])
        self.assertTrue(page.wanted_card.on)
        self.assertFalse(page.pool_card.on)
        self.assertTrue(page.start_button.isEnabled())
        self.assertEqual(1.0, page.wanted_card._fade.opacity())
        self.assertLess(page.pool_card._fade.opacity(), 1.0)

    def test_press_inside_the_faded_card_picks_it(self):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        self.config["停止方式"] = "指定服装"
        page = gacha_page.GachaPage()
        press = QMouseEvent(QEvent.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(page.pool_min, press)
        self.assertEqual("范围", self.config["停止方式"])
        self.assertTrue(page.pool_card.on)

    def test_ssr_belongs_to_the_five(self):
        # Leo 2026-12-06 「ssr最少幾張應該只限上面那種模式」.
        self.config["最少SSR数量"] = 2
        page = gacha_page.GachaPage()
        self.assertTrue(page.wanted_card.isAncestorOf(page.ssr))
        self.assertFalse(page.start_button.isEnabled())  # range mode: SSR alone doesn't start it
        self.assertFalse(page.both_chip.isVisibleTo(page))
        page.set_mode("指定服装")
        self.assertTrue(page.start_button.isEnabled())  # SSR only, as before
        self.assertTrue(page.both_chip.isVisibleTo(page))

    def test_old_settings_open_on_the_five(self):
        del self.config["停止方式"]
        page = gacha_page.GachaPage()
        self.assertTrue(page.wanted_card.on)

    def test_wanted_picker_keeps_five(self):
        page = gacha_page.GachaPage()
        seen = {}

        def pick(chosen, window, limit=MAX_CHOSEN):
            seen["limit"] = limit
            return None

        with mock.patch.object(gacha_page, "pick_costumes", pick):
            page.open_picker()
        self.assertEqual(MAX_CHOSEN, seen["limit"])

    def test_range_picker_takes_dozens_and_select_shown(self):
        picker = CostumePicker([], limit=None)
        self.assertFalse(picker.row.isVisibleTo(picker))  # no slots on top: ticks in the list
        for tile in picker.tiles[:12]:
            picker.toggle(tile.entry.id)
        self.assertEqual(12, len(picker.chosen))
        self.assertFalse(picker.full_hint)
        picker.clear()
        picker.add_shown()
        fives = [e.id for e in costume_picker.entries() if e.star == 5]
        self.assertEqual(sorted(fives), sorted(picker.chosen))
        self.assertGreater(len(picker.chosen), MAX_CHOSEN)

    def test_range_offers_five_stars_only(self):
        # Leo 2026-12-06 「大家要抽的都只有5星 ，3 4星都是垃圾」.
        picker = CostumePicker(["Jayden_2", "Mamonir_2"], limit=None)
        self.assertEqual({5}, {tile.entry.star for tile in picker.tiles})
        self.assertFalse(picker.stars.isVisibleTo(picker))
        self.assertEqual(["Mamonir_2"], picker.chosen)
        # The five list 5★ only too (Leo 「好可以」); one 4★ picked before stays until taken out.
        wanted = CostumePicker(["Jayden_2", "Mamonir_2"])
        self.assertEqual({5}, {tile.entry.star for tile in wanted.tiles})
        self.assertEqual(["Jayden_2", "Mamonir_2"], wanted.chosen)
        self.config["范围服装"] = ["Jayden_2", "Mamonir_2"]
        self.assertEqual(["Mamonir_2"], gacha_page.GachaPage().pool())

    def test_wanted_picker_select_shown_stops_at_five(self):
        picker = CostumePicker([])
        picker.add_shown()
        self.assertEqual(MAX_CHOSEN, len(picker.chosen))
