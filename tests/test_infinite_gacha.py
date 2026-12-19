"""特别无限抽抽乐 (Leo 2026-12-04): the result page read, the goal, the
draw loop — and that 确定结果/购买 is never pressed.

Frames: Leo's 2K 繁中 client, 2026-12-04 (tests/fixtures/infinite_gacha).
The 简中 client's result page has not been seen yet: its words are checked
through the same tool text (game_text) only.
"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import InfiniteGachaTask as task_file
from src.tasks import infinite_gacha as gacha
from src.tasks.fiend_hunt import character_files, costumes
from src.utils import game_text

FIXTURES = Path(__file__).parent / "fixtures" / "infinite_gacha"


def frame(name: str):
    image = cv2.imread(str(FIXTURES / f"{name}.jpg"))
    assert image is not None, name
    return image


def shimmer(image, card, radius=10, colour=(230, 140, 255), strength=0.45):
    """A 5★ card's light over its face: a colour sweep and white sparkles
    (player 2026-12-05: the run stopped 「不够确定」 every few minutes)."""
    out = image.astype(np.float32).copy()
    k = image.shape[1] / 1920
    top, bottom = int((card.y - gacha.FACE_TOP) * k), int((card.y - gacha.FACE_BOTTOM) * k)
    left, right = int((card.x - gacha.FACE_HALF) * k), int((card.x + gacha.FACE_HALF) * k)
    yy, xx = np.mgrid[top:bottom, left:right].astype(np.float32)
    sweep = 0.83 * (xx - left) + 0.56 * (yy - top)
    alpha = (strength * sweep / sweep.max())[..., None]
    out[top:bottom, left:right] = out[top:bottom, left:right] * (1 - alpha) + np.array(colour, np.float32) * alpha
    for fx, fy in ((0.3, 0.25), (0.7, 0.5), (0.45, 0.8), (0.2, 0.6)):
        centre = (int(left + fx * (right - left)), int(top + fy * (bottom - top)))
        cv2.circle(out, centre, int(radius * k), (255, 255, 255), -1)
    return np.clip(out, 0, 255).astype(np.uint8)


MAMONIR = "result_mamonir_tw_1440"  # 5★ 马莫尼勒 奇迹海洋 … 威格 帽T下的炸弹
MARIA = "result_maria_tw_1440"  # 5★ 卢班希亚 … 玛丽亚 大魔法师 twice
DIALOG = "redraw_dialog_tw_1440"
REVEAL = "ssr_reveal_tw_1440"
# 2K PC's 桌面分身 (game 1920x1080, 繁中, JP¥ account) 2026-12-04 live run:
LIVE_A = "result_a_tw_1080"
LIVE_STALL = "result_stall_tw_1080"  # the page fb605d7 left unread 10 s
LIVE_DIALOG = "redraw_dialog_tw_1080"
LIVE_REVEAL = "ssr_reveal_tw_1080"
# 4K PC's 桌面分身 (game 1920x1080, 简中) 2026-12-05, frames where the light
# over a card took the raw-picture score under 0.82:
SHINE_LEVIA = "result_shine_levia_cn_1080"  # 5★ 雷比亚 card 1: raw 0.705
SHINE_KRY = "result_shine_kry_cn_1080"  # 5★ 格雷 card 1 raw 0.798, 4★ 克莉 card 2 raw 0.693
MICHAELA = "result_michaela_cn_1080"
ANASTASIA = "result_anastasia_cn_1080"  # 5★ 安娜塔西亚 热火涂鸦 on card 1
DETAIL = "card_detail_cn_1080"  # card 1 tapped: 热火涂鸦 / 安娜塔西亚 / 服装  # 5★ 米凯拉 card 7; 奥利维耶 万圣 looks most alike


class ResultPageTest(unittest.TestCase):
    def test_ten_cards_and_their_stars(self):
        page = gacha.read_page(frame(MAMONIR))
        self.assertTrue(page.complete)
        self.assertEqual([5, 3, 4, 3, 4, 3, 3, 3, 3, 3], [c.stars for c in page.cards])
        self.assertEqual(1, page.ssr_count)
        page = gacha.read_page(frame(MARIA))
        self.assertEqual([5, 3, 3, 3, 3, 4, 3, 3, 3, 3], [c.stars for c in page.cards])

    def test_rainbow_column_only_on_the_ssr(self):
        for name in (MAMONIR, MARIA):
            page = gacha.read_page(frame(name))
            self.assertEqual([True] + [False] * 9, [c.rainbow for c in page.cards], name)

    def test_any_window_size(self):
        for size in ((1920, 1080), (1280, 720), (3840, 2160)):
            image = cv2.resize(frame(MAMONIR), size, interpolation=cv2.INTER_AREA)
            self.assertEqual([5, 3, 4, 3, 4, 3, 3, 3, 3, 3], [c.stars for c in gacha.read_page(image).cards], size)

    def test_other_screens_are_no_result_page(self):
        for name in (DIALOG, REVEAL):
            self.assertFalse(gacha.read_page(frame(name)).complete, name)

    def test_a_card_counts_as_ssr_by_stars_or_rainbow(self):
        self.assertTrue(gacha.Card(0, 0, 5, False).ssr)
        self.assertTrue(gacha.Card(0, 0, 4, True).ssr)  # stars misread: the column still says SSR
        self.assertFalse(gacha.Card(0, 0, 4, False).ssr)


class CostumeTest(unittest.TestCase):
    def found(self, name, costume, size=None):
        image = frame(name)
        if size:
            image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        page = gacha.read_page(image)
        return gacha.find_costume(gacha.work_image(image), page, costume, gacha.every_costume)

    def test_wanted_costumes_on_the_page(self):
        for name, costume, card in (
            (MAMONIR, "Mamonir_2", 0),  # 5★ on the rainbow column
            (MAMONIR, "Wiggle_2", 8),
            (MAMONIR, "Jayden_2", 4),
            (MARIA, "Maria_1", 2),
            (MARIA, "Luvencia_1", 0),  # 5★ 卢班希亚 印鉴掠夺者
        ):
            hit = self.found(name, costume)
            self.assertTrue(hit.sure, (name, costume, hit))
            self.assertEqual(card, hit.card, (name, costume))

    def test_same_character_other_costume_is_not_taken(self):
        # 杰登: 漫画研究社 is on the page, 美少女信奉者 is not; 马莫尼勒: 奇迹海洋
        # is, 奇迹圣诞 is not (Leo asked about the Christmas ones).
        for name, costume in ((MAMONIR, "Jayden_1"), (MAMONIR, "Mamonir_3"), (MAMONIR, "SacredJustia_2")):
            hit = self.found(name, costume)
            self.assertFalse(hit.sure, (costume, hit))
            self.assertFalse(hit.maybe, (costume, hit))

    def test_five_star_shimmer_is_still_sure(self):
        # Synthetic light + sparkles over the 5★ face: raw-picture scores
        # 0.67-0.80 (the old 「不够确定」 band).  Light as strong as seen live
        # (radius 8): sure.  Heavier (10): sure or 「maybe」 on the right
        # card, never another costume (a maybe is looked at again).
        for name, costume in ((MAMONIR, "Mamonir_2"), (MARIA, "Luvencia_1"), (LIVE_A, "Olivier_4"), (LIVE_STALL, "Eclipse_3")):
            image = frame(name)
            card = gacha.read_page(image).cards[0]
            for radius in (8, 10):
                lit = shimmer(image, card, radius)
                page = gacha.read_page(lit)
                self.assertTrue(page.complete, (name, radius))
                hit = gacha.find_costume(gacha.work_image(lit), page, costume, gacha.every_costume)
                if radius == 8:
                    self.assertTrue(hit.sure, (name, radius, hit))
                self.assertTrue(hit.sure or hit.maybe, (name, radius, hit))
                self.assertEqual(0, hit.card)
                self.assertLess(hit.runner_up_score, gacha.MAYBE_MIN, (name, radius, hit))

    def test_live_frames_under_the_light_are_sure(self):
        for name, costume, card in ((SHINE_LEVIA, "Levia_2", 0), (SHINE_KRY, "Kry_1", 1), (SHINE_KRY, "Gray_3", 0), (MICHAELA, "Michaela_3", 6)):
            hit = self.found(name, costume)
            self.assertTrue(hit.sure, (name, costume, hit))
            self.assertEqual(card, hit.card, (name, costume))

    def test_closest_look_alike_seen_live_stays_far(self):
        # 奥利维耶 万圣 scored 0.49 on 米凯拉's card, the highest wrong score of
        # the 1500 live looks: under MAYBE_MIN, so neither sure nor asked.
        hit = self.found(MICHAELA, "Olivier_2")
        self.assertFalse(hit.sure, hit)
        self.assertFalse(hit.maybe, hit)
        self.assertLess(hit.score, gacha.MAYBE_MIN)

    def test_shimmer_does_not_make_a_look_alike_close(self):
        # Under the light, the costumes that looked most like these faces
        # on the raw picture (尤米 0.67, 蚀 黑夜 0.66) are neither sure nor
        # 「maybe」, so the run neither stops nor asks.
        for name, other in ((MARIA, "Yumi_1"), (LIVE_STALL, "Eclipse_4"), (MAMONIR, "Mamonir_1")):
            image = frame(name)
            lit = shimmer(image, gacha.read_page(image).cards[0], 12)
            hit = gacha.find_costume(gacha.work_image(lit), gacha.read_page(lit), other, gacha.every_costume)
            self.assertFalse(hit.sure, (name, other, hit))
            self.assertFalse(hit.maybe, (name, other, hit))

    def test_every_card_beats_every_other_costume_clearly(self):
        # All 70 fixture cards: own costume >= MATCH_MIN, every other
        # costume below MAYBE_MIN (no look-alike reaches the strict check).
        every = gacha.every_costume()
        for name in (MAMONIR, MARIA, LIVE_A, LIVE_STALL, SHINE_LEVIA, SHINE_KRY, MICHAELA):
            image = frame(name)
            page = gacha.read_page(image)
            small = gacha.work_image(image)
            for index, card in enumerate(page.cards):
                art = gacha.face(small, card)
                scores = sorted(((gacha.score(art, costume), costume) for costume in every), reverse=True)
                (best, costume), (second, other) = scores[0], scores[1]
                self.assertGreaterEqual(best, gacha.MATCH_MIN, (name, index, costume))
                self.assertLess(second, gacha.MAYBE_MIN, (name, index, costume, other))
                self.assertGreaterEqual(best - second, gacha.MATCH_MARGIN, (name, index))

    def test_found_at_1080p_and_4k(self):
        for size in ((1920, 1080), (3840, 2160)):
            self.assertTrue(self.found(MAMONIR, "Mamonir_2", size).sure, size)
            self.assertFalse(self.found(MAMONIR, "Mamonir_3", size).sure, size)


class GoalTest(unittest.TestCase):
    def judge(self, name, goal):
        image = frame(name)
        return gacha.judge(image, gacha.read_page(image), goal, gacha.every_costume)

    def test_costumes_and_ssr_both_must_hold(self):
        self.assertTrue(self.judge(MAMONIR, gacha.Goal(("Mamonir_2", "Wiggle_2"), 1)).met)
        self.assertFalse(self.judge(MAMONIR, gacha.Goal(("Mamonir_2", "Wiggle_2"), 2)).met)
        self.assertFalse(self.judge(MAMONIR, gacha.Goal(("Mamonir_2", "Maria_1"), 1)).met)
        self.assertTrue(self.judge(MARIA, gacha.Goal(("Maria_1",), 0)).met)

    def test_ssr_only(self):
        self.assertTrue(self.judge(MARIA, gacha.Goal((), 1)).met)
        self.assertFalse(self.judge(MARIA, gacha.Goal((), 2)).met)

    def test_two_wanted_costumes_need_two_cards(self):
        # 玛丽亚 大魔法师 stands on cards 3 and 5; asked for with 威格 炸弹狂
        # (card 2) both are found, each on its own card.
        verdict = self.judge(MARIA, gacha.Goal(("Maria_1", "Wiggle_1"), 0))
        self.assertTrue(verdict.met)
        self.assertEqual(2, len({f.card for f in verdict.found}))

    def test_one_wanted_costume_absent_skips_the_strict_check(self):
        # 玛莫妮勒 is on the page, 玛丽亚 is not: not met, and no card is
        # checked against every costume (that takes seconds per round).
        image = frame(MAMONIR)

        def every():
            raise AssertionError("strict check ran although 玛丽亚 is not on the page")

        verdict = gacha.judge(image, gacha.read_page(image), gacha.Goal(("Mamonir_2", "Maria_1"), 0), every)
        self.assertFalse(verdict.met)
        self.assertFalse(verdict.maybe)
        self.assertEqual(("Maria_1",), verdict.missing())
        # The one on the page is still named (4K live 12-05: the log said
        # 0/2 and listed only the far one).
        near = next(f for f in verdict.found if f.costume == "Mamonir_2")
        self.assertEqual(0, near.card)
        self.assertFalse(near.strict)
        line = task_file.InfiniteGachaTask._scores_line(verdict)
        self.assertIn("Mamonir_2 第 1 张", line)
        self.assertIn("没细比", line)
        self.assertIn("Maria_1 最高", line)

    def test_no_goal_is_empty(self):
        self.assertTrue(gacha.Goal().empty)
        self.assertFalse(gacha.Goal((), 1).empty)


class SettingsTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual(("A_1", "B_2"), task_file.wanted_costumes(["A_1", "B_2", "A_1", ""]))
        self.assertEqual(("A_1", "B_2"), task_file.wanted_costumes("A_1，B_2"))
        self.assertEqual((), task_file.wanted_costumes(None))
        self.assertEqual(10, task_file.min_ssr(99))
        self.assertEqual(0, task_file.min_ssr("x"))
        self.assertEqual(task_file.DEFAULT_MAX_DRAWS, task_file.max_draws(None))

    def test_older_settings_keep_five_costumes(self):
        # Leo 2026-12-04 「想要服裝最多5套」: a saved list of 13 keeps its first five.
        many = [f"C_{n}" for n in range(13)]
        self.assertEqual(tuple(many[:5]), task_file.wanted_costumes(many))
        self.assertEqual(5, gacha.MAX_WANTED)

    def test_pure_santa_is_not_in_the_pool(self):
        # Leo 2026-12-04 「純白聖誕不要在裡面」.
        self.assertIn("SacredJustia_2", gacha.NOT_IN_POOL)
        self.assertNotIn("SacredJustia_2", gacha.every_costume())
        self.assertIn("Mamonir_2", gacha.every_costume())
        self.assertEqual(("Mamonir_2",), task_file.wanted_costumes(["SacredJustia_2", "Mamonir_2"]))

    def test_only_the_pull_list_costumes(self):
        # Leo 2026-12-05 「不在卡池的服裝就把它從工具移除」: the 查看概率 list
        # (2026-12-05) holds 162 costumes, each row tapped and its name read.
        every = gacha.every_costume()
        self.assertEqual(162, len(every))
        for gone in ("Roxy_1", "Eris_1", "GoblinSlayer_1", "Yumi_1", "Mamonir_3", "Eclipse_2", "Eclipse_4", "Morpeah_2", "Justia_5"):
            self.assertNotIn(gone, every)
        # Drawn on live result pages, so in the pool.
        for kept in ("Eclipse_3", "Morpeah_3", "Mamonir_1", "Mamonir_2", "SacredJustia_1", "Rou_3"):
            self.assertIn(kept, every)
        self.assertEqual(("Mamonir_2",), task_file.wanted_costumes(["Mamonir_3", "Roxy_1", "Mamonir_2"]))

    def test_costumes_seen_after_the_list_was_read_stay_out(self):
        # 2026-12-18 the nightly list update added 斐杰「禁忌圣诞」; it joined
        # the picker and broke the count above until listed by hand.  Now
        # its first-seen date keeps it out, and a saved pick of it is dropped.
        self.assertNotIn("Valze_2", gacha.NOT_IN_POOL)
        self.assertNotIn("Valze_2", gacha.every_costume())
        self.assertTrue(gacha.left_out("Valze_2"))
        self.assertFalse(gacha.left_out("Valze_1"))  # 叛夜, first seen 2026-11-05
        self.assertEqual(("Valze_1",), task_file.wanted_costumes(["Valze_2", "Valze_1"]))
        self.assertEqual(("Valze_1",), task_file.pool_costumes(["Valze_2", "Valze_1"]))

    def test_date_rule(self):
        def costume(added="", temporary=False, costume_id="X_1"):
            return costumes.Costume(costume_id, "X", "x", temporary=temporary, added=added)

        self.assertTrue(gacha.in_pool(costume()))  # listed before dates were kept
        self.assertTrue(gacha.in_pool(costume("2026-11-22")))
        self.assertTrue(gacha.in_pool(costume(gacha.POOL_READ_ON)))
        self.assertFalse(gacha.in_pool(costume("2026-12-06")))
        self.assertFalse(gacha.in_pool(costume("2027-03-01")))
        self.assertFalse(gacha.in_pool(costume(temporary=True)))
        self.assertFalse(gacha.in_pool(costume(costume_id="SacredJustia_2")))

    def test_nightly_list_update_keeps_the_pool(self):
        # What the character-list job does when the game adds costumes: a new
        # costume of a listed character and a new character, each dated the
        # day it was seen (character_pool.merge_souseha).  The pool, the
        # picker and saved picks don't change.
        data = json.loads(character_files.characters_file().read_text(encoding="utf-8"))
        first = data["characters"][0]
        first["costumes"].append(dict(first["costumes"][0], id="NewCostume_9", added="2027-01-10"))
        data["characters"].append(
            dict(first, id="NewChar", name_zh_cn="新角色", name_zh_tw="新角色",
                 costumes=[dict(first["costumes"][0], id="NewChar_1", added="2027-01-10")])
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "characters.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            grown = costumes.load_book(path)
        before = gacha.every_costume()
        with mock.patch.object(costumes, "book", lambda: grown):
            after = gacha.every_costume()
            self.assertTrue(gacha.left_out("NewChar_1"))
            self.assertEqual((), task_file.wanted_costumes(["NewCostume_9", "NewChar_1"]))
        self.assertEqual(before, after)
        self.assertIsNotNone(grown.costume("NewChar_1"))


class NeverBuyTest(unittest.TestCase):
    def test_buy_button_is_inside_the_refused_corner(self):
        # 确定结果 / 购买 $530.00 on Leo's frame: x 1589-1810, y 970-1035 (1080p).
        for point in ((1600, 975), (1700, 1000), (1810, 1035), (1700, 1060)):
            self.assertTrue(task_file.in_buy_box(*point), point)
        for point in (task_file.REROLL_POINT, task_file.DIALOG_OK_POINT, task_file.SKIP_POINT):
            self.assertFalse(task_file.in_buy_box(*point), point)

    def test_click_safe_refuses_the_corner(self):
        task = object.__new__(task_file.InfiniteGachaTask)
        clicks, notes = [], []
        task._click_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task.log_warning = lambda message, **_k: notes.append(message)
        task.info_set = lambda *_a, **_k: None
        self.assertFalse(task._click_safe(1700, 1010, "确定结果"))
        self.assertEqual([], clicks)
        self.assertTrue(task._click_safe(1460, 1001, "再抽一次"))
        self.assertEqual([(1460, 1001)], clicks)


# Reference boxes as read on Leo's 2K frames (1080p coordinates).
WORDS = {
    ("result", task_file.BUTTONS_ROI): (
        ("再抽一次", 1416, 985, 90, 30),
        ("確定結果", 1650, 970, 95, 28),
        ("購買 $530.00", 1630, 1000, 140, 28),
    ),
    ("dialog", task_file.DIALOG_ROI): (
        ("特別無限抽抽樂", 855, 400, 210, 36),
        ("先前的10次抽抽樂結果將消失。", 815, 585, 285, 26),
        ("取消", 855, 660, 40, 26),
        ("確認", 1025, 660, 40, 26),
    ),
}


class FakeGame:
    """Screens in turn: the result page, the dialog, the animation, a new page."""

    def __init__(self, traditional=True):
        self.screens = {
            "result": frame(MAMONIR),
            "dialog": frame(DIALOG),
            "anim": frame(REVEAL),
            "new": frame(MARIA),
        }
        self.now = "result"
        self.clicks = []
        self.traditional = traditional

    def capture(self):
        return self.screens[self.now]

    def words(self, image, roi, _name):
        kind = {id(v): k for k, v in self.screens.items()}[id(image)]
        kind = "result" if kind == "new" else kind
        return [
            SimpleNamespace(name=game_text.to_tool_text(text, self.traditional), x=x, y=y, width=w, height=h)
            for text, x, y, w, h in WORDS.get((kind, roi), ())
        ]

    def click(self, x, y, after_sleep=0.0):
        self.clicks.append((x, y))
        assert not task_file.in_buy_box(x, y), (x, y)
        if self.now == "result" and abs(y - 1000) < 30 and x < 1575:
            self.now = "dialog"
        elif self.now == "dialog" and 1000 <= x <= 1090:
            self.now = "anim"
        elif self.now == "anim" and (x, y) == task_file.SKIP_POINT:
            self.now = "new"


def fake_task(game, goal_costumes=(), ssr=0, draws=5):
    task = object.__new__(task_file.InfiniteGachaTask)
    task.config = {task_file.WANTED_KEY: list(goal_costumes), task_file.MIN_SSR_KEY: ssr, task_file.MAX_DRAWS_KEY: draws}
    task.capture_frame = game.capture
    task._words = game.words
    task._click_reference = game.click
    task.sleep = lambda *_a: None
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = lambda *_a, **_k: None
    task.log_warning = lambda *_a, **_k: None
    task.notification = lambda *_a, **_k: None
    task._save = lambda *_a: None
    task._traditional = lambda: True
    task.draws = 0
    return task


class DrawLoopTest(unittest.TestCase):
    def test_redraws_until_the_wanted_costume_then_stops_without_buying(self):
        for traditional in (True, False):
            game = FakeGame(traditional)
            task = fake_task(game, ("Maria_1",))
            self.assertTrue(task.run())
            self.assertEqual(1, task.draws)
            self.assertIn("抽到了", task.info["状态"])
            self.assertEqual("new", game.now)  # stopped on the new page
            self.assertFalse(any(task_file.in_buy_box(*c) for c in game.clicks))
            # 再抽一次, 确认 (from the read boxes), then ⏭
            self.assertEqual(task_file.SKIP_POINT, game.clicks[-1])

    def test_met_on_the_first_page_presses_nothing(self):
        game = FakeGame()
        task = fake_task(game, ("Mamonir_2",), ssr=1)
        self.assertTrue(task.run())
        self.assertEqual([], game.clicks)
        self.assertEqual(0, task.draws)

    def test_no_goal_does_not_start(self):
        game = FakeGame()
        task = fake_task(game)
        self.assertFalse(task.run())
        self.assertEqual([], game.clicks)

    def test_not_on_the_result_page_draws_nothing(self):
        game = FakeGame()
        game.now = "anim"
        game.click = lambda *_a, **_k: self.fail("pressed off the result page")
        task = fake_task(game, ("Maria_1",))
        task._click_reference = game.click
        clock = iter(range(0, 1000, 3))
        import src.tasks.InfiniteGachaTask as module

        real = module.monotonic
        module.monotonic = lambda: next(clock)
        try:
            self.assertFalse(task.run())
        finally:
            module.monotonic = real
        self.assertIn("没认出结果页", task.info["状态"])

    def test_old_page_after_confirm_is_not_the_new_result(self):
        faces = task_file.faces_signature(frame(MAMONIR), gacha.read_page(frame(MAMONIR)))
        again = task_file.faces_signature(frame(MAMONIR), gacha.read_page(frame(MAMONIR)))
        other = task_file.faces_signature(frame(MARIA), gacha.read_page(frame(MARIA)))
        self.assertTrue(task_file.same_faces(faces, again))
        self.assertFalse(task_file.same_faces(faces, other))


class RelookTest(unittest.TestCase):
    """A 「not sure」 page is looked at on more frames before the player is asked."""

    def run_with(self, verdicts, traditional=True):
        game = FakeGame(traditional)
        task = fake_task(game, ("Maria_1",), draws=1)
        calls = []
        real = gacha.judge

        def judge(frame_, page, goal, every, load=None, more=()):
            calls.append(len(list(more)))
            return verdicts[min(len(calls), len(verdicts)) - 1]

        gacha.judge = judge
        try:
            task.run()
        finally:
            gacha.judge = real
        return task, game, calls

    MAYBE = gacha.Verdict(False, True, 1, (gacha.Found("Maria_1", 2, 0.43, False, maybe=True),))
    MET = gacha.Verdict(True, False, 1, (gacha.Found("Maria_1", 2, 0.80, True),))
    NOT = gacha.Verdict(False, False, 1, (gacha.Found("Maria_1", -1, 0.20, False),))

    def test_sure_on_a_later_frame_stops_as_got_it(self):
        for traditional in (True, False):  # 繁中 and 简中 clients
            task, game, calls = self.run_with([self.MAYBE, self.MET], traditional)
            self.assertEqual([0, gacha.RELOOK_FRAMES], calls)
            self.assertIn("抽到了", task.info["状态"])
            self.assertEqual([], game.clicks)  # nothing pressed, no buy

    def test_not_it_on_later_frames_draws_on(self):
        for traditional in (True, False):
            task, game, calls = self.run_with([self.MAYBE, self.NOT, self.NOT], traditional)
            self.assertEqual(1, task.draws)
            self.assertNotIn("不够确定", task.info["状态"])
            self.assertFalse(any(task_file.in_buy_box(*c) for c in game.clicks))

    def test_still_not_sure_asks_the_player(self):
        for traditional in (True, False):
            task, game, calls = self.run_with([self.MAYBE, self.MAYBE], traditional)
            self.assertIn("不够确定", task.info["状态"])
            self.assertEqual(0, task.draws)

    def test_log_says_each_wanted_costume_score(self):
        verdict = gacha.Verdict(
            False,
            True,
            1,
            (
                gacha.Found("Maria_1", 2, 0.43, False, maybe=True, runner_up="Loen_3", runner_up_score=0.21),
                gacha.Found("Wiggle_1", -1, 0.12, False),
            ),
        )
        line = task_file.InfiniteGachaTask._scores_line(verdict)
        self.assertIn("Maria_1 第 3 张 0.43 不够确定，次像 Loen_3 0.21", line)
        self.assertIn("Wiggle_1 最高 0.12", line)

    def test_frames_of_another_page_are_not_counted(self):
        game = FakeGame()
        task = fake_task(game)
        page = gacha.read_page(frame(MAMONIR))
        shots = iter([frame(MAMONIR), frame(MARIA), frame(DIALOG)])
        task.capture_frame = lambda: next(shots)
        self.assertEqual(1, len(task._relook(page)))


class CardNameTest(unittest.TestCase):
    """Leo 2026-12-05: a costume still not sure is opened and its name read."""

    def test_names_of_both_clients(self):
        self.assertTrue(gacha.name_says("热火涂鸦 安娜塔西亚 服装", "Anastasia_2"))
        self.assertTrue(gacha.name_says("火之塗鴉 安娜塔西亞 服裝", "Anastasia_2"))  # 繁中 client
        self.assertFalse(gacha.name_says("热火涂鸦 安娜塔西亚 服装", "Anastasia_1"))  # same character, other costume
        self.assertFalse(gacha.name_says("卢戈猎人 君特 服装", "Anastasia_2"))
        self.assertIsNone(gacha.name_says("", "Anastasia_2"))
        self.assertIsNone(gacha.name_says("看不懂 服装", "Anastasia_2"))  # misread: ask, never draw away
        # One character misread: no 「closest guess」 (Leo), the player is asked.
        self.assertIsNone(gacha.name_says("热火涂鸭 安娜塔西亚 服装", "Anastasia_2"))

    def test_tap_points_are_off_the_buy_corner(self):
        page = gacha.read_page(frame(ANASTASIA))
        self.assertTrue(page.complete)
        for card in page.cards:
            self.assertFalse(task_file.in_buy_box(card.x, card.y - task_file.DETAIL_TAP_ABOVE))
        self.assertEqual((416, 517), (round(page.cards[0].x), round(page.cards[0].y - task_file.DETAIL_TAP_ABOVE)))
        self.assertFalse(task_file.in_buy_box(*task_file.DETAIL_CLOSE_POINT))
        self.assertFalse(gacha.read_page(frame(DETAIL)).complete)  # the popup hides the row


class DetailGame(FakeGame):
    """The result page with card 1's detail popup on a tap of its face."""

    def __init__(self, traditional=True, names=("热火涂鸦", "安娜塔西亚", "服装"), closes=True):
        super().__init__(traditional)
        self.screens["result"] = frame(ANASTASIA)
        self.screens["detail"] = frame(DETAIL)
        self.names = names
        self.closes = closes

    def words(self, image, roi, name):
        kind = {id(v): k for k, v in self.screens.items()}[id(image)]
        if kind == "detail" and roi == task_file.DETAIL_NAME_ROI:
            texts = [gacha_tw(text) if self.traditional else text for text in self.names]
            return [
                SimpleNamespace(name=game_text.to_tool_text(text, self.traditional), x=500, y=340 + 50 * i, width=110, height=28)
                for i, text in enumerate(texts)
            ]
        if kind == "detail":
            return []
        return super().words(image, roi, name)

    def click(self, x, y, after_sleep=0.0):
        if self.now == "result" and (round(x), round(y)) == (416, 517):
            self.clicks.append((x, y))
            self.now = "detail"
            return
        if self.now == "detail":
            self.clicks.append((x, y))
            assert (x, y) == task_file.DETAIL_CLOSE_POINT, (x, y)
            if self.closes:
                self.now = "result"
            return
        super().click(x, y, after_sleep)


