"""无限抽抽乐 范围 (player 2026-12-06 via Leo 「做」): 「选择一个想要的范围(几十套
服装)，再限制至少抽到多少件才停止」 — at least N cards of a result are costumes
of the 范围; with the five wanted costumes and the least SSR, every condition
set must hold.  Frames: tests/fixtures/infinite_gacha (繁中 2K + 简中 4K clone).
"""

import unittest
from unittest import mock

from src.tasks import InfiniteGachaTask as task_file
from src.tasks import infinite_gacha as gacha
from tests.test_infinite_gacha import (
    ANASTASIA,
    LIVE_A,
    LIVE_STALL,
    MAMONIR,
    MARIA,
    MICHAELA,
    SHINE_KRY,
    SHINE_LEVIA,
    DetailGame,
    FakeGame,
    fake_task,
    frame,
)

# Cards of the fixture pages, left to right (each read against every costume).
MAMONIR_CARDS = ["Mamonir_2", "Cynthia_1", "Lucrezia_1", "Ingrid_1", "Jayden_2", "Wiggle_1", "Rigenette_1", "Lydia_1", "Wiggle_2", "Julie_1"]
MARIA_CARDS = ["Luvencia_1", "Wiggle_1", "Maria_1", "Remnunt_1", "Maria_1", "Elpis_1", "Cynthia_1", "Arines_1", "Rigenette_1", "Wiggle_1"]


def judge(name, goal, every=gacha.every_costume):
    image = frame(name)
    return gacha.judge(image, gacha.read_page(image), goal, every)


class PoolGoalTest(unittest.TestCase):
    def test_enough_cards_from_the_range_stop(self):
        pool = ("Mamonir_2", "Wiggle_2", "Justia_1", "Maria_1")
        verdict = judge(MAMONIR, gacha.Goal(pool=pool, pool_min=2))
        self.assertTrue(verdict.met)
        self.assertEqual(2, verdict.pool_sure)
        self.assertEqual({0, 8}, {f.card for f in verdict.pool_found if f.sure})

    def test_too_few_cards_draw_on(self):
        verdict = judge(MAMONIR, gacha.Goal(pool=("Mamonir_2", "Wiggle_2", "Justia_1", "Maria_1"), pool_min=3))
        self.assertFalse(verdict.met)
        self.assertFalse(verdict.maybe)

    def test_each_card_counts(self):
        # 玛丽亚 大魔法师 on cards 3 and 5: two cards of a one-costume range.
        self.assertTrue(judge(MARIA, gacha.Goal(pool=("Maria_1",), pool_min=2)).met)
        self.assertFalse(judge(MARIA, gacha.Goal(pool=("Maria_1",), pool_min=3)).met)

    def test_many_costumes_in_the_range(self):
        # Dozens ticked (here every 5★ and 4★ costume, 146): the 5★ card and
        # the two 4★ ones (cards 3 and 5) are the only three of the page.
        every = gacha.every_costume()
        stars = gacha._stars_by_costume()
        pool = tuple(c for c in every if stars[c] >= 4)
        self.assertGreater(len(pool), 100)
        self.assertTrue(judge(MAMONIR, gacha.Goal(pool=pool, pool_min=3)).met)
        self.assertFalse(judge(MAMONIR, gacha.Goal(pool=pool, pool_min=4)).met)

    def test_all_conditions_set_must_hold(self):
        pool = ("Cynthia_1", "Julie_1")
        self.assertTrue(judge(MAMONIR, gacha.Goal(("Mamonir_2",), 1, pool, 2)).met)
        self.assertFalse(judge(MAMONIR, gacha.Goal(("Mamonir_2",), 2, pool, 2)).met)  # SSR 1 only
        self.assertFalse(judge(MAMONIR, gacha.Goal(("Maria_1",), 0, pool, 2)).met)  # wanted missing
        self.assertFalse(judge(MAMONIR, gacha.Goal(("Mamonir_2",), 0, pool, 3)).met)  # range short

    def test_other_costume_of_the_same_character_is_not_counted(self):
        # 米凯拉 card 7 wears another costume than these two; 提尔 card 6 too.
        verdict = judge(MICHAELA, gacha.Goal(pool=("Michaela_1", "Michaela_2", "Tyr_1"), pool_min=1))
        self.assertFalse(verdict.met)
        self.assertFalse(verdict.maybe)

    def test_range_off_until_both_are_set(self):
        self.assertTrue(gacha.Goal(pool=("Maria_1",)).empty)
        self.assertTrue(gacha.Goal(pool_min=2).empty)
        self.assertFalse(gacha.Goal(pool=("Maria_1",), pool_min=2).empty)
        self.assertEqual(10, gacha.Goal(pool=("Maria_1",), pool_min=99).pool_need)

    def test_wanted_costume_is_scored_on_its_star_cards_only(self):
        # Leo 2026-12-06 「好可以」: a 5★ wanted costume is not scored on the
        # nine 3★/4★ cards of this page (one 5★ card).
        with mock.patch.object(gacha, "score", wraps=gacha.score) as score:
            verdict = judge(MAMONIR, gacha.Goal(("Lathel_1",), 0), every=lambda: self.fail("strict check ran"))
        self.assertFalse(verdict.met)
        self.assertEqual(1, score.call_count)

    def test_old_goals_judge_as_before(self):
        # The range adds a condition; the wanted / SSR rules are unchanged.
        self.assertTrue(judge(MAMONIR, gacha.Goal(("Mamonir_2", "Wiggle_2"), 1)).met)
        self.assertFalse(judge(MAMONIR, gacha.Goal(("Mamonir_2", "Maria_1"), 1)).met)
        self.assertTrue(judge(MARIA, gacha.Goal((), 1)).met)
        self.assertFalse(judge(MARIA, gacha.Goal((), 2)).met)


