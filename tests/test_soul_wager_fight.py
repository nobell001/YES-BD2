"""死魂之盘: skill lines read into numbers, and the battle model that runs them."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from soul_wager_effects import parse  # noqa: E402

from src.tasks.soul_wager import fight as model  # noqa: E402
from src.tasks.soul_wager.board import Board, Piece  # noqa: E402
from src.tasks.soul_wager.fight import Fighter, Team, end_game, fight  # noqa: E402
from src.tasks.soul_wager.items import all_items  # noqa: E402
from src.tasks.soul_wager.teams import our_team  # noqa: E402

SWORD = Fighter(stats=(2.0, 5, 5, 100, 0.0, 1))
NOBODY = Team((), 50)


class SkillLinesTest(unittest.TestCase):
    def test_a_line_with_chance_and_two_actions(self):
        parts, unread = parse("受到近程攻击时：有20%的概率使受到的伤害减少5，并减少对手1.5耐力。")
        self.assertEqual(unread, [])
        self.assertEqual(
            parts, [[["struck", "near"], [["chance", 20]], [["soften", 0, 5], ["tire", 0, 1.5]]]]
        )

    def test_the_limit_at_the_end_counts_for_the_whole_line(self):
        line = "当自身生命力低于25%时：获得各15的{0}和{5}。每场战斗最多触发1次。"
        parts, unread = parse(line)
        self.assertEqual(unread, [])
        self.assertEqual(parts, [[["low", 25], [["times", 1]], [["gain", 0, 15], ["gain", 5, 15]]]])

    def test_what_it_does_not_know_is_said(self):
        self.assertTrue(parse("战斗开始：跳一支舞。")[1])


class FightTest(unittest.TestCase):
    def test_end_game_damage_as_the_guide_shows_it(self):
        self.assertEqual([end_game(t) for t in (19, 21, 30, 47, 48)], [0, 1, 4, 9, 10])

    def test_no_fight_is_cut_short(self):
        """At 200 s a boss fight won after 210 s counted as lost (live 2026-12-26)."""
        self.assertGreater(end_game(model.LONGEST), 100_000)

    def test_the_end_game_damage_alone_ends_it_in_our_favour(self):
        end = fight(NOBODY, NOBODY)
        self.assertTrue(end.won)  # both at 0 is our win
        self.assertLess(end.seconds, 60)

    def test_damage_goes_through_the_block_first(self):
        slow = fight(Team((SWORD,), 50), Team((), 50, block=20))
        fast = fight(Team((SWORD,), 50), Team((), 50))
        self.assertTrue(slow.won and fast.won)
        self.assertAlmostEqual(slow.seconds - fast.seconds, 8, delta=4)

    def test_no_stamina_no_attack(self):
        tired = Fighter(stats=(1.0, 5, 5, 100, 50.0, 1))
        end = fight(Team((tired,), 50), Team((), 500))
        fresh = fight(Team((Fighter(stats=(1.0, 5, 5, 100, 0.0, 1)),), 50), Team((), 500))
        self.assertGreater(end.foe_left, fresh.foe_left)

    def test_regen_outlasts(self):
        regen = Fighter(stats=(0.0, 0, 0, 100, 0.0, 0), skill=[[["start"], [], [["gain", 0, 5]]]])
        foe = Team((SWORD,), 50)
        self.assertFalse(fight(NOBODY, foe).won)
        self.assertGreater(fight(Team((regen,), 50), foe).seconds, fight(NOBODY, foe).seconds)

    def test_a_skill_that_feeds_itself_ends(self):
        doubling = [[["gained", model.STRENGTH, 1], [], [["gain", model.STRENGTH, 1]]]]
        start = [[["start"], [], [["gain", model.STRENGTH, 2]]]]
        battle = model.Battle(
            Team((Fighter((0.0, 0, 0, 100, 0.0, 0), [*start, *doubling]),), 50),
            NOBODY,
            model.random,
        )
        battle.run()
        self.assertEqual(battle.sides[0].stacks[model.STRENGTH], 4)

    def test_every_unit_of_the_game_can_fight(self):
        foe = Team((SWORD,) * 3, 90)
        for piece in all_items().values():
            if not piece.is_unit:
                continue
            for level in (0, 5):
                one = Fighter(piece.at(level), piece.skill(level), {1: [1], 2: [1]}, 2)
                with self.subTest(piece.name, level=level):
                    for seed in range(3):
                        fight(Team((one, SWORD, SWORD), 90), foe, seed)

    def test_tiles_help_who_stands_on_them(self):
        pieces = [Piece(1, 20013, at=(3, 3)), Piece(2, 10036, at=(3, 3))]
        team = our_team(Board(pieces), stage=3)
        self.assertEqual(team.health, 90)
        self.assertEqual(team.fighters[0].damage, 2.0)


if __name__ == "__main__":
    unittest.main()