TW_NAMES = {"热火涂鸦": "火之塗鴉", "安娜塔西亚": "安娜塔西亞", "服装": "服裝", "卢戈猎人": "盧戈獵人", "君特": "君特"}


def gacha_tw(text):
    return TW_NAMES.get(text, text)


class ReadNameLoopTest(unittest.TestCase):
    MAYBE = gacha.Verdict(False, True, 4, (gacha.Found("Anastasia_2", 0, 0.55, False, maybe=True),))

    def run_game(self, game):
        task = fake_task(game, ("Anastasia_2",), draws=1)
        real = gacha.judge
        not_it = gacha.Verdict(False, False, 1, (gacha.Found("Anastasia_2", -1, 0.2, False),))
        gacha.judge = lambda *a, **k: self.MAYBE if task.draws == 0 else not_it  # the next page: not it
        try:
            result = task.run()
        finally:
            gacha.judge = real
        return task, result

    def test_its_name_stops_as_got_it(self):
        for traditional in (True, False):
            game = DetailGame(traditional)
            task, result = self.run_game(game)
            self.assertTrue(result)
            self.assertIn("抽到了", task.info["状态"], traditional)
            self.assertEqual([(416, 517), task_file.DETAIL_CLOSE_POINT], [(round(x), round(y)) for x, y in game.clicks])
            self.assertEqual("result", game.now)  # popup closed, page kept

    def test_another_name_draws_on(self):
        for traditional in (True, False):
            game = DetailGame(traditional, names=("卢戈猎人", "君特", "服装"))
            task, _ = self.run_game(game)
            self.assertNotIn("不够确定", task.info["状态"])
            self.assertIn(task_file.REROLL_POINT, [(round(x), round(y)) for x, y in game.clicks])
            self.assertFalse(any(task_file.in_buy_box(*c) for c in game.clicks))

    def test_unreadable_name_asks_the_player(self):
        game = DetailGame(names=("服装",))
        task, _ = self.run_game(game)
        self.assertIn("不够确定", task.info["状态"])
        self.assertNotIn(task_file.REROLL_POINT, [(round(x), round(y)) for x, y in game.clicks])

    def test_swallowed_tap_is_tapped_once_more(self):
        game = DetailGame()
        real_click = game.click
        taps = []

        def click(x, y, after_sleep=0.0):
            if game.now == "result" and (round(x), round(y)) == (416, 517) and not taps:
                taps.append((x, y))  # the first tap does nothing
                game.clicks.append((x, y))
                return
            real_click(x, y, after_sleep)

        game.click = click
        task, result = self.run_game(game)
        task_clicks = [(round(x), round(y)) for x, y in game.clicks]
        self.assertTrue(result)
        self.assertIn("抽到了", task.info["状态"])
        self.assertEqual([(416, 517), (416, 517), task_file.DETAIL_CLOSE_POINT], task_clicks)

    def test_popup_that_does_not_close_stops_without_drawing(self):
        game = DetailGame(closes=False)
        clock = iter(range(0, 100000))
        import src.tasks.InfiniteGachaTask as module

        real = module.monotonic
        module.monotonic = lambda: next(clock) * 0.1
        try:
            task, result = self.run_game(game)
        finally:
            module.monotonic = real
        self.assertFalse(result)
        self.assertIn("服装详情没关掉", task.info["状态"])
        self.assertNotIn(task_file.REROLL_POINT, [(round(x), round(y)) for x, y in game.clicks])
        self.assertFalse(any(task_file.in_buy_box(*c) for c in game.clicks))


