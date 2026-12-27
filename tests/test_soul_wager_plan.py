"""死魂之盘 without the game: the piece data, the board's rules, the next move."""

import json
import random
import unittest
from dataclasses import replace

from src.tasks.soul_wager import planner
from src.tasks.soul_wager.board import Board, Piece, cells_at, turn
from src.tasks.soul_wager.builds import WORTHS, Build, build_for
from src.tasks.soul_wager.items import all_items, item
from src.tasks.soul_wager.judge import Judge
from src.tasks.soul_wager.planner import Offer, State, next_move
from src.tasks.soul_wager.run_state import START
from src.tasks.soul_wager.teams import closest_board, known_board, season, their_team
from src.utils.game_text import to_tool_text

PLAIN, FAST = 20001, 20007  # 普通地块 2×2, 加速地块
STARTER, BRIDE, BRADE = 10036, 10066, 10143
NEST = "蜥蜴人巢穴"
FLOOR = (Piece(1, PLAIN, at=(3, 3)), Piece(2, PLAIN, at=(5, 3)))


class ItemsTest(unittest.TestCase):
    def test_every_piece_can_lie_on_the_board(self):
        for one in all_items().values():
            with self.subTest(one.name):
                self.assertTrue(one.name and one.name_tw and one.name_en)
                self.assertGreater(one.price, 0)
                if one.kind != "equipment":
                    self.assertTrue(
                        any(cells_at(one.id, (x, y), 0) for x in range(7) for y in range(7))
                    )

    def test_names_are_told_apart_in_each_language(self):
        for field in ("name", "name_tw", "name_en"):
            names = [getattr(one, field) for one in all_items().values()]
            self.assertEqual(len(names), len(set(names)), field)


class SeasonTest(unittest.TestCase):
    """What docs/soul-wager-season.zh-CN.md asks for, so that a new season cannot be half done."""

    def test_every_stage_has_its_enemies(self):
        for name, board in season()["boards"].items():
            self.assertEqual([int(n) for n in board["grids"]], list(range(1, board["stages"] + 1)))
            for stage in range(1, board["stages"] + 1):
                with self.subTest(board=name, stage=stage):
                    grid = board["grids"][str(stage)]
                    self.assertEqual([len(row) for row in grid], [7] * 7)
                    letters = {unit["letter"] for unit in season()["units"].values()} | {"·"}
                    self.assertLessEqual(set("".join(grid)), letters)
                    self.assertTrue(their_team(name, stage).fighters)

    def test_no_two_enemies_share_a_letter(self):
        letters = [unit["letter"] for unit in season()["units"].values()]
        self.assertEqual(len(letters), len(set(letters)))

    def test_the_worths_are_of_boards_and_units_that_exist(self):
        for name, rows in json.loads(WORTHS.read_text(encoding="utf-8")).items():
            self.assertIn(name, season()["boards"])
            self.assertTrue(all(item(int(one)).is_unit for one in rows))

    def test_a_run_starts_on_a_possible_board(self):
        self.assertTrue(Board(START).units)

    def test_a_board_of_a_new_season_gets_the_closest_known_one(self):
        self.assertTrue(known_board(NEST, 10))
        self.assertEqual(closest_board(NEST, 10), NEST)
        self.assertFalse(known_board(NEST, 12))  # the old name on another board
        self.assertEqual(closest_board("没见过的盘", 5), "癫狂神殿")
        self.assertEqual(closest_board("没见过的盘", 20), list(season()["boards"])[-1])
        self.assertEqual(closest_board("没见过的盘", 15, 4), "废弃据点")
        self.assertEqual(closest_board("没见过的盘", 10, 2), "癫狂神殿2")
        self.assertTrue(build_for("没见过的盘").worths)

    def test_the_boards_have_other_names_in_traditional_chinese(self):
        """Played against the enemies of board 5 for 「沒落的據點」, 4K clone 2026-12-26."""
        names = ("瘋狂神殿", "瘋狂神殿2", "蜥蜴人巢穴", "沒落的據點", "沒落的據點2")
        for name, (board, one) in zip(names, season()["boards"].items(), strict=True):
            for shown in (name, to_tool_text(name, True)):
                self.assertTrue(known_board(shown, one["stages"]), shown)
                self.assertEqual(closest_board(shown, one["stages"]), board)


