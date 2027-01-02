"""推剧情 「战斗前换回预设队伍」 (player via Leo 2026-12-16: the battle team keeps
turning into the C panel's first five).  The game's screens as measured on
Leo's 2K 桌面分身 (繁中), and the same in 简中."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.main_story import options, preset, preset_icons

ICON_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "preset_icons"
BAR_BGR = (65, 61, 58)  # the name bar behind the picture (live)


def paint_icon(frame, name_y, number, color):
    """The row's picture as the game draws it: the picker's glyph about 36 px
    tall in its colour, on the name bar, x 405 (preset_icons)."""
    frame[name_y - 23 : name_y + 23, 380:1100] = BAR_BGR
    mask = cv2.imread(str(preset_icons.icon_path(number)), cv2.IMREAD_GRAYSCALE)
    height = 36
    width = max(1, round(mask.shape[1] * height / mask.shape[0]))
    mask = cv2.resize(mask, (width, height), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    red, green, blue = preset_icons.COLORS[color]
    top, left = name_y - 17, 405
    part = frame[top : top + height, left : left + width].astype(np.float32)
    glyph = np.array((blue, green, red), np.float32)
    frame[top : top + height, left : left + width] = (
        part * (1 - mask[..., None]) + glyph * mask[..., None]
    ).astype(np.uint8)


DELETE_X, OVERWRITE_X = 1229, 1481
ALL_DELETE = (444, 275)


def box(name, cx, cy, w=80, h=30):
    return SimpleNamespace(name=name, x=cx - w / 2, y=cy - h / 2, width=w, height=h)


TW = {
    "button": "預設",
    "title": "預設陣形",
    "use": "使用",
    "delete": "刪除",
    "over": "覆蓋",
    "copy": "複製",
    "dialog_title": "使用預設",
    "ask": "是否要使用{name}預設？使用預設時，裝備也將一併更換。",
    "confirm": "確認",
    "cancel": "取消",
}
CN = {
    "button": "预设",
    "title": "阵形预设",  # the other way round (YES-BD2 #222)
    "use": "使用",
    "delete": "删除",
    "over": "覆盖",
    "copy": "复制",
    "dialog_title": "使用预设",
    "ask": "是否使用预设方案：{name}？使用预设时，装备也将一同更换。",
    "confirm": "确认",
    "cancel": "取消",
}


class FakeGame:
    """The battle's TURN 1 and the preset screens; ``look`` answers with the
    boxes of the screen now (inside ``roi``), ``click`` moves between them.

    ``presets``: the list top to bottom; a name, (name, power) read as one
    box 「name+power」 the way OCR read it live, or None for an empty slot
    (「未設定」 with 「儲存」).  Two rows are in view; -2 notches move one row."""

    def __init__(
        self,
        words,
        presets,
        *,
        button=True,
        list_stays=False,
        recent_first=False,
        dialog_name=None,
        merged_bar=False,
    ):
        self.w = words
        # (name, power[, (picture, colour)]); no picture given = 01 white,
        # the game's default.
        self.presets = [
            None if p is None else (p + ((1, "white"),) if len(p) == 2 else p)
            for p in (q if isinstance(q, tuple) or q is None else (q, "") for q in presets)
        ]
        self.top = 0
        self.screen = "board"
        self.button = button
        self.list_stays = list_stays
        self.tab = "recent" if recent_first else "preset"
        self.dialog_name = dialog_name
        self.merged_bar = merged_bar
        self.chosen = None
        self.used = None
        self.clicks = []
        self.time = 0.0
        self.logs = []

    # -- Port
    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds

    def log(self, message):
        self.logs.append(message)

    def scroll(self, notches):
        if notches < 0:
            self.top = min(max(0, len(self.presets) - 2), self.top + 1)
        else:
            self.top = max(0, self.top - 1)

    def look(self, roi, name):
        self.time += 0.3
        boxes = self._boxes()
        if roi is not None:
            x, y, w, h = roi
            boxes = [
                b
                for b in boxes
                if x <= b.x + b.width / 2 <= x + w and y <= b.y + b.height / 2 <= y + h
            ]
        return self._frame(), boxes

    def _frame(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        if self.screen != "board":
            for index, entry in enumerate(self.presets[self.top : self.top + 2]):
                number, color = (1, "white") if entry is None else entry[2]
                paint_icon(frame, 348 + 217 * index, number, color)
        return frame

    def _boxes(self):
        w = self.w
        # The battle's own bottom row is always there, under the list too:
        # 「查看使用」 and 「預設」 side by side (2K live 12-16).
        board = [box("TURN.1", 960, 102), box("更換", 122, 1002)]
        if self.merged_bar and self.button:
            board.append(box("查看使用" + w["button"], 370, 1008, 160, 30))
        else:
            board.append(box("查看使用", 322, 1010))
            if self.button:
                board.append(box(w["button"], 424, 1002))
        if self.screen == "board":
            return board
        boxes = board + [box(w["title"], 959, 277, 160, 40), box("全部" + w["delete"], 444, 275)]
        for index, entry in enumerate(self.presets[self.top : self.top + 2]):
            name_y = 348 + 217 * index
            use_y = name_y + 102
            if entry is None:
                boxes.append(box("未設定", 496, name_y, 100, 30))
                boxes.append(box("儲存", 1355, use_y, 50, 26))
                continue
            preset_name, power = entry[:2]
            boxes.append(box(preset_name + power, 520, name_y, 140, 30))
            boxes.append(box(w["delete"], DELETE_X, use_y, 50, 26))
            boxes.append(box(w["use"], 1355, use_y, 50, 26))
            boxes.append(
                box(w["over"] if self.tab == "preset" else w["copy"], OVERWRITE_X, use_y, 50, 26)
            )
        if self.screen == "dialog":
            shown = self.dialog_name or self.chosen[0]
            boxes += [
                box(w["dialog_title"], 453, 273, 120, 36),
                box(w["ask"].format(name=shown), 1283, 712, 560, 30),
                box(w["cancel"], 1178, 812, 80, 30),
                box(w["confirm"], 1388, 812, 80, 30),
            ]
        return boxes

    def click(self, x, y):
        self.clicks.append((x, y))
        if (x, y) == ALL_DELETE or x in (DELETE_X, OVERWRITE_X):
            raise AssertionError(f"pressed a 删除/覆盖 button at {(x, y)}")
        if self.screen == "board" and (x, y) == preset.PRESET_BUTTON_POINT and self.button:
            self.screen = "list"
        elif self.screen == "list" and (x, y) == preset.LIST_CLOSE_POINT:
            self.screen = "board"
        elif self.screen == "list" and (x, y) == preset.PRESET_TAB_POINT:
            self.tab = "preset"
        elif self.screen == "list" and abs(x - 1355) < 40:
            entry = self.presets[self.top + round((y - 450) / 217)]
            if entry is None:
                raise AssertionError("pressed 儲存 on an empty slot")
            self.chosen = entry
            self.screen = "dialog"
        elif self.screen == "dialog" and abs(x - 1388) < 60 and abs(y - 812) < 30:
            self.used = self.dialog_name or self.chosen
            self.screen = "list" if self.list_stays else "board"
        elif self.screen == "dialog" and (x, y) == preset.CANCEL_POINT:
            self.screen = "list"


def used_name(game):
    used = game.used
    return used[0] if isinstance(used, tuple) else used


def used_entry(game):
    return game.used[:2] if isinstance(game.used, tuple) else game.used


class UsePresetTest(unittest.TestCase):
    def _run(self, game, wanted):
        return preset.use_preset(game, wanted)

    def test_tw_named_second_row(self):
        game = FakeGame(TW, ["ap推圖", "預設"])
        outcome = self._run(game, "預設")
        self.assertTrue(outcome.done, outcome.why)
        self.assertEqual(used_name(game), "預設")
        self.assertEqual(game.screen, "board")
        self.assertTrue(any(abs(x - 1355) <= 2 and abs(y - 666) <= 2 for x, y in game.clicks))

    def test_empty_slots_in_a_row_are_not_the_end(self):
        """2K live 2027-01-02: a scroll moves about 201 px, a row is 217, so
        empty slots that read alike stand 15 px lower each time."""

        class Scrolled(FakeGame):
            offset = moved = reads = scrolls = 0

            def click(self, x, y):
                row = self.screen == "list" and abs(x - 1355) < 40
                super().click(x, y + self.moved if row else y)

            def scroll(self, notches):
                self.scrolls += 1
                end = (len(self.presets) - 2) * 217
                self.offset = min(max(0, self.offset - notches * 100), end)

            def _boxes(self):
                self.top, moved = divmod(self.offset, 217)
                if moved > 60:
                    self.top, moved = self.top + 1, moved - 217
                self.moved = moved
                boxes = super()._boxes()
                if self.screen == "list":  # the faces' levels, read now and then
                    self.reads += 1
                    boxes += [
                        box("Lv.100", 440 + 124 * n, 493, 60, 26)
                        for n in range(5)
                        if (self.reads * 7 + n * 3) % 5 < 2
                    ]
                for one in boxes if self.screen == "list" else ():
                    if 300 < one.y < 760:
                        one.y -= moved
                return boxes

        for gap in range(7):
            with self.subTest(gap):
                game = Scrolled(CN, ["ap", "乙"] + [None] * gap + ["丁", None, None])
                self.assertTrue(self._run(game, "丁").done)
                self.assertEqual("丁", used_name(game))
        for last in (None, "末"):
            game = Scrolled(CN, ["ap"] + [None] * 8 + [last])
            self.assertFalse(self._run(game, "丁").done)
            self.assertLessEqual(game.scrolls, 11)  # the end is seen, not all LIST_SCROLLS

    def test_the_names_the_dialogs_ask_for(self):
        for client, text in (("cn", CN["ask"]), ("tw", TW["ask"])):
            for name in ("T222", "预设", "方案1", "我的预设", "无名称"):
                with self.subTest((client, name)):
                    boxes = [box(text.format(name=name), 1283, 712, 560)]
                    self.assertTrue(preset.dialog_up(boxes))
                    self.assertTrue(preset.dialog_names(boxes, name))
                    self.assertFalse(preset.dialog_names(boxes, "别的队"))

    def test_a_title_written_another_way_is_known_by_the_rows(self):
        for words in (CN, TW):
            game = FakeGame({**words, "title": "队伍存档"}, ["主力", "副队"])
            self.assertTrue(self._run(game, "副队").done)
            self.assertEqual(used_name(game), "副队")

    def test_cn_named_first_row(self):
        game = FakeGame(CN, ["ap推图", "预设"])
        outcome = self._run(game, "ap推图")
        self.assertTrue(outcome.done, outcome.why)
        self.assertEqual(used_name(game), "ap推图")

    def test_tw_name_typed_in_simplified(self):
        game = FakeGame(TW, ["ap推圖", "預設"])
        self.assertTrue(self._run(game, "ap推图").done)
        self.assertEqual(used_name(game), "ap推圖")

    def test_name_read_with_its_power(self):
        # Live 12-16: 「預設62519」, 「測試備份(53949)」 came as one box each.
        game = FakeGame(TW, [("ap推圖", "57809"), ("預設", "62519"), None, ("測試備份", "(53949)")])
        outcome = self._run(game, "測試備份")
        self.assertTrue(outcome.done, outcome.why)
        self.assertEqual(used_name(game), "測試備份")

    def test_bottom_bar_is_not_the_dialog(self):
        # The bar's 「查看使用」「預設」 joined read as 使用預設: 取消 was pressed
        # before the dialog came (2K live 12-16).
        for merged in (False, True):
            game = FakeGame(TW, [("ap推圖", "57809"), ("測試備份", "53949")], merged_bar=merged)
            outcome = self._run(game, "測試備份")
            self.assertTrue(outcome.done, outcome.why)
            self.assertNotIn(preset.CANCEL_POINT, game.clicks)
            self.assertNotIn(preset.LIST_CLOSE_POINT, game.clicks)

    def test_empty_name_takes_first_row(self):
        game = FakeGame(CN, ["主力", "副队"])
        self.assertTrue(self._run(game, "").done)
        self.assertEqual(used_name(game), "主力")

    def test_number_picks_among_same_names(self):
        # Leo's 2K: four presets all called 預設, empty slots between.
        presets = [
            ("ap推圖", "57809"),
            ("預設", "62519"),
            None,
            ("預設", "63337"),
            ("預設", "68868"),
            ("預設", "66335"),
            None,
            None,
        ]
        game = FakeGame(TW, presets)
        outcome = self._run(game, "4")
        self.assertTrue(outcome.done, outcome.why)
        self.assertEqual(used_entry(game), ("預設", "68868"))

    def test_empty_slots_are_no_presets(self):
        """2K live 2026-12-23: 「未設定」 slots with a 使用 between saved ones."""
        for words, empty in ((TW, "未設定"), (CN, "未设置")):
            rows = [(empty, ""), ("ap", "57877"), (empty + "×？？？", ""), ("乙", "63337"), ("丙", "68902")]
            for wanted, power in (("", "57877"), ("2", "63337"), ("3", "68902")):
                with self.subTest((empty, wanted)):
                    game = FakeGame(words, rows)
                    self.assertTrue(self._run(game, wanted).done)
                    self.assertEqual(power, used_entry(game)[1])

    def test_a_saved_one_may_be_called_like_an_empty_slot(self):
        self.assertTrue(preset.Row("未设定", "53949", (0, 0)).saved)
        self.assertFalse(preset.Row("", "", (0, 0)).saved)
        self.assertFalse(preset.Row("notset", "", (0, 0)).saved)  # English 「Not set ×???」

    def test_name_not_there_closes_list_without_use(self):
        game = FakeGame(TW, ["ap推圖", "預設", None, None, None])
        outcome = self._run(game, "活動隊")
        self.assertFalse(outcome.done)
        self.assertIsNone(game.used)
        self.assertEqual(game.screen, "board")
        self.assertFalse(any(abs(x - 1355) <= 40 for x, _y in game.clicks))
        self.assertIn("ap推", outcome.why)

    def test_scrolls_far_down(self):
        names = [f"队{index}" for index in range(1, 10)]
        game = FakeGame(CN, names)
        self.assertTrue(self._run(game, "队9").done)
        self.assertEqual(used_name(game), "队9")

    def test_no_preset_button_presses_nothing(self):
        game = FakeGame(TW, ["ap推圖", "預設"], button=False)
        outcome = self._run(game, "預設")
        self.assertFalse(outcome.done)
        self.assertEqual(game.clicks, [])

    def test_dialog_for_another_preset_is_cancelled(self):
        game = FakeGame(TW, ["ap推圖", "預設"], dialog_name="別的")
        outcome = self._run(game, "預設")
        self.assertFalse(outcome.done)
        self.assertIsNone(game.used)
        self.assertNotIn((1388, 812), game.clicks)
        self.assertIn(preset.CANCEL_POINT, game.clicks)
        self.assertEqual(game.screen, "board")

    def test_recent_tab_open_goes_to_preset_tab(self):
        game = FakeGame(CN, ["ap推图", "预设"], recent_first=True)
        self.assertTrue(self._run(game, "预设").done)
        self.assertIn(preset.PRESET_TAB_POINT, game.clicks)

    def test_list_left_open_after_confirm_is_closed(self):
        game = FakeGame(TW, ["ap推圖", "預設"], list_stays=True)
        self.assertTrue(self._run(game, "預設").done)
        self.assertEqual(game.screen, "board")
        self.assertIn(preset.LIST_CLOSE_POINT, game.clicks)

    def test_list_closing_itself_needs_no_x(self):
        game = FakeGame(TW, ["ap推圖", "預設"])
        self.assertTrue(self._run(game, "預設").done)
        self.assertNotIn(preset.LIST_CLOSE_POINT, game.clicks)

    def test_never_presses_esc_delete_or_save(self):
        # FakeGame raises on 删除/覆盖/全部删除/儲存; Esc is no click at all.
        for words in (TW, CN):
            game = FakeGame(words, ["ap推", None, "預設" if words is TW else "预设"])
            self._run(game, "不存在")
            self._run(game, "")


class IconTest(unittest.TestCase):
    """Leo 12-16 「預設隊伍前面會有自定圖示…這個可以讓用戶設定」: 21 pictures × 6
    colours (2K 桌面分身 capture 12-17)."""

    def test_all_pictures_shipped(self):
        for number in range(1, preset_icons.ICON_COUNT + 1):
            self.assertTrue(preset_icons.icon_path(number).is_file(), number)

    def test_real_row_crops(self):
        # Cut from the 2K game's list: row_icon_<picture>_<colour>.png.
        crops = sorted(ICON_FIXTURES.glob("row_icon_*.png"))
        self.assertEqual(len(crops), 8)
        for path in crops:
            _row, _icon, number, color = path.stem.split("_")
            frame = np.zeros((1080, 1920, 3), np.uint8)
            frame[325:371, 380:1100] = BAR_BGR
            frame[331:371, 402:442] = cv2.imread(str(path))
            frame[336:360, 452:540] = 255  # the name's white text right of it
            for shift in (-4, 0, 4):
                self.assertEqual(
                    preset_icons.read_row_icon(frame, 348 + shift), (int(number), color), path.name
                )

    def test_every_picture_and_colour_painted(self):
        for number in range(1, preset_icons.ICON_COUNT + 1):
            for color in preset_icons.COLORS:
                frame = np.zeros((1080, 1920, 3), np.uint8)
                paint_icon(frame, 565, number, color)
                self.assertEqual(preset_icons.read_row_icon(frame, 565), (number, color))

    def test_empty_bar_reads_nothing(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[325:371, 380:1100] = BAR_BGR
        self.assertIsNone(preset_icons.read_row_icon(frame, 348))

    def test_same_icon(self):
        self.assertTrue(preset_icons.same_icon(None, 0, ""))
        self.assertTrue(preset_icons.same_icon((5, "blue"), 5, ""))
        self.assertTrue(preset_icons.same_icon((5, "blue"), 5, "blue"))
        self.assertFalse(preset_icons.same_icon((5, "red"), 5, "blue"))
        self.assertFalse(preset_icons.same_icon((6, "blue"), 5, ""))
        self.assertFalse(preset_icons.same_icon(None, 5, ""))

    def test_tw_same_names_told_apart_by_picture(self):
        presets = [
            ("ap推圖", "57809"),
            ("預設", "62519"),
            ("預設", "63337", (2, "red")),
            ("預設", "68868", (5, "blue")),
        ]
        game = FakeGame(TW, presets)
        outcome = preset.use_preset(game, "預設", 5, "blue")
        self.assertTrue(outcome.done, outcome.why)
        self.assertEqual(used_entry(game), ("預設", "68868"))

    def test_cn_picture_any_colour_no_name(self):
        presets = [
            ("ap推图", "57809"),
            ("预设", "62519", (12, "green")),
            ("预设", "1", (12, "red")),
        ]
        game = FakeGame(CN, presets)
        outcome = preset.use_preset(game, "", 12, "")
        self.assertTrue(outcome.done, outcome.why)
        self.assertEqual(used_entry(game), ("预设", "62519"))

    def test_picture_nowhere_presses_no_use(self):
        game = FakeGame(TW, [("ap推圖", "57809"), ("預設", "62519")])
        outcome = preset.use_preset(game, "預設", 9, "purple")
        self.assertFalse(outcome.done)
        self.assertIn("没找到", outcome.why)
        self.assertIn("图示 9 紫", outcome.why)
        self.assertIn("图示 1 白", outcome.why)  # what the rows showed
        self.assertIsNone(game.used)
        self.assertEqual(game.screen, "board")

    def test_number_ignores_picture(self):
        game = FakeGame(TW, [("ap推圖", "57809"), ("預設", "62519", (3, "yellow"))])
        self.assertTrue(preset.use_preset(game, "2", 9, "purple").done)
        self.assertEqual(used_entry(game), ("預設", "62519"))

    def test_options_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "main_story.json"
            with mock.patch.object(options, "SETTINGS_FILE", path):
                self.assertEqual(options.battle_preset_icon(), (0, ""))
                options.set_battle_preset_icon(5, "blue")
                self.assertEqual(options.battle_preset_icon(), (5, "blue"))
                options.set_battle_preset_icon(7, "")
                self.assertEqual(options.battle_preset_icon(), (7, ""))
                options.set_battle_preset_icon(99, "pink")
                self.assertEqual(options.battle_preset_icon(), (0, ""))
                options.set_battle_preset_icon(4, "pink")
                self.assertEqual(options.battle_preset_icon(), (4, ""))


class ReadingTest(unittest.TestCase):
    def test_rows_skip_power_figures(self):
        boxes = [
            box("ap推圖", 496, 348),
            box("57809", 611, 348),
            box("使用", 1355, 450),
            box("刪除", 1229, 450),
        ]
        rows = preset.preset_rows(boxes)
        self.assertEqual(
            [(r.name, r.power, r.use_point) for r in rows], [("ap推图", "57809", (1355, 450))]
        )

    def test_picture_read_as_a_character_is_not_the_name(self):
        # 2K live 12-17: the 02 red face in front of 「預設」 read 「西」.
        rows = preset.preset_rows(
            [
                box("西", 421, 478),
                box("預設", 481, 478),
                box("×55471", 589, 477),
                box("使用", 1354, 580),
            ]
        )
        self.assertEqual((rows[0].name, rows[0].power), ("预设", "55471"))

    def test_swords_before_the_power_are_not_the_name(self):
        # 2K live 12-17: one box 「預設×55471」 gave the name 「预设×」.
        rows = preset.preset_rows([box("預設×55471", 530, 478, 160), box("使用", 1354, 580)])
        self.assertEqual((rows[0].name, rows[0].power), ("预设", "55471"))
        rows = preset.preset_rows([box("預設X(62519)", 530, 478, 160), box("使用", 1354, 580)])
        self.assertEqual((rows[0].name, rows[0].power), ("预设", "62519"))

    def test_power_inside_the_name_box(self):
        rows = preset.preset_rows([box("測試備份(53949)", 520, 565, 160), box("使用", 1355, 667)])
        self.assertEqual((rows[0].name, rows[0].power), ("测试备份", "53949"))

    def test_wanted_number(self):
        self.assertEqual(preset.wanted_number("3"), 3)
        self.assertIsNone(preset.wanted_number("ap推圖"))
        self.assertIsNone(preset.wanted_number("0"))

    def test_use_outside_its_column_is_not_a_row(self):
        self.assertEqual(preset.preset_rows([box("使用", 1229, 450)]), [])

    def test_same_name_tolerates_cut_last_char(self):
        self.assertTrue(preset.same_name("推图主", "推图主力"))
        self.assertFalse(preset.same_name("副队", "推图主力"))
        self.assertFalse(preset.same_name("预设", "预设2"))  # too short to forgive

    def test_dialog_up_needs_one_box(self):
        bar = [box("查看使用", 322, 1010), box("預設", 424, 1002)]
        self.assertFalse(preset.dialog_up(bar))
        self.assertFalse(preset.dialog_up([box("查看使用預設", 370, 1008, 160)]))
        self.assertTrue(preset.dialog_up(bar + [box("使用預設", 453, 273)]))
        self.assertTrue(preset.dialog_up([box("是否要使用預設預設？", 1283, 712, 400)]))


class TeamSignatureTest(unittest.TestCase):
    def _frame(self, seed):
        # Faces: blocks of colour, as big as a portrait's features.
        rng = np.random.default_rng(seed)
        blocks = rng.integers(0, 255, (54, 96, 3), dtype=np.uint8)
        return np.kron(blocks, np.ones((20, 20, 1), np.uint8))

    def test_same_column_is_same_team(self):
        frame = self._frame(1)
        self.assertTrue(
            preset.same_team(preset.team_signature(frame), preset.team_signature(frame.copy()))
        )

    def test_other_faces_are_another_team(self):
        self.assertFalse(
            preset.same_team(
                preset.team_signature(self._frame(1)), preset.team_signature(self._frame(2))
            )
        )

    def test_hp_figures_and_bars_do_not_count(self):
        frame = self._frame(4)
        hurt = frame.copy()
        for slot in range(5):
            top = 118 + 88 * slot
            hurt[top + 51 : top + 75, 95:134] = 255  # another HP figure
            hurt[top + 77 : top + 81, 92:220] = (0, 0, 200)  # red, nearly empty bar
        self.assertTrue(preset.same_team(preset.team_signature(frame), preset.team_signature(hurt)))

    def test_flat_column_is_not_read(self):
        self.assertIsNone(preset.team_signature(np.full((1080, 1920, 3), 40, np.uint8)))
        self.assertFalse(preset.same_team(None, None))


class OptionsTest(unittest.TestCase):
    def test_round_trip_default_off(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "main_story.json"
            with mock.patch.object(options, "SETTINGS_FILE", path):
                self.assertFalse(options.battle_preset_on())
                self.assertEqual(options.battle_preset_name(), "")
                options.set_battle_preset_on(True)
                options.set_battle_preset_name("  ap推圖  ")
                self.assertTrue(options.battle_preset_on())
                self.assertEqual(options.battle_preset_name(), "ap推圖")
                options.set_battle_preset_name("x" * 50)
                self.assertEqual(len(options.battle_preset_name()), options.PRESET_NAME_MAX)


class TaskHookTest(unittest.TestCase):
    """MainStoryTask._battle_preset: off → nothing; the same team → nothing."""

    def _task(self):
        from src.tasks import MainStoryTask as story

        task = story.MainStoryTask.__new__(story.MainStoryTask)
        task._preset_team = None
        task._preset_told = set()
        task.log_info = mock.Mock()
        task.log_warning = mock.Mock()
        task.info_set = mock.Mock()
        clock = {"t": 0.0}
        task.sleep = mock.Mock(side_effect=lambda s: clock.__setitem__("t", clock["t"] + s))
        task._clock = lambda: clock["t"]
        task._game_part = lambda frame: frame
        task.capture_frame = mock.Mock(return_value=np.zeros((1080, 1920, 3), np.uint8))
        return story, task

    def test_off_does_nothing(self):
        story, task = self._task()
        with (
            mock.patch.object(story.options, "battle_preset_on", return_value=False),
            mock.patch.object(story.preset, "use_preset") as use,
        ):
            self.assertFalse(task._battle_preset(np.zeros((1080, 1920, 3), np.uint8)))
        use.assert_not_called()

    def test_same_team_as_last_switch_is_left(self):
        story, task = self._task()
        frame = TeamSignatureTest()._frame(3)
        task._preset_team = preset.team_signature(frame)
        task.capture_frame.return_value = frame
        with (
            mock.patch.object(story.options, "battle_preset_on", return_value=True),
            mock.patch.object(story.preset, "use_preset") as use,
        ):
            self.assertFalse(task._battle_preset(frame))
        use.assert_not_called()

    def test_not_found_tells_the_player_once(self):
        story, task = self._task()
        why = "预设阵形里没找到「活动队」（看到：ap推图），不换"
        with (
            mock.patch.object(story.options, "battle_preset_on", return_value=True),
            mock.patch.object(story.options, "battle_preset_name", return_value="活动队"),
            mock.patch.object(story.preset, "use_preset", return_value=preset.Outcome(False, why)),
            mock.patch.object(story, "_PresetPort"),
        ):
            frame = np.zeros((1080, 1920, 3), np.uint8)
            self.assertTrue(task._battle_preset(frame))
            self.assertTrue(task._battle_preset(frame))
        notifies = [call.kwargs.get("notify") for call in task.log_warning.call_args_list]
        self.assertEqual(notifies, [True, False])
        self.assertIn("第几组", task.log_warning.call_args_list[0].args[0])

    def test_other_misses_pop_nothing(self):
        # A fixed party (no 预设 button) keeps its team: no warning, no popup.
        story, task = self._task()
        why = "左下没有「预设」按钮（这场可能是固定/临时队伍），不换"
        with (
            mock.patch.object(story.options, "battle_preset_on", return_value=True),
            mock.patch.object(story.options, "battle_preset_name", return_value="ap推圖"),
            mock.patch.object(story.preset, "use_preset", return_value=preset.Outcome(False, why)),
            mock.patch.object(story, "_PresetPort"),
        ):
            task._battle_preset(np.zeros((1080, 1920, 3), np.uint8))
        task.log_warning.assert_not_called()

    def test_first_battle_switches_then_only_checks(self):
        # Leo 2026-12-17: the first battle after 推剧情 starts gets the preset;
        # later ones are only checked, and switched only when the team left.
        story, task = self._task()
        team = TeamSignatureTest()._frame(5)
        other = TeamSignatureTest()._frame(6)
        task.capture_frame.return_value = team
        uses = []

        def use(_port, _name, *_icon):
            uses.append(1)
            return preset.Outcome(True, "换上预设「ap推圖」（装备跟着预设）")

        with (
            mock.patch.object(story.options, "battle_preset_on", return_value=True),
            mock.patch.object(story.options, "battle_preset_name", return_value="ap推圖"),
            mock.patch.object(story.preset, "use_preset", side_effect=use),
            mock.patch.object(story, "_PresetPort"),
        ):
            self.assertTrue(task._battle_preset(team))  # first battle: switch
            self.assertFalse(task._battle_preset(team))  # same team: check only
            hurt = team.copy()
            hurt[169:193, 95:134] = 255  # HP figure changed (1 HP / fallen)
            task.capture_frame.return_value = hurt
            self.assertFalse(task._battle_preset(hurt))
            task.capture_frame.return_value = other
            self.assertTrue(task._battle_preset(other))  # the team left: switch back
        self.assertEqual(len(uses), 2)
        task.log_warning.assert_not_called()

    def test_check_waits_for_the_opening_to_pass(self):
        # 2K live 12-17: right after TURN 1 「BATTLE READY」 still shows other
        # portraits (diff 31-38); the check switched again every battle.
        story, task = self._task()
        team = TeamSignatureTest()._frame(5)
        opening = TeamSignatureTest()._frame(6)
        task._preset_team = preset.team_signature(team)
        task.capture_frame.side_effect = [opening, team, team, team]
        with (
            mock.patch.object(story.options, "battle_preset_on", return_value=True),
            mock.patch.object(story.preset, "use_preset") as use,
        ):
            self.assertFalse(task._battle_preset(opening))
        use.assert_not_called()
        self.assertIn("不用换", task.log_info.call_args.args[0])


class AutoBattleTest(unittest.TestCase):
    """Leo 2026-12-17 「自動中先比頭像，不對才停自動換」: after 推剧情 pressed
    auto once, later battles start in auto with no TURN 1 board (2K live)."""

    def _task(self, team_frames, board_back=True):
        story, task = TaskHookTest()._task()
        task.capture_frame.side_effect = list(team_frames) + [team_frames[-1]] * 40
        task._key = mock.Mock()
        task._click_reference = mock.Mock()
        task._reference_boxes = mock.Mock(return_value=[])
        task._battle_preset = mock.Mock(return_value=True)
        self.turn = mock.patch.object(story.screen, "turn_one", return_value=board_back)
        self.turn.start()
        self.addCleanup(self.turn.stop)
        return story, task

    def test_same_team_leaves_auto_alone(self):
        team = TeamSignatureTest()._frame(5)
        story, task = self._task([team])
        task._preset_team = preset.team_signature(team)
        with mock.patch.object(story.options, "battle_preset_on", return_value=True):
            self.assertFalse(task._preset_in_auto())
        task._key.assert_not_called()
        task._battle_preset.assert_not_called()

    def test_other_team_stops_auto_and_switches(self):
        team, other = TeamSignatureTest()._frame(5), TeamSignatureTest()._frame(6)
        story, task = self._task([other])
        task._preset_team = preset.team_signature(team)
        with mock.patch.object(story.options, "battle_preset_on", return_value=True):
            self.assertTrue(task._preset_in_auto())
        task._key.assert_called_once_with(story.ESC, "Esc")
        task._battle_preset.assert_called_once()
        task._click_reference.assert_not_called()

    def test_unsettled_faces_leave_auto_alone(self):
        team, other = TeamSignatureTest()._frame(5), TeamSignatureTest()._frame(6)
        story, task = self._task([team, other] * 30)
        task._preset_team = preset.team_signature(team)
        with mock.patch.object(story.options, "battle_preset_on", return_value=True):
            self.assertFalse(task._preset_in_auto())
        task._key.assert_not_called()

    def test_no_board_after_esc_puts_auto_back(self):
        team, other = TeamSignatureTest()._frame(5), TeamSignatureTest()._frame(6)
        story, task = self._task([other], board_back=False)
        task._preset_team = preset.team_signature(team)
        with mock.patch.object(story.options, "battle_preset_on", return_value=True):
            self.assertTrue(task._preset_in_auto())
        task._click_reference.assert_called_once_with(*story.screen.AUTO_POINT)
        task._battle_preset.assert_not_called()

    def test_look_alike_after_esc_keeps_the_remembered_team(self):
        # 2K live 12-17: in auto a skill swaps a slot's picture and SP reads
        # 1/20 from the start; Esc brings back the TURN 1 board, where
        # _battle_preset compares again with the remembered team.
        team, other = TeamSignatureTest()._frame(5), TeamSignatureTest()._frame(6)
        story, task = self._task([other])
        remembered = preset.team_signature(team)
        task._preset_team = remembered
        with mock.patch.object(story.options, "battle_preset_on", return_value=True):
            self.assertTrue(task._preset_in_auto())
        task._battle_preset.assert_called_once()
        self.assertIs(task._preset_team, remembered)

    def test_off_does_nothing(self):
        story, task = self._task([TeamSignatureTest()._frame(5)])
        with mock.patch.object(story.options, "battle_preset_on", return_value=False):
            self.assertFalse(task._preset_in_auto())
        task._key.assert_not_called()

    def test_auto_pill_words_both_scripts(self):
        from src.tasks.main_story import screen

        for word in ("自動戰鬥結束", "自动战斗结束", "自動戰鬥中"):
            self.assertTrue(screen.auto_running(None, [box(word, 1700, 60)]), word)
        self.assertFalse(screen.auto_running(None, [box("BATTLE READY", 960, 540)]))
        pill = SimpleNamespace(why="自动战斗结束图 0.97")
        self.assertTrue(screen.auto_running(pill, []))


class SlotTest(unittest.TestCase):
    def test_one_member_swapped_is_another_team(self):
        team = TeamSignatureTest()._frame(5)
        swapped = team.copy()
        other = TeamSignatureTest()._frame(6)
        x, y, w, h = preset.TEAM_FACES[2]
        swapped[y : y + h, x : x + w] = other[y : y + h, x : x + w]
        before, now = preset.team_signature(team), preset.team_signature(swapped)
        slots = preset.slot_differences(before, now)
        self.assertEqual([v < 1 for v in slots], [True, True, False, True, True])
        self.assertFalse(preset.same_team(before, now))
        self.assertTrue(preset.plainly_other_team(before, now))
        self.assertEqual(preset.team_difference(before, now).count("/"), 4)


class SettledTeamTest(unittest.TestCase):
    def _clock(self):
        state = {"t": 0.0}

        def sleep(seconds):
            state["t"] += seconds

        return sleep, lambda: state["t"]

    def test_waits_then_needs_two_alike(self):
        a, b = TeamSignatureTest()._frame(5), TeamSignatureTest()._frame(6)
        looks = iter([preset.team_signature(x) for x in (b, a, a)])
        sleep, clock = self._clock()
        got = preset.settled_team(lambda: next(looks), sleep, clock)
        self.assertTrue(preset.same_team(got, preset.team_signature(a)))
        self.assertGreaterEqual(clock(), preset.TEAM_SETTLE)

    def test_never_settles(self):
        a, b = TeamSignatureTest()._frame(5), TeamSignatureTest()._frame(6)
        flip = [preset.team_signature(a), preset.team_signature(b)]
        count = {"n": 0}

        def grab():
            count["n"] += 1
            return flip[count["n"] % 2]

        sleep, clock = self._clock()
        self.assertIsNone(preset.settled_team(grab, sleep, clock))
        self.assertLessEqual(clock(), preset.TEAM_SETTLE + preset.TEAM_SETTLE_MAX + 0.5)


class PresetCardTextTest(unittest.TestCase):
    def test_card_says_which_preset(self):
        from src.ui.shell.story_page import PresetCard

        cases = (
            ("", (0, ""), "第一组"),
            ("3", (5, "blue"), "第 3 组"),
            ("ap推圖", (0, ""), "「ap推圖」"),
            ("ap推圖", (5, "blue"), "图示 5 · 蓝"),
            ("", (12, ""), "图示 12 · 任何颜色"),
        )
        for saved, icon, shown in cases:
            with (
                mock.patch.object(options, "battle_preset_name", return_value=saved),
                mock.patch.object(options, "battle_preset_icon", return_value=icon),
            ):
                self.assertIn(shown, PresetCard.target())


class IconPickerTest(unittest.TestCase):
    def test_each_pick_is_handed_on(self):
        from PySide6.QtWidgets import QApplication, QWidget

        from src.ui.shell.preset_icon_picker import IconPicker

        _app = QApplication.instance() or QApplication([])
        host = QWidget()
        picks = []
        picker = IconPicker(5, "blue", lambda n, c: picks.append((n, c)), host)
        picker._pick_icon(7)
        picker._pick_color("red")
        picker._pick_color("")
        picker._clear()
        self.assertEqual(picks, [(7, "blue"), (7, "red"), (7, ""), (0, "")])
        self.assertEqual(len(picker.tiles), 21)
        host.deleteLater()

    def test_colour_alone_takes_the_flag(self):
        from PySide6.QtWidgets import QApplication, QWidget

        from src.ui.shell.preset_icon_picker import IconPicker

        _app = QApplication.instance() or QApplication([])
        host = QWidget()
        picks = []
        IconPicker(0, "", lambda n, c: picks.append((n, c)), host)._pick_color("green")
        self.assertEqual(picks, [(1, "green")])
        host.deleteLater()

    def test_it_stays_on_the_screen(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication, QWidget

        from src.ui.shell.floating import Panel
        from src.ui.shell.preset_icon_picker import IconPicker

        _app = QApplication.instance() or QApplication([])
        room = QGuiApplication.primaryScreen().availableGeometry()
        host = QWidget()
        host.resize(46, 46)
        for corner in (room.topLeft(), room.bottomLeft() - QPoint(0, 60), room.bottomRight() - QPoint(60, 60)):
            with self.subTest(corner):
                host.move(corner)
                picker = IconPicker(0, "", lambda *_a: None, host)
                picker.show_below(host)
                body = picker.geometry().adjusted(Panel.SHADOW, Panel.SHADOW, -Panel.SHADOW, -Panel.SHADOW)
                if body.height() < room.height():
                    self.assertTrue(room.contains(body), (room, body))
                picker.close()
        host.deleteLater()


class PresetCardBlocksTest(unittest.TestCase):
    def _card(self, name, icon, on=True):
        from PySide6.QtWidgets import QApplication

        from src.ui.shell.story_page import PresetCard

        _app = QApplication.instance() or QApplication([])
        with (
            mock.patch.object(options, "battle_preset_on", return_value=on),
            mock.patch.object(options, "battle_preset_name", return_value=name),
            mock.patch.object(options, "battle_preset_icon", return_value=icon),
        ):
            card = PresetCard()
            card.refresh()
        return card

    def test_the_line_says_what_the_battle_gets(self):
        card = self._card("預設", (5, "blue"))
        self.assertIn("「預設」", card.target_line.full_text())
        self.assertEqual((card.icon_tile.number, card.icon_tile.color), (5, "blue"))
        self.assertIn("3", self._card("3", (5, "blue")).target_line.full_text())
        self.assertIn("第一", self._card("", (0, "")).target_line.full_text())

    def test_off_dims_the_block(self):
        card = self._card("預設", (5, "blue"), on=False)
        self.assertFalse(card.block.isEnabled())
        self.assertLess(card.block.graphicsEffect().opacity(), 1.0)
        self.assertTrue(self._card("預設", (5, "blue")).block.isEnabled())

    def test_the_empty_box_says_what_to_type(self):
        """Leo 2026-12-22 「對話框裡面要提示 要打隊伍名稱」."""
        self.assertEqual("输入队伍名称", self._card("", (0, "")).edit.placeholderText())


if __name__ == "__main__":
    unittest.main()