class CyclingGame(FakeGame):
    """Round after round: each ⏭ shows the other result page."""

    def __init__(self):
        super().__init__()
        self.ocr_calls = 0
        self.shown = "result"

    def words(self, image, roi, name):
        self.ocr_calls += 1
        return super().words(image, roi, name)

    def click(self, x, y, after_sleep=0.0):
        self.clicks.append((x, y))
        assert not task_file.in_buy_box(x, y), (x, y)
        if self.now in ("result", "new") and abs(y - 1000) < 30 and x < 1575:
            self.now = "dialog"
        elif self.now == "dialog" and 1000 <= x <= 1090:
            self.now = "anim"
        elif self.now == "anim" and (x, y) == task_file.SKIP_POINT:
            self.shown = "new" if self.shown == "result" else "result"
            self.now = self.shown


class FastLookTest(unittest.TestCase):
    """Leo 2026-12-04 「按鈕秒點」: after the first round no OCR is needed."""

    def test_kept_buttons_replace_ocr_after_the_first_round(self):
        game = CyclingGame()
        task = fake_task(game, ("Jayden_1",), draws=6)  # never on these pages
        task.run()
        self.assertEqual(6, task.draws)
        self.assertEqual({"reroll", "dialog_title", "dialog_ok"}, set(task.kept))
        # first round: the result page (1 look, buttons only), the dialog
        # (buttons + dialog), maybe the animation; later rounds: pixels only,
        # the animation at most one OCR look each.
        self.assertLessEqual(game.ocr_calls, 6 + 2 * 6)
        self.assertLessEqual(task.ocr_looks, 3 + 6)
        self.assertFalse(any(task_file.in_buy_box(*c) for c in game.clicks))

    def test_three_looks_a_round_once_the_buttons_are_known(self):
        # 2K clone 2026-12-04: a look took ~0.5 s there, so looks are what a
        # round costs besides the game's own card animation.  After round 1:
        # the dialog, the animation, the new (settled) result — that's all.
        game = CyclingGame()
        captures = []
        real = game.capture
        game.capture = lambda: captures.append(1) or real()
        task = fake_task(game, ("Jayden_1",), draws=6)
        task.capture_frame = game.capture
        task.run()
        self.assertEqual(6, task.draws)
        self.assertLessEqual(len(captures), 6 * 3 + 3)

    def test_kept_reroll_button_is_not_seen_under_the_dimmed_dialog(self):
        result, dialog, other = frame(MAMONIR), frame(DIALOG), frame(MARIA)
        box = SimpleNamespace(x=1416, y=985, width=90, height=30)
        roi = task_file.snap_roi(box)
        kept = task_file.snap(result, roi)
        self.assertTrue(task_file.snap_alike(kept, task_file.snap(other, roi)))
        self.assertFalse(task_file.snap_alike(kept, task_file.snap(dialog, roi)))
        self.assertFalse(task_file.snap_alike(kept, task_file.snap(frame(REVEAL), roi)))

    def test_kept_dialog_ok_is_not_seen_on_result_pages(self):
        box = SimpleNamespace(x=1025, y=660, width=40, height=26)
        roi = task_file.snap_roi(box)
        kept = task_file.snap(frame(DIALOG), roi)
        self.assertTrue(task_file.snap_alike(kept, task_file.snap(frame(DIALOG), roi)))
        for other in (MAMONIR, MARIA, REVEAL):
            self.assertFalse(task_file.snap_alike(kept, task_file.snap(frame(other), roi)), other)