class BoardTest(unittest.TestCase):
    def test_four_turns_come_back(self):
        self.assertEqual(turn(2, 1, 1), (-1, 2))
        self.assertEqual(turn(2, 1, 4), (2, 1))

    def test_nothing_sticks_out(self):
        self.assertIsNone(cells_at(PLAIN, (6, 6), 0))
        self.assertEqual(len(cells_at(PLAIN, (5, 5), 0)), 4)

    def test_a_unit_needs_floor_and_an_empty_place(self):
        with self.assertRaises(ValueError):
            Board((Piece(3, BRIDE, at=(0, 0)),))
        board = Board(FLOOR)
        put = next(board.places(Piece(3, BRIDE)))
        full = Board((*FLOOR, put))
        self.assertFalse(full.allows(replace(put, uid=4)))
        self.assertEqual(full.free, board.tiles - cells_at(put.item_id, put.at, put.turns))

    def test_tiles_do_not_overlap_and_stay_together(self):
        for put in Board(FLOOR).places(Piece(3, PLAIN)):
            Board((*FLOOR, put))  # raises on overlap
            self.assertNotEqual(put.at, (0, 6))

    def test_one_big_unit_is_counted_once(self):
        tiles = tuple(
            Piece(i, PLAIN, at=(x, y))
            for i, (x, y) in enumerate((x, y) for x in (0, 2, 4) for y in (0, 2, 4))
        )
        board = Board(tiles)
        most = 0
        for one in board.places(Piece(20, BRIDE)):
            for other in Board((*tiles, one)).places(Piece(21, BRADE)):
                both = Board((*tiles, one, other))
                most = max(most, both.links(one))
        self.assertLessEqual(most, 1)


