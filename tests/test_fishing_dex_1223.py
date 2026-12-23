"""自动钓鱼 「自动补图鉴」 (YES-BD2 #170, Leo 2026-12-23).

「170說的是補圖鑑」「那選魚就不用了吧」「會自動換圖嗎」 and 「考量到有些人圖可能沒解鎖，
如果遇到這樣就改成在原圖繼續釣，但要發提醒」.

The result cards and the map's side panel are real ones of both clients (branch
diag/fishing-1209).  Leo's 图鉴 is full, so the panels with fish missing are
drawn here after a player's frames: grey tile, black shape.
"""

import itertools
import os
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np

import tests.test_fishing_task as fake
from src.tasks import FishingTask as task_file
from src.tasks.fishing import dex, scene, species
from src.utils import game_text

FIXTURES = Path(__file__).parent / "fixtures" / "fishing"
CARDS = FIXTURES / "cards"
NAMED = {fish.name: fish for fish in species.FISH}
_ENGINE = None


def card(name):
    frame = np.full((1080, 1920, 3), 60, np.uint8)
    frame[60:250, 770:1420] = cv2.imread(str(CARDS / f"{name}.jpg"))
    return frame


def read(frame, traditional, roi=species.NAME_ROI):
    global _ENGINE
    try:
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    except ImportError as exc:  # pragma: no cover - CI without OCR
        raise unittest.SkipTest(f"onnxocr missing: {exc}")
    if _ENGINE is None:
        try:
            _ENGINE = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)
        except ImportError:
            _ENGINE = ONNXPaddleOcr(use_angle_cls=False)
    x, y, w, h = roi
    found = _ENGINE.ocr(frame[y : y + h, x : x + w])[0] or []
    return [game_text.to_tool_text(text, traditional) for _points, (text, _score) in found]


def real(name, x, y):
    frame = np.full((1080, 1920, 3), 60, np.uint8)
    crop = cv2.imread(str(FIXTURES / "dex" / name))
    frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    return frame


