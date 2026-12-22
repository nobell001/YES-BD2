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
from src.ui.shell.costume_picker import MAX_CHOSEN, CostumePicker
from src.ui.shell.widgets import Slider, Stepper

FIVE_STARS = ["Mamonir_2", "Justia_1"]


def app():
    return QApplication.instance() or QApplication([])


def slots(row):
    """The five places: the taken ones, the free ones."""
    return [s for s in row.slots if s.entry], [s for s in row.slots if not s.entry]


def picker_of(chosen, limit=MAX_CHOSEN):
    picker = CostumePicker()
    picker.open(chosen, limit)
    return picker


class PickerTest(unittest.TestCase):
    def setUp(self):
        app()

    def test_limit_matches_the_task(self):
        self.assertEqual(gacha.MAX_WANTED, MAX_CHOSEN)
        self.assertEqual(5, MAX_CHOSEN)

    def test_sixth_pick_is_refused_with_a_hint(self):
        picker = picker_of([])
        ids = [tile.entry.id for tile in picker.tiles][: MAX_CHOSEN + 1]
        for costume_id in ids[:MAX_CHOSEN]:
            picker.toggle(costume_id)
        self.assertEqual(ids[:MAX_CHOSEN], picker.chosen)
        picker.toggle(ids[MAX_CHOSEN])
        self.assertEqual(ids[:MAX_CHOSEN], picker.chosen)
        self.assertTrue(picker.full_hint)
        self.assertFalse(picker.note.isHidden())
        # Taking one out frees a place again.
        picker.toggle(ids[0])
        self.assertFalse(picker.full_hint)
        picker.toggle(ids[MAX_CHOSEN])
        self.assertIn(ids[MAX_CHOSEN], picker.chosen)

    def test_older_list_of_thirteen_opens_with_five(self):
        many = [entry.id for entry in costume_picker.entries()][:13]
        picker = picker_of(many)
        self.assertEqual(many[:MAX_CHOSEN], picker.chosen)
        picker.reset()
        self.assertEqual(many[:MAX_CHOSEN], picker.chosen)

    def test_pure_santa_is_not_offered(self):
        self.assertNotIn("SacredJustia_2", costume_picker.by_id())
        self.assertIn("Mamonir_2", costume_picker.by_id())
        self.assertNotIn("Mamonir_3", costume_picker.by_id())  # not in the pull's list (12-05)
        picker = picker_of(["SacredJustia_2", "Mamonir_3", "Mamonir_2"])
        self.assertEqual(["Mamonir_2"], picker.chosen)


class PickerSpeedTest(unittest.TestCase):
    def setUp(self):
        app()

    def test_tile_face_is_made_once(self):
        # Leo 2026-12-04 「選服裝視窗彈出滑動都很卡」: a scroll repaints from the kept face.
        picker = picker_of([])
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

    def test_portraits_wait_for_the_warm_up(self):
        # The page's first paint reads no files; warm_up shows them after the entrance.
        picker = picker_of([])
        costume_picker._portraits.clear()
        with mock.patch.object(costume_picker, "portrait") as read:
            picker.tiles[0].resize(70, 70)
            picker.tiles[0].grab()
        read.assert_not_called()