class CoreTest(unittest.TestCase):
    """A board's core (season.json) is taken wherever the shop shows it and
    kept: the units look cheap alone and win the hard stages together."""

    WIGGLE, PALETTE, HUNTER = 10015, 10161, 10003  # three cells in a row, twice; two cells
    BUILD = Build({BRADE: (0.9, 0.9), 10015: (0.1, 0.1)}, core={10015: 2, 10161: 1})
    WIDE = tuple(Piece(n + 1, PLAIN, at=(1 + 2 * (n % 3), 1 + 2 * (n // 3))) for n in range(6))

    def move(self, pieces, offers, coins=20, **more):
        return next_move(State(coins, tuple(offers), tuple(pieces), **more), self.BUILD)

    def put(self, placed, *units):
        for uid, unit in enumerate(units, 50 + len(placed)):
            places = planner.best_places(placed, Piece(uid, unit), self.BUILD)
            placed = (*placed, places[0][1])
        return placed

    def filled(self, placed, unit):
        while planner.best_places(placed, Piece(0, unit), self.BUILD):
            placed = self.put(placed, unit)
        return placed

    def test_the_core_is_bought_before_what_is_worth_more_alone(self):
        offers = [Offer(0, BRADE, 12), Offer(1, self.WIGGLE, 4)]
        move = self.move(self.WIDE, offers)
        self.assertEqual((move.kind, move.slot), (planner.BUY, 1), move)

    def test_no_more_copies_than_the_board_is_won_with(self):
        placed = self.put(self.WIDE, self.WIGGLE, self.WIGGLE)
        move = self.move(placed, [Offer(0, BRADE, 12), Offer(1, self.WIGGLE, 4)])
        self.assertEqual((move.kind, move.slot), (planner.BUY, 0), move)

    def test_it_is_held_when_the_coins_are_short(self):
        move = self.move(self.WIDE, [Offer(3, self.PALETTE, 7)], coins=5)
        self.assertEqual((move.kind, move.slot), (planner.RESERVE, 3), move)
        held = self.move(self.WIDE, [Offer(3, self.PALETTE, 7, reserved=True)], coins=5)
        self.assertNotEqual(held.kind, planner.RESERVE, held)

    def test_on_a_full_board_the_unit_worth_least_makes_room(self):
        build = Build({self.WIGGLE: (0.1, 0.5)}, core={self.PALETTE: 1})
        low, high = self.put(FLOOR, self.WIGGLE, self.WIGGLE)[2:]
        placed = (*FLOOR, low, replace(high, level=3))
        offers = (Offer(0, self.PALETTE, 7),)
        self.assertFalse(planner.best_places(placed, Piece(0, self.PALETTE), build))
        move = next_move(State(20, offers, placed), build)
        self.assertEqual((move.kind, move.piece.uid), (planner.SELL, low.uid), move)
        rest = tuple(piece for piece in placed if piece.uid != low.uid)
        after = next_move(State(21, offers, rest), build)
        self.assertEqual((after.kind, after.slot), (planner.BUY, 0), after)
        stuck = next_move(State(20, offers, placed, stuck=frozenset({low.uid})), build)
        self.assertEqual((stuck.kind, stuck.piece.uid), (planner.SELL, high.uid), stuck)

    def test_a_core_unit_is_not_sold_for_a_better_looking_one(self):
        placed = self.put(FLOOR, self.WIGGLE, self.WIGGLE)
        offer = Offer(0, self.PALETTE, 7)  # as wide: no room beside two 威格
        loose = Build({self.PALETTE: (0.9, 0.9)})
        self.assertFalse(planner.best_places(placed, Piece(0, self.PALETTE), loose))
        self.assertTrue(planner._swaps(placed, offer, loose, 0.0, frozenset()))
        kept = replace(loose, core={self.WIGGLE: 2})
        self.assertEqual(planner._swaps(placed, offer, kept, 0.0, frozenset()), [])
        spare = replace(loose, core={self.WIGGLE: 1})  # the second copy is not core
        sold = {
            one.move.piece.uid for one in planner._swaps(placed, offer, spare, 0.0, frozenset())
        }
        self.assertEqual(len(sold), 1)

    def test_this_season_names_units_that_exist(self):
        for name, board in season()["boards"].items():
            core = board.get("core", {})
            for key, copies in core.items():
                with self.subTest(board=name, unit=key):
                    self.assertTrue(item(int(key)).is_unit)
                    self.assertIn(copies, range(1, 5))
            self.assertEqual(build_for(name).core, {int(key): n for key, n in core.items()})

    def test_a_board_without_a_core_is_played_as_before(self):
        self.assertEqual(build_for(NEST).core, {})
        state = State(20, (Offer(0, BRADE, 12),), FLOOR)
        self.assertIsNone(planner._core_move(state, FLOOR, build_for(NEST)))


class NextMoveTest(unittest.TestCase):
    def move(self, coins=20, offers=(), pieces=FLOOR, build=None, **more):
        return next_move(
            State(coins, tuple(offers), tuple(pieces), **more), build or build_for(NEST)
        )

    def test_buys_the_key_unit_first(self):
        offers = [Offer(0, 10003, 3), Offer(1, BRIDE, item(BRIDE).price)]
        move = self.move(offers=offers, build=Build({BRIDE: (1.0, 1.0)}))
        self.assertEqual((move.kind, move.slot), (planner.BUY, 1))
        Board((*FLOOR, replace(move.piece, uid=9)))

    def test_storage_goes_on_the_board_before_buying(self):
        move = self.move(pieces=(*FLOOR, Piece(5, BRIDE)), offers=[Offer(0, BRADE, 5)])
        self.assertEqual((move.kind, move.piece.uid), (planner.PLACE, 5))

    def test_never_more_than_the_coins(self):
        move = self.move(coins=2, offers=[Offer(0, BRIDE, 3)], refreshes=12, last=True)
        self.assertNotIn(move.kind, (planner.BUY, planner.REFRESH))

    def test_a_sold_slot_is_left_alone(self):
        move = self.move(offers=[Offer(0, BRIDE, 5, sold=True)])
        self.assertEqual(move.kind, planner.REFRESH)

    def test_holds_a_key_unit_it_cannot_pay_yet(self):
        offer = Offer(2, BRADE, item(BRADE).price)
        self.assertEqual(self.move(coins=1, offers=[offer]).kind, planner.RESERVE)
        held = replace(offer, reserved=True)
        self.assertEqual(self.move(coins=1, offers=[held]).kind, planner.REFRESH)

    def test_stops_refreshing(self):
        move = self.move(refreshes=planner.REFRESHES)
        self.assertEqual(move.kind, planner.BATTLE)

    def test_an_upgrade_the_game_refused_is_not_asked_again(self):
        put = next(Board(FLOOR).places(Piece(3, BRIDE)))
        pieces = (*FLOOR, put)
        grows = Build({BRIDE: (0.4, 1.6)})
        self.assertEqual(self.move(pieces=pieces, build=grows).kind, planner.UPGRADE)
        move = self.move(pieces=pieces, build=grows, capped=frozenset({BRIDE}))
        self.assertEqual(move.kind, planner.REFRESH)

    def test_before_the_last_fight_all_coins_go(self):
        move = self.move(refreshes=planner.REFRESHES, last=True)
        self.assertEqual(move.kind, planner.REFRESH)
        move = self.move(refreshes=planner.LAST_REFRESHES, last=True)
        self.assertEqual(move.kind, planner.BATTLE)

    def test_with_tries_left_the_last_stage_waits_for_what_wins_it(self):
        """All coins went into fillers on the first try, the four after it
        could only refresh (model 2026-12-26: 34 % of the bosses, now 44 %)."""
        filler = Offer(0, 10117, 4)
        plain = Build({10117: (0.1, 0.1)})
        last = State(20, (filler,), FLOOR, refreshes=planner.LAST_REFRESHES, last=True)
        self.assertEqual(next_move(last, plain).kind, planner.BUY)
        self.assertEqual(next_move(replace(last, tries=3), plain).kind, planner.BATTLE)

    def test_a_refresh_leaves_enough_for_the_reserved_unit(self):
        """Live 2026-12-26: 12 coins for 布莱德－使徒, 2 short after three refreshes."""
        brade = Offer(0, BRADE, 12, reserved=True)
        self.assertEqual(next_move(State(2, (brade,), FLOOR), Build()).kind, planner.BATTLE)
        self.assertEqual(next_move(State(3, (brade,), FLOOR), Build()).kind, planner.REFRESH)
        self.assertEqual(next_move(State(1, (brade,), FLOOR), Build()).kind, planner.REFRESH)

    def test_a_safe_stage_is_played_for_the_last_one(self):
        """Two 布莱德－使徒 win the last fight of 蜥蜴人巢穴 nearly always (model
        and three live runs 2026-12-26), one nearly never."""
        floor = (*FLOOR, Piece(3, PLAIN, at=(1, 3)), Piece(4, PLAIN, at=(3, 1)))
        one = (*floor, Piece(5, BRADE, level=5, at=(3, 3)))
        two = (*one, Piece(6, BRADE, level=5, at=(5, 3)))
        judge = Judge(NEST, 3, 12)
        self.assertGreater(judge.last.promise(two), judge.last.promise(one) + 0.3)
        self.assertGreater(judge.last.promise(one), judge.last.promise(floor))
        self.assertIsNone(judge.last.last)

    def test_whole_runs_with_a_random_shop_stay_legal(self):
        for seed in range(6):
            for board in season()["boards"]:
                with self.subTest(seed=seed, board=board):
                    self._run(random.Random(seed), build_for(board))

    def _run(self, rng, build):
        everything = list(all_items().values())
        start = next(Board(FLOOR).places(Piece(3, STARTER)))
        pieces, coins, uid = [*FLOOR, start], 25, 10
        for _stage in range(10):
            offers = self._shop(rng, everything)
            refreshes = 0
            for _step in range(80):
                price = refreshes // 6 + 1
                move = next_move(State(coins, tuple(offers), tuple(pieces), refreshes), build)
                if move.kind == planner.BATTLE:
                    break
                if move.kind == planner.REFRESH:
                    coins, refreshes = coins - price, refreshes + 1
                    new = self._shop(rng, everything)
                    offers = [
                        old if old.reserved and not old.sold else one
                        for old, one in zip(offers, new, strict=True)
                    ]
                elif move.kind == planner.RESERVE:
                    offers[move.slot] = replace(offers[move.slot], reserved=True)
                elif move.kind == planner.BUY:
                    coins -= offers[move.slot].price
                    offers[move.slot] = replace(offers[move.slot], sold=True)
                    uid += 1
                    pieces.append(replace(move.piece, uid=uid))
                else:
                    at = next(i for i, one in enumerate(pieces) if one.uid == move.piece.uid)
                    if move.kind == planner.SELL:
                        coins += (pieces.pop(at).item.price + 1) // 2
                    else:
                        self.assertEqual(move.kind, planner.UPGRADE)
                        coins -= pieces[at].item.upgrades[pieces[at].level]
                        pieces[at] = replace(pieces[at], level=pieces[at].level + 1)
                self.assertGreaterEqual(coins, 0)
                Board(pieces)
            else:
                self.fail(f"第 {_stage + 1} 关停不下来：{move}")
            coins += 16
        self.assertGreater(len(Board(pieces).units), 5)

    @staticmethod
    def _shop(rng, everything):
        return [
            Offer(slot, one.id, one.price) for slot, one in enumerate(rng.sample(everything, 4))
        ]


if __name__ == "__main__":
    unittest.main()