def panel(spot, missing=(), locked=False):
    """The map's side panel as the game draws it (sizes and greys measured)."""
    frame = np.full((1080, 1920, 3), 120, np.uint8)
    frame[:, 1358:] = 240
    frame[112:282, 1388:1858] = 60 + 20 * spot if locked else 150 + 10 * spot
    fish = species.in_spot(spot)
    for index in range(dex.TILES):
        x = dex.TILE_X + dex.TILE_STEP * (index % 5)
        y = dex.TILE_Y + dex.TILE_STEP * (index // 5)
        tile = frame[y : y + 82, x : x + 82]
        if index >= len(fish):
            tile[:] = 215
            continue
        gone = fish[index].number in missing
        tile[:] = 140 if gone else 208
        image = cv2.imdecode(np.fromfile(str(fish[index].picture), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        image = cv2.resize(image, (82, 82), interpolation=cv2.INTER_AREA)
        solid = image[..., 3] > 128
        tile[solid] = 75 if gone else image[..., :3][solid]
    return frame


class RealCardTest(unittest.TestCase):
    #        card -> client is 繁中, told by its name, told by its picture
    CARDS = {
        "cn_shi_xie": (False, "石蟹", "石蟹"),
        "tw_hei_wei": (True, "蓝鳍金枪鱼", "蓝鳍金枪鱼"),
        "tw_hai_pan_che": (True, "北太平洋海星", "北太平洋海星"),
        "tw_hu_die_maximum": (True, "蝴蝶鱼", "蝴蝶鱼"),
        # One character read wrong: the picture tells.
        "cn_kuan_qi_lie_misread": (False, None, "宽鳍鱲"),
        "tw_ping_he_lie_misread": (True, None, "宽鳍鱲"),
        "cn_shi_yu_misread": (False, None, "鰤鱼"),
        # Too small a fish, or the card still growing: the name tells.
        "cn_luo_hai_die_tiny": (False, "裸海蝶", None),
        "cn_fei_yu_growing": (False, "飞鱼", None),
        # Only just opening: neither, look again.
        "cn_too_early": (False, None, None),
    }

    def test_both_clients(self):
        for name, (traditional, by_name, by_picture) in self.CARDS.items():
            with self.subTest(card=name):
                frame = card(name)
                texts = read(frame, traditional)
                told = species.by_name(texts)
                self.assertEqual(by_name, told and told.name, texts)
                for spot in {None, *(f.spot for f in species.FISH if f.name in (by_name, by_picture))}:
                    seen = species.by_picture(frame, spot)
                    self.assertEqual(by_picture, seen and seen.name)

    def test_a_2k_or_4k_window(self):
        for scale in (4 / 3, 2):
            frame = cv2.resize(card("tw_hei_wei"), None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            self.assertEqual("蓝鳍金枪鱼", species.by_picture(frame, 3).name)


class TableTest(unittest.TestCase):
    def test_every_fish_has_a_picture_and_one_spot(self):
        self.assertEqual(84, len(species.FISH))
        self.assertEqual(84, len(NAMED))
        self.assertEqual(84, len({fish.name_tw for fish in species.FISH}))
        self.assertEqual(list(range(1, 85)), [fish.number for fish in species.FISH])
        for fish in species.FISH:
            self.assertTrue(fish.picture.is_file(), fish)
        self.assertEqual([14, 14, 14, 14, 15, 13], [len(species.in_spot(i)) for i in range(len(scene.SPOTS))])

    def test_each_name_is_read_on_both_clients(self):
        for fish in species.FISH:
            for text, traditional in ((fish.name, False), (fish.name_tw, True)):
                line = game_text.to_tool_text(f"{text} x1", traditional)
                self.assertEqual(fish, species.by_name(["一般", line, "20cm"]), line)

    def test_a_part_of_a_name_is_no_answer(self):
        # 旗鱼 is 蓝枪鱼 in 繁中 and the end of 云旗鱼.
        for text in ("鱼 x1", "云旗", "金枪鱼x1", "", "x1"):
            self.assertIsNone(species.by_name([text]), text)


class PanelTest(unittest.TestCase):
    def test_a_full_spot_on_both_clients(self):
        for name in ("tw_lake.jpg", "cn_lake.jpg"):
            frame = real(name, 1360, 100)
            self.assertEqual(["caught"] * 14 + ["empty"], dex.tiles(frame), name)
            self.assertEqual(frozenset(), dex.missing(frame, 0))
            for spot in (4, 5):  # 15 and 13 fish: not this panel
                self.assertIsNone(dex.missing(frame, spot))

    def test_the_missing_ones(self):
        for scale in (0.5, 1, 4 / 3, 2):
            for spot, gone in ((4, {70, 71}), (5, set(range(72, 85))), (1, {15}), (2, {39}), (3, set())):
                frame = cv2.resize(panel(spot, gone, locked=spot == 5), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                self.assertEqual(gone, dex.missing(frame, spot), (scale, spot))

    def test_nothing_is_told_from_another_page(self):
        for frame in (np.zeros((1080, 1920, 3), np.uint8), np.full((1080, 1920, 3), 200, np.uint8), fake.WATER):
            for spot in range(6):
                self.assertIsNone(dex.missing(frame, spot))

    def test_a_locked_spot_is_told_by_its_words(self):
        for text, traditional in (("未解锁", False), ("未解鎖", True)):
            line = game_text.to_tool_text(text, traditional)
            self.assertTrue(any(word in line for word in dex.LOCKED_WORDS))
            self.assertIsNone(scene.spot_of(line))


class DialTest(unittest.TestCase):
    def test_the_hand_tells_not_the_lit_half(self):
        x, y = dex.SCENE_DIAL[0] - 40, dex.SCENE_DIAL[1] - 40
        for name, when in (("scene_day", "day"), ("scene_night", "night"), ("scene_night_sun_lit", "night")):
            self.assertEqual(when, dex.time_of_day(real(f"{name}.png", x, y)), name)
        x, y = dex.MAP_DIAL[0] - 40, dex.MAP_DIAL[1] - 40
        for name, when in (("map_day", "day"), ("map_night", "night")):
            self.assertEqual(when, dex.time_of_day(real(f"{name}.png", x, y), dex.MAP_DIAL), name)
        self.assertEqual("", dex.time_of_day(fake.WATER))


class PlanTest(unittest.TestCase):
    def plan(self, *names, shut=()):
        plan = dex.Plan(shut=set(shut))
        for spot in range(6):
            plan.set_spot(spot, {NAMED[name].number for name in names if NAMED[name].spot == spot})
        return plan

    def test_stays_until_its_spot_is_done_then_the_next(self):
        plan = self.plan("鲤鱼", "小丑鱼", "飞鱼")
        self.assertEqual(5, plan.next_spot(5, "day"))
        self.assertTrue(plan.caught(NAMED["飞鱼"]))
        self.assertFalse(plan.caught(NAMED["飞鱼"]))
        self.assertEqual(0, plan.next_spot(5, "day"))
        plan.caught(NAMED["鲤鱼"])
        self.assertEqual(1, plan.next_spot(0, "day"))
        plan.caught(NAMED["小丑鱼"])
        self.assertIsNone(plan.next_spot(1, "day"))
        self.assertEqual([], plan.left())

    def test_day_and_night(self):
        plan = self.plan("北方狗鱼", "石鲷")  # a day one at 0, a night one at 1
        self.assertEqual((0, 1), (plan.next_spot(1, "day"), plan.next_spot(0, "night")))
        self.assertEqual((0, 1), (plan.next_spot(0, ""), plan.next_spot(1, "")))  # not known: stay
        plan = self.plan("石鲷", "锤头鲨")  # both by night, both at 1: wait there
        self.assertEqual(1, plan.next_spot(1, "day"))

    def test_legends_come_last(self):
        plan = self.plan("内萨", "巨骨舌鱼", "鲈鱼")
        self.assertEqual(1, plan.next_spot(0, "day"))
        plan.caught(NAMED["鲈鱼"])
        self.assertEqual(0, plan.next_spot(1, "day"))

    def test_an_hour_for_nothing_lets_the_others_have_a_go(self):
        plan = self.plan("鲤鱼", "小丑鱼")
        plan.ran_dry(0)
        self.assertEqual(1, plan.next_spot(0, "day"))
        plan.ran_dry(1)
        # Each has had an hour: turn about, not a second hour here.
        self.assertEqual(0, plan.next_spot(1, "day"))
        self.assertEqual(0, plan.next_spot(0, "day"))  # and it stays there
        plan.ran_dry(0)
        self.assertEqual(1, plan.next_spot(0, "day"))
        self.assertEqual(1, plan.next_spot(1, "day"))
        # The only spot left keeps going.
        plan.set_spot(0, ())
        plan.ran_dry(1)
        self.assertEqual(1, plan.next_spot(1, "day"))

    def test_three_spots_take_turns(self):
        plan, here, went = self.plan("鲤鱼", "小丑鱼", "鳕鱼"), 0, []
        for _hour in range(6):
            plan.ran_dry(here)
            here = plan.next_spot(here, "day")
            went.append(here)
        self.assertEqual([1, 2, 0, 1, 2, 0], went)

    def test_a_locked_spot_is_never_picked(self):
        plan = self.plan("鲤鱼", "飞鱼", shut={5})
        plan.caught(NAMED["鲤鱼"])
        self.assertIsNone(plan.next_spot(0, "day"))
        self.assertEqual(["飞鱼"], [fish.name for fish in plan.left()])


class Game(fake.FakeGame):
    """The fishing screens with a 图鉴: ``lacks`` = names missing, ``locked`` =
    spots not unlocked, ``catch`` = spot -> what comes there, one after the
    other (then the last again)."""

    def __init__(self, clock, lacks=(), locked=(), catch=None, unreadable=(), panels=True, garbled=False, blurred=None, **kw):
        super().__init__(clock, **kw)
        self.lacks = {NAMED[name].number for name in lacks}
        self.locked = set(locked)
        self.catch = {spot: list(names) for spot, names in (catch or {}).items()}
        self.unreadable = set(unreadable)  # landed fish whose card nobody reads
        self.panels = panels
        self.blurred = dict(blurred or {})  # spot -> looks at its panel that show no fish
        self.garbled = garbled  # a locked spot's words come out wrong, its price does not
        self.log = []  # (spot, name) of every fish
        self.permit_presses = self.maps = 0
        self._drawn = {}

    def named(self):
        while len(self.log) < self.landed:
            names = self.catch.get(self.spot) or ["鲶鱼"]
            name = names.pop(0) if len(names) > 1 else names[0]
            self.log.append((self.spot, name))
            self.lacks.discard(NAMED[name].number)
        return self.log[-1][1]

    def _shot(self):
        if self.state == "map" and self.blurred.get(self.map_spot, 0) > 0:
            self.blurred[self.map_spot] -= 1
            return super()._shot()
        if self.state == "map" and self.panels:
            key = (self.map_spot, frozenset(self.lacks), self.map_spot in self.locked)
            if key not in self._drawn:
                self._drawn[key] = panel(self.map_spot, self.lacks, key[2])
            return self._drawn[key]
        return super()._shot()

    def lines(self):
        lines = super().lines()
        if self.state == "map" and self.map_spot in self.locked:
            name = (fake.SPOT_TW if self.traditional else fake.SPOT_CN)[self.map_spot]
            out = []
            for x, y, text in lines:
                if name in text:
                    text = "未解鎖" if self.traditional else "未解锁"
                if y > 1000 and x > 1500:
                    text = "購買進入許可證 20000" if self.traditional else "购买进入许可证 20000"
                if self.garbled:
                    text = "20,O00" if y > 1000 and x > 1500 else "|||"
                out.append([x, y, text])
            return out
        return lines

    def click(self, x, y, after_sleep=0.0):
        if self.state == "map" and self.map_spot in self.locked and fake.near((x, y), 1653, 1018):
            self.permit_presses += 1
            return
        was = self.state
        super().click(x, y, after_sleep)
        self.maps += self.state == "map" and was != "map"

    def boxes(self, frame, roi, name):
        if self.state == "result" and roi == species.NAME_ROI:
            self.tick(0.02)
            fish = NAMED[self.named()]
            text = f"{fish.name_tw if self.traditional else fish.name} x1"
            if self.landed in self.unreadable:
                return []
            line = game_text.to_tool_text(text, self.traditional)
            return [SimpleNamespace(name=line, x=880, y=120, width=90, height=30)]
        return super().boxes(frame, roi, name)


class RunTest(unittest.TestCase):
    def run_task(self, count=12, options=None, when="day", spot=None, dry=None, **kw):
        clock = fake.Clock()
        game = Game(clock, **kw)
        task = fake.fake_task(game, clock, count=count, spot=spot, **{task_file.DEX_KEY: True, **(options or {})})
        task.logs = []
        task.log_info = task.log_warning = lambda text, *_a, **_k: task.logs.append(text)
        with (
            mock.patch.object(task_file, "monotonic", clock),
            mock.patch.object(species, "by_picture", return_value=None),
            mock.patch.object(dex, "time_of_day", side_effect=lambda *_a: when(clock()) if callable(when) else when),
            mock.patch.object(dex, "DRY_SECONDS", dry or dex.DRY_SECONDS),
        ):
            ok = task.run()
        return ok, task, game

    def test_fishes_spot_after_spot_until_it_is_full(self):
        for traditional in (False, True):
            for start in ("home", "idle"):
                with self.subTest(traditional=traditional, start=start):
                    ok, task, game = self.run_task(
                        traditional=traditional,
                        start=start,
                        lacks=("鲤鱼", "食人鱼", "小丑鱼", "飞鱼"),
                        catch={0: ["鲶鱼", "鲤鱼", "食人鱼"], 1: ["小丑鱼"], 5: ["红绿灯鱼", "飞鱼"]},
                    )
                    self.assertTrue(ok, task.info.get("状态"))
                    self.assertEqual([0, 0, 0, 1, 5, 5], [spot for spot, _name in game.log])
                    self.assertEqual(set(), game.lacks)
                    self.assertIn("补到 4 种（鲤鱼、食人鱼、小丑鱼、飞鱼），图鉴补满了，", task.info["状态"])
                    self.assertEqual((0, ""), (task.info["图鉴还缺"], task.info["图鉴缺的鱼"]))
                    self.assertEqual("home", game.state)
                    self.assertEqual([task.info["状态"]], task.notes)

    def test_a_full_one_at_the_start(self):
        for start in ("home", "idle"):
            with self.subTest(start=start):
                ok, task, game = self.run_task(start=start)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual((0, "home"), (game.casts, game.state))
                self.assertIn("图鉴已经满了，没有缺的鱼", task.info["状态"])

    def test_a_locked_spot_is_told_once_and_fishing_goes_on(self):
        for traditional, name in ((False, "天空岛"), (True, "天空岛")):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(
                    count=5,
                    traditional=traditional,
                    start="home",
                    lacks=("小丑鱼", "飞鱼", "锯鲨"),
                    locked=(4, 5),
                    catch={1: ["鲈鱼", "小丑鱼", "鲈鱼"]},
                )
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual([1] * 5, [spot for spot, _name in game.log])  # stays where it was
                self.assertEqual((0, 1), (game.permit_presses, game.sails))
                told = [note for note in task.notes if "还没解锁" in note]
                self.assertEqual(1, len(told))
                self.assertIn(f"「亚特兰蒂斯」（缺 1 种）、「{name}」（缺 1 种）还没解锁", told[0])
                self.assertIn("图鉴还缺 2 种", task.info["状态"])

    def test_a_locked_spot_whose_words_are_misread(self):
        ok, task, game = self.run_task(count=2, start="home", garbled=True, lacks=("锯鲨", "飞鱼"), locked=(4, 5))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual([0] * 2, [spot for spot, _name in game.log])
        self.assertEqual(0, game.permit_presses)
        self.assertEqual(1, len([note for note in task.notes if "还没解锁" in note]))

    def test_the_permit_button_is_told_by_its_price(self):
        for texts in (["购买进入许可证 20000"], ["许可证"], ["1,000"], ["Buy", "2 500"], ["1OOO"]):
            self.assertTrue(scene.permit_button(texts), texts)
        for texts in ([], ["启航"], ["移动"], ["出航"], ["Sail"], ["启航 6"]):
            self.assertFalse(scene.permit_button(texts), texts)

    def test_a_permit_is_not_bought_without_the_words_either(self):
        # The last look before the press: whatever the panel said.
        with mock.patch.object(task_file.FishingTask, "_pick_spot", lambda self, _spot: True):
            ok, _task, game = self.run_task(
                count=1, options={task_file.DEX_KEY: False}, start="dock", spot=scene.SPOTS[5][0], garbled=True, locked=(0,)
            )
        self.assertFalse(ok)
        self.assertEqual((0, 0), (game.permit_presses, game.sails))

    def test_only_locked_ones_left_at_the_start(self):
        for spot, where in ((None, 0), (scene.SPOTS[2][0], 2)):
            ok, task, game = self.run_task(count=2, start="home", spot=spot, lacks=("飞鱼",), locked=(5,))
            self.assertTrue(ok, task.info.get("状态"))
            self.assertEqual([where] * 2, [at for at, _name in game.log])
            self.assertEqual(0, game.permit_presses)

    def test_the_players_own_stops_still_hold(self):
        options = {task_file.STOP_KEY: task_file.STOP_FULL}
        ok, task, game = self.run_task(count=None, options=options, lacks=("鲤鱼",), bag_full_after=2)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertIn("图鉴还缺 1 种，背包满了，", task.info["状态"])
        options = {task_file.STOP_KEY: task_file.STOP_HOURS}
        with mock.patch.object(task_file, "fish_hours", return_value=1 / 60):
            ok, task, game = self.run_task(count=None, options=options, lacks=("鲤鱼",))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertGreater(game.landed, 1)
        self.assertIn("图鉴还缺 1 种，", task.info["状态"])

    def test_a_card_nobody_reads_is_looked_up_on_the_map(self):
        ok, task, game = self.run_task(lacks=("鲤鱼", "小丑鱼"), catch={0: ["鲤鱼"], 1: ["小丑鱼"]}, unreadable={1})
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual([0, 1], [spot for spot, _name in game.log])
        self.assertIn("图鉴补满了", task.info["状态"])

    def test_a_card_still_up_after_a_cast_that_did_nothing(self):
        # Read for the 图鉴 and closed, then cast again (with the switch off too).
        for on in (True, False):
            with self.subTest(on=on):
                clock = fake.Clock()
                task = fake.fake_task(Game(clock), clock, count=1, **{task_file.DEX_KEY: on})
                looks = [True, True]
                task.idle = lambda _frame, looks=looks: bool(looks)
                task.cast_refused = lambda _frame: None
                task.result_card = lambda _frame: True
                closed = []

                def close_result(looks=looks, closed=closed):
                    closed.append(1)
                    looks.clear()

                task.close_result = close_result
                with mock.patch.object(task_file, "monotonic", clock):
                    self.assertEqual("cast", task.cast())
                self.assertEqual([1], closed)

    def test_the_task_reads_nothing_of_its_own_that_is_never_set(self):
        # What the picker left behind once: a name nothing sets any more, on a
        # way no other test took.
        source = Path(task_file.__file__).read_text(encoding="utf-8")
        used = set(re.findall(r"self\.(\w+)", source))
        made = set(re.findall(r"self\.(\w+)[^=\n]*=(?!=)", source))
        made |= {"config_description", "config_type", "default_config", "executor"}  # ok-script's, not on the fake
        task = fake.fake_task(Game(clock := fake.Clock()), clock, count=1)
        self.assertEqual([], sorted(name for name in used - made if not hasattr(task, name)))

    def test_night_falls(self):
        ok, task, game = self.run_task(
            count=5,
            when=lambda now: "day" if now < 125 else "night",
            lacks=("北方狗鱼", "石鲷"),
            catch={0: ["鲶鱼"], 1: ["石鲷"]},
        )
        self.assertTrue(ok, task.info.get("状态"))
        spots = [spot for spot, _name in game.log]
        # The day fish's spot, the night one's until it is caught, back to wait.
        self.assertEqual((0, 1, 0), (spots[0], spots[spots.index(1)], spots[-1]))
        self.assertEqual(1, spots.count(1))

    def test_an_hour_for_nothing(self):
        ok, task, game = self.run_task(
            count=6, dry=18.0, lacks=("鲤鱼", "小丑鱼"), catch={0: ["鲶鱼"], 1: ["小丑鱼"]}
        )
        self.assertTrue(ok, task.info.get("状态"))
        spots = [spot for spot, _name in game.log]
        self.assertEqual((0, 1, 0), (spots[0], spots[spots.index(1)], spots[-1]))

    def test_two_spots_with_nothing_new_take_turns(self):
        ok, task, game = self.run_task(count=14, dry=18.0, lacks=("鲤鱼", "小丑鱼"), catch={0: ["鲶鱼"], 1: ["鲈鱼"]})
        self.assertTrue(ok, task.info.get("状态"))
        spots = [spot for spot, _name in game.log]
        stays = [len(list(group)) for _spot, group in itertools.groupby(spots)]
        self.assertGreaterEqual(len(stays), 4, spots)
        self.assertLessEqual(max(stays) - min(stays[:-1]), 1, spots)  # each stay as long as the others

    def test_a_panel_it_cannot_read_leaves_plain_fishing(self):
        ok, task, game = self.run_task(count=3, start="home", panels=False, lacks=("鲤鱼",))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 1), (game.landed, game.maps))
        self.assertIn("没读到图鉴缺哪些鱼，", task.info["状态"])

    def test_a_spot_that_does_not_read_is_not_full(self):
        # The review of #910: the others full, 天空岛 unread, 「图鉴满了」.
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(
                    start="home", traditional=traditional, lacks=("飞鱼",), blurred={5: 10**6}
                )
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(0, game.landed)
                self.assertNotIn("满了，没有缺", task.info["状态"])
                self.assertIn("「天空岛」没看清缺哪些鱼，其他钓场都满了，", task.info["状态"])
                self.assertFalse([line for line in task.logs if "图鉴没有缺的鱼了" in line])

    def test_a_spot_that_reads_the_second_time(self):
        ok, task, game = self.run_task(start="home", lacks=("飞鱼",), blurred={5: 25}, catch={5: ["飞鱼"]})
        self.assertTrue(ok, task.info.get("状态"))
        self.assertTrue([line for line in task.logs if "看不清「天空岛」" in line])
        self.assertEqual([(5, "飞鱼")], game.log)
        self.assertIn("图鉴补满了，", task.info["状态"])

    def test_an_unread_spot_is_looked_at_again_before_the_end(self):
        # It did not read twice at the start; once the rest is done, it does.
        ok, task, game = self.run_task(
            start="home", lacks=("鲤鱼", "飞鱼"), blurred={5: 45}, catch={0: ["鲤鱼"], 5: ["飞鱼"]}
        )
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(2, len([line for line in task.logs if "看不清「天空岛」" in line]))
        self.assertEqual([(0, "鲤鱼"), (5, "飞鱼")], game.log)
        self.assertIn("图鉴补满了，", task.info["状态"])

    def test_an_unread_spot_is_named_at_the_players_own_stop(self):
        ok, task, _game = self.run_task(count=1, start="home", lacks=("鲤鱼", "飞鱼"), blurred={5: 10**6})
        self.assertTrue(ok)
        self.assertIn("图鉴还缺 1 种（「天空岛」没看清，没算进去），", task.info["状态"])

    def test_turned_on_and_off_while_it_fishes(self):
        clock = fake.Clock()
        game = Game(clock, spot=3, lacks=("鲤鱼",), catch={0: ["鲶鱼"]})
        task = fake.fake_task(game, clock, count=6)
        once, spots = task.fish_once, []

        def fish_once():
            outcome = once()
            spots.append(game.spot)
            if game.landed in (2, 4):
                task.config[task_file.DEX_KEY] = game.landed == 2
            return outcome

        task.fish_once = fish_once
        with (
            mock.patch.object(task_file, "monotonic", clock),
            mock.patch.object(species, "by_picture", return_value=None),
            mock.patch.object(dex, "time_of_day", return_value="day"),
        ):
            ok = task.run()
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual([3, 3, 0, 0, 0, 0], spots)  # off again: stays there
        self.assertIsNone(task._dex)
        self.assertNotIn("图鉴还缺", task.info)

    def test_a_locked_spot_picked_while_it_fishes(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                clock = fake.Clock()
                game = Game(clock, spot=1, locked=(5,), traditional=traditional)
                task = fake.fake_task(game, clock, count=3, home=False)
                once = task.fish_once

                def fish_once(once=once, task=task):
                    outcome = once()
                    task.config[task_file.SPOT_KEY] = "天空岛"
                    return outcome

                task.fish_once = fish_once
                with mock.patch.object(task_file, "monotonic", clock):
                    ok = task.run()
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual((1, 3, 0, 0), (game.spot, game.landed, game.permit_presses, task.recoveries))
                self.assertEqual(1, sum("还没解锁，先在原来的钓场接着钓" in note for note in task.notes), task.notes)

    def test_off_reads_nothing_and_changes_nothing(self):
        ok, task, game = self.run_task(count=2, options={task_file.DEX_KEY: False}, lacks=("飞鱼",))
        self.assertTrue(ok)
        self.assertEqual((2, 0, []), (game.landed, game.maps, game.log))
        self.assertRegex(task.info["状态"], "：钓完 2 次")
        self.assertNotIn("图鉴还缺", task.info)

    def test_names_as_the_players_own_game_has_them(self):
        names = {"天空岛": "天空島", "飞鱼": "飛魚", "宽鳍鱲": "平頜鱲"}
        with mock.patch.object(task_file, "ui_text", side_effect=lambda text: names.get(text, text)):
            ok, task, game = self.run_task(
                count=1, traditional=True, lacks=("宽鳍鱲", "飞鱼"), locked=(5,), catch={0: ["宽鳍鱲"]}
            )
        self.assertTrue(ok, task.info.get("状态"))
        self.assertIn("「天空島」（缺 1 种）还没解锁", task.notes[0])
        self.assertIn("补到 1 种（平頜鱲），图鉴还缺 1 种，", task.info["状态"])


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from src.ui.shell import fishing_page

        self.config = {}
        self.task = SimpleNamespace(name="自动钓鱼", enabled=False, config=self.config, info={})
        self.now = None
        for target, name, value in (
            (fishing_page.data, "task_by_class_name", lambda _name: self.task),
            (fishing_page.data, "current_task", lambda: self.now),
            (fishing_page.data, "busy", lambda: False),
            (fishing_page.actions, "can_start", lambda: True),
            (fishing_page.clone_flow, "remote_task", lambda: None),
            (fishing_page.clone_flow, "busy_in_clone", lambda: False),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.page = fishing_page.FishingPage()

    def test_off_until_the_player_turns_it_on(self):
        page = self.page
        self.assertFalse(page.dex.isChecked())
        self.assertEqual("钓到你按停止", page.banner.title.text())
        page.spot.button(scene.SPOTS[1][0]).click()
        page.dex.click()
        self.assertTrue(self.config[task_file.DEX_KEY])
        self.assertEqual("图鉴补满就收竿", page.banner.title.text())
        self.assertFalse(page.spot.isEnabled())  # it goes to the spots by itself
        self.assertEqual(scene.SPOTS[1][0], self.config[task_file.SPOT_KEY])  # kept for later
        page.dex.click()
        self.assertFalse(self.config[task_file.DEX_KEY])
        self.assertTrue(page.spot.isEnabled())
        self.assertEqual(scene.SPOTS[1][0], page.spot.value())

    def test_while_it_fishes(self):
        self.config[task_file.DEX_KEY] = True
        self.assertTrue(self.page.lacking.isHidden())
        self.task.enabled, self.now = True, self.task
        self.page.refresh()
        self.assertFalse(self.page.dex.isHidden())  # can be turned off on the way
        self.assertTrue(self.page.lacking.isHidden())  # the map not read yet
        self.task.info.update({"图鉴还缺": 2, "图鉴缺的鱼": "罗泽亚、艾里斯", "图鉴钓场": scene.SPOTS[4][0]})
        self.page.refresh()
        self.assertFalse(self.page.lacking.isHidden())
        self.assertEqual("图鉴还缺 2 种", self.page.lacking.text())
        self.assertIn("罗泽亚", self.page.lacking.toolTip())
        self.assertEqual((scene.SPOTS[4][0], 5), (self.page.spot.value(), self.page.banner.spot))
        self.assertNotIn(task_file.SPOT_KEY, self.config)  # shown only
        self.task.enabled, self.now = False, None
        self.page.refresh()
        self.assertEqual((task_file.NO_SPOT, 0), (self.page.spot.value(), self.page.banner.spot))


if __name__ == "__main__":
    unittest.main()