class PoolSpeedTest(unittest.TestCase):
    def test_cards_of_another_star_count_are_not_scored(self):
        # A 5★ range against a page with one 5★ card: that card only.
        stars = gacha._stars_by_costume()
        pool = tuple(c for c in gacha.every_costume() if stars[c] == 5 and c != "Mamonir_2")[:30]
        with mock.patch.object(gacha, "score", wraps=gacha.score) as score:
            verdict = judge(MAMONIR, gacha.Goal(pool=pool, pool_min=1), every=lambda: self.fail("strict check ran"))
        self.assertFalse(verdict.met)
        self.assertEqual(len(pool), score.call_count)

    def test_strict_check_stops_once_enough_are_sure(self):
        pool = tuple(MARIA_CARDS)  # every card of the page is in the range
        seen = []
        real = gacha.score

        def counted(art, costume_id, *a, **k):
            seen.append(costume_id)
            return real(art, costume_id, *a, **k)

        with mock.patch.object(gacha, "score", counted):
            verdict = judge(MARIA, gacha.Goal(pool=pool, pool_min=2))
        self.assertTrue(verdict.met)
        self.assertEqual(2, sum(1 for f in verdict.pool_found if f.runner_up))  # two cards checked strictly

    def test_every_fixture_card_is_a_costume_of_its_own_stars(self):
        # The star filter is safe: on all 80 cards the costume that matches
        # best among ALL costumes has the card's star count.
        every = gacha.every_costume()
        stars = gacha._stars_by_costume()
        for name in (MAMONIR, MARIA, LIVE_A, LIVE_STALL, SHINE_LEVIA, SHINE_KRY, MICHAELA, ANASTASIA):
            image = frame(name)
            page = gacha.read_page(image)
            arts = gacha.card_faces([gacha.work_image(image)], page)
            for index, card in enumerate(page.cards):
                best = max(every, key=lambda c: gacha.score(arts[index], c))
                self.assertTrue(gacha.card_can_be(card, best), (name, index, best, stars[best], card.stars))


class PoolVerdictTest(unittest.TestCase):
    GOAL = gacha.Goal(pool=("A_1", "B_1", "C_1"), pool_min=2)

    def test_one_sure_and_one_close_is_looked_at_again(self):
        found = [gacha.Found("A_1", 0, 0.8, True), gacha.Found("B_1", 3, 0.55, False, maybe=True)]
        verdict = gacha.verdict_of((), 0, self.GOAL, found)
        self.assertFalse(verdict.met)
        self.assertTrue(verdict.maybe)

    def test_one_sure_only_is_not_maybe(self):
        found = [gacha.Found("A_1", 0, 0.8, True), gacha.Found("B_1", 3, 0.55, False)]
        verdict = gacha.verdict_of((), 0, self.GOAL, found)
        self.assertFalse(verdict.met)
        self.assertFalse(verdict.maybe)

    def test_wanted_far_is_never_maybe(self):
        goal = gacha.Goal(("W_1",), 0, ("A_1",), 1)
        verdict = gacha.verdict_of(
            [gacha.Found("W_1", -1, 0.1, False)], 0, goal, [gacha.Found("A_1", 2, 0.55, False, maybe=True)]
        )
        self.assertFalse(verdict.maybe)


def pool_task(game, pool, need, draws=5):
    task = fake_task(game, draws=draws)
    task.config[task_file.POOL_KEY] = list(pool)
    task.config[task_file.POOL_MIN_KEY] = need
    task.config[task_file.MODE_KEY] = task_file.MODE_POOL
    return task