class PageTest(unittest.TestCase):
    def setUp(self):
        app()
        self.config = {"想要的服装": FIVE_STARS + ["SacredJustia_2"], "最少SSR数量": 3, "最多重抽次数": 500}
        self.task = SimpleNamespace(config=self.config, info={})
        patches = [
            mock.patch.object(gacha_page.data, "task_by_class_name", return_value=self.task),
            mock.patch.object(gacha_page.data, "current_task", return_value=None),
            mock.patch.object(gacha_page.actions, "can_start", return_value=True),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_page_shows_the_saved_numbers(self):
        page = gacha_page.GachaPage()
        self.assertIsInstance(page.ssr, Stepper)
        self.assertIsInstance(page.max_draws, Slider)
        self.assertEqual("500", page.banner.number.text())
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

    def test_the_switch_beside_the_start_picks_the_clone(self):
        page = gacha_page.GachaPage()
        place = gacha_page.start_place
        with mock.patch.object(place, "place", return_value=place.CLONE), mock.patch.object(
            page, "start_in_clone"
        ) as clone, mock.patch.object(gacha_page.actions, "start") as start:
            page.toggle()
        clone.assert_called_once()
        start.assert_not_called()

    def test_clone_button_hands_to_a_free_clone(self):
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.clone_flow, "busy_in_clone", return_value=False), mock.patch.object(
            gacha_page.clone_flow, "hand_to_clone", return_value=True
        ) as hand, mock.patch.object(gacha_page.clone_flow, "open_clone") as open_clone:
            page.start_in_clone()
        hand.assert_called_once()
        open_clone.assert_not_called()

    def test_clone_button_opens_the_clone_without_starting(self):
        # The game in a new clone is on 主页: the player goes to the result page first.
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.clone_flow, "busy_in_clone", return_value=False), mock.patch.object(
            gacha_page.clone_flow, "hand_to_clone", return_value=False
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
        self.assertIn("服装和 SSR 都满足才停", page.ssr_row.tip.toolTip())

    def test_picks_are_kept_at_once_and_a_click_takes_them_out(self):
        page = gacha_page.GachaPage()
        new = next(tile for tile in page.picker.tiles if tile.entry.id not in FIVE_STARS)
        new.click()
        self.assertEqual([*FIVE_STARS, new.entry.id], self.config["想要的服装"])
        page.row.slots[0].click()
        self.assertEqual([FIVE_STARS[1], new.entry.id], self.config["想要的服装"])
        page.picker.reset_button.click()
        self.assertEqual(FIVE_STARS, self.config["想要的服装"])

    def test_nothing_changes_while_it_draws(self):
        page = gacha_page.GachaPage()
        with mock.patch.object(gacha_page.data, "current_task", return_value=self.task):
            page.refresh()
            self.assertFalse(page.picker.isEnabled())
            page._remove(FIVE_STARS[0])
            page.set_mode("范围")
        self.assertIn(FIVE_STARS[0], self.config["想要的服装"])
        self.assertNotEqual("范围", self.config.get("停止方式"))
        page.refresh()
        self.assertTrue(page.picker.isEnabled())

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
            mock.patch("src.ui.shell.clone_flow.restart_outdated_clone", lambda *a: handed.append("restart") or True),
            mock.patch("src.ui.shell.clone_flow.hand_to_clone", lambda *a: handed.append("hand") or True),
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
        self.assertEqual(["restart"], handed)


class PoolPageTest(unittest.TestCase):
    """The 范围 card (player 2026-12-06 「选择一个想要的范围(几十套服装)，再限制
    至少抽到多少件才停止」, Leo 「做」)."""

    def setUp(self):
        app()
        self.ids = [entry.id for entry in costume_picker.entries() if entry.star == 5][:30]
        self.config = {"想要的服装": [], "最少SSR数量": 0, "最多重抽次数": 500, "范围服装": self.ids, "范围至少几张": 0, "停止方式": "范围"}
        self.task = SimpleNamespace(config=self.config, info={})
        patches = [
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
        self.assertIsNone(page.picker.limit)
        new = next(tile for tile in page.picker.tiles if tile.entry.id not in self.ids)
        new.click()
        self.assertEqual(31, len(self.config["范围服装"]))
        self.assertEqual([], self.config["想要的服装"])

    def test_a_click_on_a_face_takes_it_out(self):
        page = gacha_page.GachaPage()
        faces = page.pool_faces
        faces.resize(500, faces.heightForWidth(500))
        self.assertEqual(self.ids[1], faces.id_at(faces.SIZE + faces.GAP + 5, 5))
        self.assertIsNone(faces.id_at(faces.SIZE + 2, 5))
        page._remove(self.ids[1])
        self.assertNotIn(self.ids[1], self.config["范围服装"])

    def test_two_ways_one_at_a_time(self):
        # Leo 2026-12-06 「改成二選一」「讓用戶知道是二選一 不要搞混」.
        self.config["想要的服装"] = ["Mamonir_2"]
        page = gacha_page.GachaPage()
        self.assertEqual("范围", page.mode_switch.value())
        self.assertTrue(page.row.isHidden())
        self.assertFalse(page.start_button.isEnabled())  # range without a count; the five don't count here
        self.assertEqual("先选范围和张数", page.start_button.text())
        page.mode_switch.button("指定服装").click()
        self.assertEqual("指定服装", self.config["停止方式"])
        self.assertFalse(page.row.isHidden())
        self.assertTrue(page.pool_faces.isHidden())
        self.assertEqual(["Mamonir_2"], page.picker.chosen)
        self.assertTrue(page.start_button.isEnabled())

    def test_ssr_belongs_to_the_five(self):
        # Leo 2026-12-06 「ssr最少幾張應該只限上面那種模式」.
        self.config["最少SSR数量"] = 2
        page = gacha_page.GachaPage()
        self.assertTrue(page.ssr_row.isHidden())
        self.assertFalse(page.pool_row.isHidden())
        self.assertFalse(page.start_button.isEnabled())  # range mode: SSR alone doesn't start it
        page.set_mode("指定服装")
        self.assertTrue(page.start_button.isEnabled())  # SSR only, as before
        self.assertFalse(page.ssr_row.isHidden())
        self.assertTrue(page.pool_row.isHidden())

    def test_old_settings_open_on_the_five(self):
        del self.config["停止方式"]
        page = gacha_page.GachaPage()
        self.assertEqual("指定服装", page.mode())

    def test_wanted_picker_keeps_five(self):
        page = gacha_page.GachaPage()
        page.set_mode("指定服装")
        self.assertEqual(MAX_CHOSEN, page.picker.limit)
        self.assertTrue(page.picker.all_button.isHidden())

    def test_range_picker_takes_dozens_and_select_shown(self):
        picker = picker_of([], limit=None)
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
        picker = picker_of(["Jayden_2", "Mamonir_2"], limit=None)
        self.assertEqual({5}, {tile.entry.star for tile in picker.tiles})
        self.assertEqual(["Mamonir_2"], picker.chosen)
        # The five list 5★ only too (Leo 「好可以」); one 4★ picked before stays until taken out.
        wanted = picker_of(["Jayden_2", "Mamonir_2"])
        self.assertEqual({5}, {tile.entry.star for tile in wanted.tiles})
        self.assertEqual(["Jayden_2", "Mamonir_2"], wanted.chosen)
        self.config["范围服装"] = ["Jayden_2", "Mamonir_2"]
        self.assertEqual(["Mamonir_2"], gacha_page.GachaPage().pool())

    def test_wanted_picker_select_shown_stops_at_five(self):
        picker = picker_of([])
        picker.add_shown()
        self.assertEqual(MAX_CHOSEN, len(picker.chosen))


if __name__ == "__main__":
    unittest.main()