class LiveFramesTest(unittest.TestCase):
    """Frames from the 2K clone live run (sparkles drift over the buttons)."""

    REROLL_BOX = SimpleNamespace(x=1416, y=985, width=90, height=30)

    def test_live_result_pages_read_whole(self):
        for name in (LIVE_A, LIVE_STALL):
            self.assertTrue(gacha.read_page(frame(name)).complete, name)

    def test_kept_reroll_button_matches_through_the_sparkles(self):
        roi = task_file.snap_roi(self.REROLL_BOX)
        kept = task_file.snap(frame(LIVE_A), roi)
        self.assertTrue(task_file.snap_alike(kept, task_file.snap(frame(LIVE_STALL), roi)))
        for other in (LIVE_DIALOG, LIVE_REVEAL):
            self.assertFalse(task_file.snap_alike(kept, task_file.snap(frame(other), roi)), other)


class ReadResultTest(unittest.TestCase):
    """fb605d7 live: looks OCR skipped (OCR rests 0.6 s) said "other" and
    reset the read-twice, so a new page went unread 10-17 s."""

    def _task(self, looks):
        task = object.__new__(task_file.InfiniteGachaTask)
        seq = iter(looks)
        task._see = lambda: next(seq)
        task.sleep = lambda *_a: None
        return task

    def test_unread_looks_between_two_reads_keep_the_first(self):
        page = gacha.read_page(frame(MARIA))
        result = ("f", {"kind": "result", "page": page})
        unknown = ("f", {"kind": "unknown"})
        task = self._task([result, unknown, unknown, unknown, result])
        self.assertEqual(("f", page), task._read_result())

    def test_a_settled_read_is_taken_at_once(self):
        page = gacha.read_page(frame(MARIA))
        task = self._task([("f", {"kind": "result", "page": page, "settled": True})])
        self.assertEqual(("f", page), task._read_result())


class TraditionalWordsTest(unittest.TestCase):
    def test_both_clients_read_the_same_tool_words(self):
        for traditional, words in (
            (True, ("再抽一次", "確定結果", "購買", "特別無限抽抽樂", "確認")),
            (False, ("再抽一次", "确定结果", "购买", "特别无限抽抽乐", "确认")),
        ):
            tool = [game_text.to_tool_text(w, traditional) for w in words]
            self.assertEqual(["再抽一次", "确定结果", "购买", "特别无限抽抽乐", "确认"], tool)


if __name__ == "__main__":
    unittest.main()