class PoolSettingsTest(unittest.TestCase):
    def test_range_has_no_five_cap(self):
        many = [f"C_{n}" for n in range(40)]
        self.assertEqual(tuple(many), task_file.pool_costumes(many))
        self.assertEqual(("Mamonir_2",), task_file.pool_costumes(["SacredJustia_2", "Mamonir_2", "Mamonir_2"]))
        self.assertEqual(10, task_file.pool_min(99))
        self.assertEqual(0, task_file.pool_min(None))
        self.assertEqual(5, len(task_file.wanted_costumes(many)))  # the 「全部都要有」 five stay

    def test_one_way_at_a_time(self):
        # Leo 2026-12-06 「改成二選一」: the five OR the range; SSR only with the five.
        task = pool_task(FakeGame(), ["Maria_1"], 2)
        task.config[task_file.WANTED_KEY] = ["Mamonir_2"]
        task.config[task_file.MIN_SSR_KEY] = 1
        goal = task.goal()
        self.assertEqual((), goal.wanted)
        self.assertEqual((("Maria_1",), 2, 0), (goal.pool, goal.pool_need, goal.min_ssr))  # SSR: the five only
        task.config[task_file.MODE_KEY] = task_file.MODE_WANTED
        goal = task.goal()
        self.assertEqual((("Mamonir_2",), (), 1), (goal.wanted, goal.pool, goal.min_ssr))
        del task.config[task_file.MODE_KEY]  # settings from before: the five
        self.assertEqual(("Mamonir_2",), task.goal().wanted)
        self.assertEqual(task_file.MODE_WANTED, task_file.stop_mode("whatever"))

    def test_goal_reads_the_range(self):
        task = pool_task(FakeGame(), ["Maria_1", "Wiggle_1"], 2)
        goal = task.goal()
        self.assertEqual(("Maria_1", "Wiggle_1"), goal.pool)
        self.assertEqual(2, goal.pool_need)
        self.assertIn("范围 2 套里至少 2 张", task._goal_line(goal))


class PoolDrawLoopTest(unittest.TestCase):
    def test_redraws_until_enough_range_cards_without_buying(self):
        for traditional in (True, False):  # 繁中 and 简中 clients
            game = FakeGame(traditional)
            task = pool_task(game, ["Maria_1", "Luvencia_1"], 3)
            self.assertTrue(task.run())
            self.assertEqual(1, task.draws)  # MAMONIR has none, MARIA has three
            self.assertIn("抽到了", task.info["状态"])
            self.assertIn("范围 3/3 张", task.info["上次结果"])
            self.assertEqual("new", game.now)
            self.assertFalse(any(task_file.in_buy_box(*c) for c in game.clicks))

    def test_met_on_the_first_page_presses_nothing(self):
        game = FakeGame()
        task = pool_task(game, ["Wiggle_1", "Wiggle_2", "Julie_1"], 3)
        self.assertTrue(task.run())
        self.assertEqual([], game.clicks)

    def test_range_without_a_count_does_not_start(self):
        game = FakeGame()
        task = pool_task(game, ["Maria_1"], 0)
        self.assertFalse(task.run())
        self.assertEqual([], game.clicks)

    def test_close_range_card_is_opened_and_read(self):
        # A range card not sure: its name is read like a wanted one (Leo 2026-12-05).
        maybe = gacha.Verdict(False, True, 4, (), (gacha.Found("Anastasia_2", 0, 0.55, False, maybe=True),))
        not_it = gacha.Verdict(False, False, 1)
        for traditional in (True, False):
            game = DetailGame(traditional)
            task = pool_task(game, ["Anastasia_2"], 1, draws=1)
            real = gacha.judge
            gacha.judge = lambda *a, **k: maybe if task.draws == 0 else not_it
            try:
                self.assertTrue(task.run())
            finally:
                gacha.judge = real
            self.assertIn("抽到了", task.info["状态"])
            self.assertIn("第 1 张", task.info["状态"])
            self.assertEqual([(416, 517), task_file.DETAIL_CLOSE_POINT], [(round(x), round(y)) for x, y in game.clicks])

    def test_close_range_card_naming_another_range_costume_counts(self):
        # Codex on #744: the closest guess is wrong, but the name read is another
        # costume of the range: the card still counts (a met page is not drawn away).
        maybe = gacha.Verdict(False, True, 4, (), (gacha.Found("Gray_3", 0, 0.55, False, maybe=True),))
        not_it = gacha.Verdict(False, False, 1)
        for pool, stops in ((["Gray_3", "Anastasia_2"], True), (["Gray_3", "Maria_1"], False)):
            for traditional in (True, False):
                game = DetailGame(traditional)
                task = pool_task(game, pool, 1, draws=1)
                real = gacha.judge
                gacha.judge = lambda *a, **k: maybe if task.draws == 0 else not_it
                try:
                    task.run()
                finally:
                    gacha.judge = real
                self.assertEqual((416, 517), tuple(round(v) for v in game.clicks[0]))
                if stops:
                    self.assertIn("抽到了", task.info["状态"])
                    self.assertEqual(2, len(game.clicks))  # opened, closed, nothing more
                else:
                    self.assertNotIn("抽到了", task.info["状态"])


if __name__ == "__main__":
    unittest.main()
