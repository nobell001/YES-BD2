"""The 魂之盘 run against a small stand-in for the game: it keeps the board,
the coins and the four offers, shows them as words where the real pages have
them, and only takes the presses and drags the real game takes."""

import contextlib
import itertools
import random
import tempfile
import threading
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from src.tasks import SoulWagerTask as module
from src.tasks.soul_wager import judge, planner, run_state, screen
from src.tasks.soul_wager.board import SIZE, Board, Piece, cells_at
from src.tasks.soul_wager.items import all_items, item
from src.tasks.SoulWagerTask import SoulWagerTask
from src.tasks.trigger.AutoLoginTask import AutoLoginTask
from src.utils import player_fix
from src.utils.press_confirm import press_and_confirm, wait_for

FIXTURES = Path(__file__).parent / "fixtures" / "soul_wager"
NAMES = ("癫狂神殿", "癫狂神殿2", "蜥蜴人巢穴", "废弃据点", "废弃据点2")
STAGES = (5, 10, 10, 15, 15)
# As read from the player's screen, YES-BD2 #193, 2026-12-27.
TUTORIAL = [
    ("芦笛娜", "点击商店道具下方的价签，即", "可预约道具。"),
    ("芦笛娜", "已预约的道具在取消预约或购", "买前，将一直保留在商店中。"),
    ("芦笛娜", "再次点击已预约道具的价签，", "即可取消预约。"),
    ("芦笛娜", "当仓库中的道具较多时，可使", "用分类按钮。"),
    ("这样就能更轻松、更快速地找", "到所需道具。"),
    ("芦笛娜", "中间区域为道具部署区。可将", "已拥有的道具摆放在此处，用", "于接下来的战斗。"),
    ("蘆笛娜", "好的！"),
]


def word(name, x, y, width=60, height=20):
    return SimpleNamespace(
        name=name, game_raw=name, x=x - width / 2, y=y - height / 2, width=width, height=height
    )


def near(point, spot, reach=30):
    return abs(point[0] - spot[0]) <= reach and abs(point[1] - spot[1]) <= reach


def shape(piece):
    """Its cells, also when it sticks out of the board."""
    middle = replace(piece, at=(3, 3))
    cells = cells_at(middle.item_id, middle.at, middle.turns)
    moved = ((x - 3 + piece.at[0], y - 3 + piece.at[1]) for x, y in cells)
    return {(x, y) for x, y in moved if 0 <= x < SIZE and 0 <= y < SIZE}


class Game:
    def __init__(self, cleared=1, results=(), seed=1, cap=5):
        self.rng = random.Random(seed)
        self.results = list(results)  # of the coming fights, then all won
        self.cleared, self.selected = cleared, cleared + 1
        self.cap = cap
        self.page, self.card = "lobby", None
        self.held = None  # the piece in the hand, where it would stand
        self.ahead = 0  # turns a piece has already when it is picked up
        self.unlit = set()  # cells whose light is not seen
        self.flicker = itertools.repeat(set())  # and those of one look only
        self.missed = set()  # right clicks the game takes no notice of, by number
        self.clicks = 0
        self.asked = False  # 「重置通关记录」 is up
        self.misread = []  # what the coins read as, in place of the right number
        self.beside = 0  # purchases that end beside the board
        # Coins as shown on coming back: not those of a sale or an upgrade.
        self.kept, self.stale = 25, None
        self.run = None
        self.done = Counter()
        self.lines = []  # the tutorial of the first shop: each press only turns a line
        self.silent = 0  # looks before it begins

    def new_run(self):
        self.run = SimpleNamespace(stage=1, tries=5, coins=25, pieces=list(run_state.START))
        self.offers = self.deal()

    def paid(self, coins, kept=True):
        self.run.coins += coins
        self.stale = None
        if kept:
            self.kept = self.run.coins

    def deal(self):
        return [
            SimpleNamespace(id=one.id, price=one.price, sold=False, locked=False)
            for one in self.rng.sample(list(all_items().values()), 4)
        ]

    # -- what is on screen --

    def words(self):
        shown = [*getattr(self, f"_{self.page}")(), *(self._card() if self.card else ())]
        if self.lines and self.page != "lobby":
            if self.silent:
                self.silent -= 1
            else:
                shown += [word(line, 760, 880, 400) for line in self.lines[0]]
        return shown

    def _lobby(self):
        if self.asked:
            yield word("重置通关记录", 960, 460, 180)
            yield word("取消", 874, 628)
            yield word("确认", 1044, 628)
        yield word(screen.LIST_WORD, 175, 125, 80)
        for row, name in enumerate(NAMES):
            yield word(name, 200, screen.FIRST_ROW_Y + screen.ROW_PITCH * row, 80)
        stages = STAGES[self.selected - 1]
        stage = self.run.stage if self.run else (stages if self.selected <= self.cleared else 1)
        yield word(NAMES[self.selected - 1], 1570, 135, 140)
        yield word(f"关卡阶段 {stage}/{stages}", 1530, 184, 140)
        tries = self.run.tries if self.run else 5
        yield word(f"挑战次数 {tries}/5", 1530, 342, 120)
        if self.selected > self.cleared + 1:
            yield word("通关前一棋盘后即可进入。", 1645, 1020, 250)
        elif self.run:
            yield word("放弃", 1566, 1017)
            yield word("挑战", 1764, 1017)
        else:
            yield word("挑战" if self.selected > self.cleared else "重新挑战", 1665, 1016)

    def _shop(self):
        yield word("商店", 1640, 48)
        coins = self.run.coins if self.stale is None else self.stale
        shown = self.misread.pop(0) if self.misread else coins
        yield word(str(shown), 1830, 48, 30)
        yield word("列表刷新", 1545, 1019, 90)
        yield word(f"STAGE.{self.run.stage}", 1701, 1018, 80)
        yield word("BATTLE", 1801, 1019, 80)
        if self.card and self.card.at is None and self.card.uid > 0:
            return  # its card lies over the shop
        for spot, offer in zip(screen.LOCK_POINTS, self.offers, strict=True):
            yield word("SOLD OUT" if offer.sold else str(offer.price), spot[0] - 50, spot[1])
            if offer.locked:
                yield word("预约", *spot, 20)

    def _card(self):
        level = f"+{self.card.level}" if self.card.level else ""
        left = self.card_left()
        if level != "+5":  # it was not read live, 2026-12-25
            yield word(self.card.item.name.replace("－", "一") + level, left + 170, 323, 200)
        if self.card.uid > 0:
            yield word("升级 1", left + 295, 781)

    def card_left(self):
        ours = self.card.uid > 0 and self.card.at is not None and self.card.at[0] <= 2
        return screen.CARD_SHIFT if ours else 0

    def _result(self):
        yield word("VICTORY" if self.won else "DEFEAT", 960, 409, 200)
        yield word(f"关卡阶段 {self.run.stage - 1}/{STAGES[self.selected - 1]}", 951, 505, 140)
        yield word(f"挑战次数 {self.run.tries}/5", 951, 616, 120)
        yield word("离开", 864, 992)
        if self.run.tries and self.run.stage <= STAGES[self.selected - 1]:
            yield word("下一关卡" if self.won else "重新挑战", 1085, 991)

    # -- what it takes --

    def cell(self, point):
        return min(
            ((x, y) for x in range(SIZE) for y in range(SIZE)),
            key=lambda c: (
                abs(screen.cell_point(c)[0] - point[0]) + abs(screen.cell_point(c)[1] - point[1])
            ),
        )

    def standing(self, point):
        return Board(self.run.pieces).units.get(self.cell(point))

    def click(self, *point):
        if self.lines and self.page != "lobby" and not self.silent:
            self.lines.pop(0)
            if not self.lines and self.page == "fight":
                self.page = "result"
            return
        if self.card is not None:
            if self.card.uid > 0 and near(point, (self.card_left() + 295, 781)):
                price = self.card.item.upgrades[self.card.level]
                if self.card.level < self.cap and price <= self.run.coins:
                    self.paid(-price, kept=False)
                    self.done["up"] += 1
                    at = self.run.pieces.index(self.card)
                    self.card = Piece(**{**vars(self.card), "level": self.card.level + 1})
                    self.run.pieces[at] = self.card
                return
            self.card = None
            if near(point, screen.CLOSE_CARD_POINT):
                return
        getattr(self, f"_click_{self.page}")(point)

    def _click_lobby(self, point):
        for row in range(len(NAMES)):
            if near(point, screen.row_point(row + 1)):
                self.selected = row + 1
        if near(point, (1566, 1017)) and self.run:
            raise AssertionError("放弃 was pressed")
        if self.asked:
            self.asked = False
            if near(point, (1044, 628)):
                self.done["reset"] += 1
                self.new_run()
                self.page = "shop"
            return
        if near(point, (1764, 1017) if self.run else (1665, 1016)):
            if not self.run and self.selected <= self.cleared:
                self.asked = True
                return
            if not self.run:
                self.new_run()
            elif self.kept != self.run.coins:
                self.stale = self.kept
            self.page = "shop"

    def _click_shop(self, point):
        for spot, offer in zip(screen.OFFER_POINTS, self.offers, strict=True):
            if near(point, spot) and not offer.sold:
                self.card = Piece(-1, offer.id)
        for spot, offer in zip(screen.LOCK_POINTS, self.offers, strict=True):
            if near(point, spot, 10):
                offer.locked = not offer.locked
        if near(point, screen.REFRESH_POINT) and self.run.coins:
            self.paid(-1)
            self.done["refresh"] += 1
            kept = self.offers
            self.offers = [
                old if old.locked and not old.sold else new
                for old, new in zip(kept, self.deal(), strict=True)
            ]
        elif near(point, screen.BATTLE_POINT):
            self.won = self.results.pop(0) if self.results else True
            self.run.stage += self.won
            self.run.tries -= not self.won
            self.done["won" if self.won else "lost"] += 1
            self.page = "result"
        elif 560 < point[0] < 1350 and 320 < point[1] < 900:
            self.card = self.standing(point)

    def _fight(self):
        return ()

    def _click_fight(self, point):
        raise AssertionError("pressed in a fight")

    def _click_result(self, point):
        over = not self.run.tries or self.run.stage > STAGES[self.selected - 1]
        if near(point, (864, 992)):
            self.page = "lobby"
            if over:
                if self.won:
                    self.cleared = max(self.cleared, self.selected)
                    self.selected = min(self.selected + 1, len(NAMES))
                self.run = None
        elif near(point, (1085, 991)) and not over:
            self.paid(16 if self.won else 10)
            self.offers = self.deal()
            self.page = "shop"

    def right_click(self):
        self.clicks += 1
        if self.held is not None and self.clicks not in self.missed:
            self.held = replace(self.held, turns=(self.held.turns + 1) % 4)

    def lit(self):
        """The cells under the held piece: green, and red where it may not go."""
        green, red = set(), set()
        if self.held is not None:
            board = Board([one for one in self.run.pieces if one.uid != self.held.uid])
            for x, y in shape(self.held):
                free = (x, y) in board.tiles and (x, y) not in board.units
                free = (x, y) not in board.tiles if self.held.item.is_tile else free
                (green if free else red).add((x, y))
        unlit = self.unlit | next(self.flicker)
        return green - unlit, red - unlit

    def drag(self, start, end, turns, before_drop=None):
        if self.lines:
            self.lines.pop(0)
            return
        if self.card is not None:
            self.card = None  # that press only closed it
            return
        for spot, offer in zip(screen.OFFER_POINTS, self.offers, strict=True):
            if near(start, spot) and not offer.sold and offer.price <= self.run.coins:
                self.done["held"] += 1
                self.held = Piece(
                    100 + self.done["held"], offer.id, at=self.cell(end), turns=self.ahead
                )
                for _ in range(turns):
                    self.right_click()
                wanted = before_drop is None or before_drop(self.right_click)
                put, self.held = self.held, None
                if not wanted and not self.beside:
                    return
                if not wanted:
                    self.beside -= 1
                    self.card = replace(put, at=None)
                    self.paid(-offer.price)
                    offer.sold = True
                elif cells_at(put.item_id, put.at, put.turns) and Board(self.run.pieces).allows(
                    put
                ):
                    self.run.pieces.append(put)
                    self.paid(-offer.price)
                    offer.sold = True
                    self.done["buy"] += 1
                return
        piece = self.standing(start)
        if piece is not None and near(end, screen.SELL_POINT):
            if before_drop is not None:
                before_drop(self.right_click)
            self.run.pieces.remove(piece)
            if self.beside:
                self.beside -= 1
                return
            self.paid((piece.item.price + 1) // 2, kept=False)
            self.done["sell"] += 1


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("RUN_FILE", "FIGHTS_FILE", "BOARDS_FILE"):
            file = Path(folder.name) / "configs" / getattr(run_state, name).name
            patcher = patch.object(run_state, name, file)
            patcher.start()
            self.addCleanup(patcher.stop)
        quick = patch.object(judge, "FIGHTS", 1)  # good buys are not what is tested here
        quick.start()
        self.addCleanup(quick.stop)

    def task(self, game, **config):
        clock = [0.0]
        task = object.__new__(SoulWagerTask)
        task.config = config
        task._unread, task._misfit_kept, task._missed = 0, False, Counter()
        task.logged = []
        task.sleep = lambda seconds=0: clock.__setitem__(0, clock[0] + seconds)
        task.info_set = lambda *_: None
        task.log_info = task.log_warning = task.logged.append
        task._save_flow_diagnostic = task.logged.append

        # The 「升级」 pill, pale or grey.
        def frame():
            grey = 220 if game.card and game.card.level < game.cap else 100
            picture = np.full((1080, 1920, 3), grey, np.uint8)
            for cells, colour in zip(game.lit(), ((0, 220, 0), (0, 0, 220)), strict=True):
                for cell in cells:
                    x, y = screen.cell_point(cell)
                    picture[y - 20 : y + 20, x - 25 : x + 25] = colour
            return picture

        task.capture_frame = frame
        task._reference_boxes = lambda _frame, roi, _name: [
            box
            for box in game.words()
            if roi[0] <= box.x + box.width / 2 <= roi[0] + roi[2]
            and roi[1] <= box.y + box.height / 2 <= roi[1] + roi[3]
        ]
        task._click_reference = lambda x, y, after_sleep=0: (
            game.click(x, y),
            task.sleep(after_sleep),
        )
        task._post_drag = lambda start, end, _s, right_clicks=0, before_drop=None, stay=False: (
            game.drag(start, end, right_clicks, before_drop)
        )
        task.press_and_confirm = lambda label, press, confirmed, **options: press_and_confirm(
            label,
            press,
            confirmed,
            sleep=task.sleep,
            log=task.log_info,
            **{**options, "clock": lambda: clock[0]},
        )

        def waited(check, seconds, *, sleep, poll):
            return wait_for(check, seconds, sleep=sleep, poll=poll, clock=lambda: clock[0])

        patcher = patch.object(module, "wait_for", waited)
        patcher.start()
        self.addCleanup(patcher.stop)
        return task

    def same_board(self, game):
        ours = run_state.load()
        self.assertEqual(ours.coins, game.run.coins)
        self.assertEqual(self.spots(ours.pieces), self.spots(game.run.pieces))

    @staticmethod
    def spots(pieces):
        return {(p.item_id, p.level, p.at, cells_at(p.item_id, p.at, p.turns)) for p in pieces}

    def test_a_board_is_cleared_and_the_next_one_begun(self):
        for seed in range(3):
            game = Game(cleared=0, results=[True, False, True, True], seed=seed)
            task = self.task(game, **{module.BOARD_KEY: "第 1 盘"})
            cleared = []
            self.assertTrue(task._play_boards(cleared), task.logged[-3:])
            self.assertEqual((cleared, game.cleared), (["癫狂神殿"], 1))
            self.assertEqual((game.done["won"], game.done["lost"]), (5, 1))
            self.assertGreater(game.done["buy"], 5)
            self.assertIsNone(run_state.load())

    def test_what_we_note_is_what_the_game_has(self):
        for seed in range(4):
            game = Game(seed=seed, cap=2)
            task = self.task(game)
            run = task._start(task._choose_board(0))
            for _ in range(4):
                self.assertTrue(task._shop(run, NAMES[run.board - 1], STAGES[run.board - 1]))
                self.same_board(game)
                result = task._fight()
                task._press("下一关", result.on, task._shop_stage, task._result)
                run.stage, run.coins = game.run.stage, game.run.coins
                run.refreshes, run.shown = 0, None

    def test_without_tries_the_run_starts_over_and_gives_up_in_the_end(self):
        game = Game(results=[False] * 20)
        task = self.task(game, **{module.RUNS_KEY: 2})
        self.assertFalse(task._play_boards([]))
        self.assertEqual(game.done["lost"], 10)
        self.assertIn("打了 2 局", task._why)
        self.assertEqual(len(run_state.json.loads(run_state.FIGHTS_FILE.read_text("utf-8"))), 10)

    def test_a_new_season_is_played_too(self):
        with patch.dict(globals(), NAMES=["没见过的盘", *NAMES[1:]]):
            game = Game(cleared=0)
            task = self.task(game, **{module.BOARD_KEY: "第 1 盘"})
            self.assertTrue(task._play_boards([]), task.logged[-3:])
        self.assertTrue(any("可能换季了" in line for line in task.logged))
        self.assertFalse(any("估计胜率" in line for line in task.logged))

    def test_another_start_than_we_know_is_not_touched(self):
        game = Game(cleared=0)
        other = replace(run_state.START[2], item_id=10016)
        with patch.object(run_state, "START", (*run_state.START[:2], other)):
            task = self.task(game)
            self.assertFalse(task._play_boards([]))
        self.assertIn("可能换季了", task._why)
        self.assertEqual(sum(game.done.values()), 0)

    def test_a_cleared_board_is_played_again_only_when_told_to(self):
        game = Game(cleared=2)
        choice = {module.BOARD_KEY: "第 1 盘"}
        task = self.task(game, **choice)
        self.assertFalse(task._play_boards([]))
        self.assertIn("已经通关", task._why)
        self.assertEqual((game.asked, game.done["reset"]), (False, 0))
        task, cleared = self.task(game, **choice, **{module.AGAIN_KEY: True}), []
        self.assertTrue(task._play_boards(cleared), task.logged[-3:])
        self.assertEqual((cleared, game.done["reset"]), (["癫狂神殿"], 1))

    def test_one_misread_of_the_coins_changes_nothing(self):
        """Live 2026-12-26: 「4」 for 13, the refresh then looked as if it had
        failed, and the next things were bought from the list before it."""
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        game.run.coins = 13
        for misread in ([4], [4, 4], [None, 4]):
            game.misread = list(misread)
            self.assertEqual(task._coins(13), 13)
            game.misread = []
        self.assertEqual(task._coins(16), 13)
        # 「4」 three times for 14: the first digit was lost (live 2026-12-26).
        game.run.coins, game.misread = 14, [4] * 6
        self.assertEqual(task._coins(14), 14)
        game.run.coins, game.misread = 13, []
        run.coins = 13

        def refresh(run, _price):
            game.click(*screen.REFRESH_POINT)
            run.coins = game.run.coins

        with patch.object(task, "_refresh", refresh):
            task._shop(run, NAMES[0], 5)  # every refresh said to have failed
        self.assertFalse([line for line in task.logged if "没放上去" in line])

    def test_the_players_own_run_is_left_alone(self):
        game = Game()
        game.new_run()
        game.run.stage = 4
        task = self.task(game)
        self.assertFalse(task._play_boards([]))
        self.assertIn("不是工具打的", task._why)
        # YES-BD2 #224: where to press, first in the 问题摘要; nothing is done
        # again from 主页, the same board would be there.
        self.assertIn("右下角的「挑战」自己打完，或者点「放弃」", task._why)
        self.assertEqual(task._no_redo_why, task._why)
        self.assertTrue([line for line in task.logged if player_fix.is_fix(line)], task.logged)
        self.assertEqual((game.page, sum(game.done.values())), ("lobby", 0))

    def test_the_tutorial_of_the_first_shop_is_clicked_through(self):
        """YES-BD2 #193: it ate the presses on the unit, which was then taken
        for a new season's, and the run was left alone ever after."""
        for silent in (0, 3, 12, 25):
            with self.subTest(silent=silent):
                game = Game(cleared=0)
                game.lines, game.silent = [*TUTORIAL, *TUTORIAL], silent
                task = self.task(game)
                run = task._start(task._choose_board(0))
                self.assertIsNotNone(run, task.logged[-3:])
                self.assertTrue(task._shop(run, NAMES[0], STAGES[0]))
                self.assertEqual(game.lines, [])
                self.assertGreater(game.done["buy"], 0)
                self.same_board(game)
                run_state.forget()

    def test_a_tutorial_without_end_is_not_taken_for_a_new_season(self):
        game = Game(cleared=0)
        game.lines = TUTORIAL * 200
        task = self.task(game)
        self.assertFalse(task._play_boards([]))
        self.assertIn("教学对话", task._why)
        self.assertEqual(sum(game.done.values()), 0)
        game.lines, game.page = [], "lobby"  # the player clicked it away
        task = self.task(game)
        self.assertIsNotNone(task._start(task._choose_board(0)))

    def test_a_tutorial_in_the_first_fight_does_not_hold_it_up(self):
        game = Game(cleared=0)
        task = self.task(game)
        run = task._start(task._choose_board(0))
        self.assertTrue(task._shop(run, NAMES[0], STAGES[0]))
        press = game._click_shop

        def battle(point):
            press(point)
            if game.page == "result":
                game.page, game.lines = "fight", list(TUTORIAL)

        with patch.object(game, "_click_shop", battle):
            self.assertIsNotNone(task._fight())
        self.assertEqual(game.lines, [])

    def test_a_run_nothing_was_done_in_is_taken_over(self):
        """YES-BD2 #194: only 「挑战」 had been pressed."""
        game = Game(cleared=0)
        game.new_run()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        self.assertTrue(task._shop(run, NAMES[0], STAGES[0]))
        self.assertGreater(game.done["buy"], 0)
        self.same_board(game)
        self.assertTrue(any("还没动过，接着打" in line for line in task.logged))

    def test_a_run_begun_anew_since_ours_is_taken_over(self):
        game = Game(cleared=0)
        task = self.task(game)
        run = task._start(task._choose_board(0))
        self.assertTrue(task._shop(run, NAMES[0], STAGES[0]))
        self.assertLess(run_state.load().coins, 20)
        game.new_run()  # 放弃 and 挑战, by the player
        game.kept, game.page = 25, "lobby"
        again = task._start(task._choose_board(0))
        self.assertEqual((again.coins, again.pieces), (25, run_state.START))
        self.same_board(game)

    def test_a_run_the_player_did_something_in_is_not_taken_over(self):
        def spent(game):
            game.paid(-1)

        def fought(game):
            game.run.tries = 4

        def raised(game):  # the coins of before it are shown on coming back
            unit = game.run.pieces[-1]
            game.run.pieces[-1] = replace(unit, level=1)
            game.paid(-unit.item.upgrades[0], kept=False)

        for change in (spent, fought, raised):
            with self.subTest(change.__name__):
                game = Game(cleared=0)
                game.new_run()
                change(game)
                before = (game.run.coins, list(game.run.pieces))
                task = self.task(game)
                self.assertFalse(task._play_boards([]))
                self.assertIn("不是工具打的", task._why)
                self.assertIn(module.OWN_RUN_TODO, task._why)
                self.assertEqual((game.run.coins, game.run.pieces), before)
                self.assertEqual(sum(game.done.values()), 0)
                self.assertIsNone(run_state.load())

    def test_our_own_run_is_gone_on_with(self):
        game = Game(cleared=0)
        task = self.task(game)
        run = task._start(task._choose_board(0))
        self.assertTrue(task._shop(run, NAMES[run.board - 1], STAGES[run.board - 1]))
        game.page = "lobby"  # stopped by the player here
        again = task._start(task._choose_board(0))
        self.assertEqual((again.pieces, again.coins), (run.pieces, run.coins))
        for more, stages in ((module.LOST_COINS, 0), (module.WON_COINS, 1)):
            with self.subTest(more=more):  # stopped in a fight: its end was not written down
                before = (run_state.load().stage, run_state.load().coins)
                game.page = "lobby"
                game.paid(more)
                game.run.stage += stages
                again = task._start(task._choose_board(0))
                self.assertEqual((again.stage, again.coins), (before[0] + stages, before[1] + more))
        game.page = "lobby"
        game.paid(7)  # and played on by hand
        self.assertIsNone(task._start(task._choose_board(0)))
        self.assertIn("棋盘可能被动过", task._why)

    def stopped_at(self, moment, game):
        """A run stopped at the so many-th pause, and what was written down."""

        class Stop(Exception):
            pass

        task = self.task(game)
        pause = task.sleep

        def sleep(seconds=0):
            nonlocal moment
            moment -= 1
            if not moment:
                raise Stop
            pause(seconds)

        task.sleep = sleep
        with contextlib.suppress(Stop):
            run = task._start(task._choose_board(0))
            task._shop(run, NAMES[0], STAGES[0])
        game.page, game.card, game.held = "lobby", None, None
        return run_state.load(), not moment

    def gone_on_with(self, game):
        task = self.task(game)
        run = task._start(task._choose_board(0))
        self.assertIsNotNone(run, task.logged[-3:])
        self.same_board(game)
        self.assertIsNone(run.then)
        return run

    def test_a_stop_at_any_moment_is_gone_on_from(self):
        """Live 2026-12-26: ended 2.5 s after a refresh, never gone on with."""
        moves = Counter()
        for seed in range(2):
            for moment in range(1 + seed * 5, 200, 11):
                game = Game(cleared=0, seed=seed)
                saved, _stopped = self.stopped_at(moment, game)
                if saved is not None and saved.then is not None:
                    moves[len(saved.then.pieces) - len(saved.pieces)] += 1
                with self.subTest(seed=seed, moment=moment):
                    self.gone_on_with(game)
                run_state.forget()
        self.assertGreater(min(moves[0], moves[1]), 0)  # in a refresh, in a purchase

    def test_a_stop_in_a_sale_or_an_upgrade_is_gone_on_from(self):
        """The game shows the coins from before these when the board is entered
        again; the unit itself tells (live 2026-12-26)."""
        unit = run_state.START[2]
        ups = [replace(unit, level=level) for level in range(3)]
        up = [planner.Move(planner.UPGRADE, piece=one) for one in ups[:2]]
        refresh, sell = planner.Move(planner.REFRESH), planner.Move(planner.SELL, piece=ups[2])
        for script in ([*up, refresh, sell, refresh], [*up, sell, refresh, refresh]):
            moment, stopped, moves = 0, True, set()
            while stopped:
                moment += 1
                left = [*script]
                game = Game(cleared=0)
                with patch.object(
                    planner,
                    "next_move",
                    lambda *_, left=left: left.pop(0) if left else planner.Move(planner.BATTLE),
                ):
                    saved, stopped = self.stopped_at(moment, game)
                if saved is not None and saved.then is not None:
                    made = saved.coins != game.run.coins
                    moves.add((len(script) - len(left), made))
                with self.subTest(moment=moment, left=len(left)):
                    self.gone_on_with(game)
                    game.page = "lobby"  # and stopped again, before anything else
                    self.gone_on_with(game)
                run_state.forget()
            self.assertGreater(moment, 40)
            for number in (1, 2, 3, 4):
                self.assertIn((number, True), moves)

    def test_somebody_elses_moves_are_not_gone_on_from(self):
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        sold = replace(run, coins=28, pieces=run.pieces[:2], shown=25)
        for then in (None, sold, replace(run, coins=24)):
            run_state.save(replace(run, then=then))
            game.page = "lobby"
            game.paid(18 - game.run.coins)
            self.assertIsNone(task._start(task._choose_board(0)))
            self.assertIn("棋盘可能被动过", task._why)

    def test_the_coins_after_a_stop(self):
        run = run_state.Run(1, coins=6)
        lobby = SimpleNamespace(stage=1, tries=5)
        task = self.task(Game())
        for started, coins, expected in (
            (replace(run, then=replace(run, coins=5, refreshes=1)), 3, 3),  # dearer than thought
            (replace(run, shown=16), 16, 6),  # upgrades for ten coins, no lost fight
            (replace(run, shown=9), 9, 6),
            (replace(run, coins=1), None, 1),
        ):
            with self.subTest(coins=coins):
                self.assertEqual(task._gone_on_with(started, lobby, coins).coins, expected)
        lobby.tries = 4
        self.assertEqual(task._gone_on_with(replace(run, shown=16), lobby, 16).coins, 16)

    def test_what_was_bought_when_it_was_stopped_is_looked_for(self):
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        then = replace(run, coins=run.coins - 4)
        then.add(Piece(0, 10016, at=(3, 3)))
        lobby = SimpleNamespace(stage=1, tries=5)
        for there, coins, pieces in ((True, 21, 4), (False, 21, 3), (False, 25, 3)):
            with (
                self.subTest(there=there, coins=coins),
                patch.object(task, "_look_for", lambda *_, there=there: there),
            ):
                found = task._gone_on_with(replace(run, then=then), lobby, coins)
                self.assertEqual((found.coins, len(found.pieces)), (coins, pieces))

    def test_the_board_still_to_clear_is_found_from_any_other(self):
        # The lobby opens on the board looked at last (live 2026-12-25: board 5, locked).
        for selected in (1, 2, 5):
            with self.subTest(selected=selected):
                game = Game(cleared=1)
                game.selected = selected
                self.assertEqual(self.task(game)._next_board().board, 2)
        game = Game(cleared=5)
        game.selected = 3
        self.assertTrue(self.task(game)._play_boards([]))
        self.assertEqual(sum(game.done.values()), 0)

    def test_an_upgrade_we_cannot_pay_is_not_the_costume_s_limit(self):
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        game.run.coins, run.coins = 0, 2  # the last coin was lost sight of
        self.assertTrue(task._upgrade(run, run.pieces[2]))
        self.assertEqual((run.coins, run.capped), (0, frozenset()))

    def test_a_locked_board_is_said_so(self):
        task = self.task(Game(cleared=1), **{module.BOARD_KEY: "第 4 盘"})
        self.assertFalse(task._play_boards([]))
        self.assertIn("还没开放", task._why)

    def bought(self, turns, **game_state):
        """悠丝缇亚, two cells, bought for a cell where she must be turned."""
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        vars(game).update(game_state)
        game.offers[0] = SimpleNamespace(id=10036, price=3, sold=False, locked=False)
        offer = planner.Offer(0, 10036, 3)
        board = Board(run.pieces)
        piece = next(
            piece
            for x in range(SIZE)
            for y in range(SIZE)
            if cells_at(10036, (x, y), turns)
            and board.allows(piece := Piece(0, 10036, at=(x, y), turns=turns))
        )
        return game, task, run, task._buy(run, offer, piece)

    def test_a_turn_the_game_did_not_take_is_made_again(self):
        """Live 2026-12-26: she stood on other cells than we thought, what was
        bought next had no room, and the run was lost."""
        for turns in (0, 1, 2, 3):
            for missed in ((), {1}, {1, 2}, {2}):
                with self.subTest(turns=turns, missed=missed):
                    game, _task, run, done = self.bought(turns, missed=set(missed))
                    self.assertTrue(done)
                    self.assertEqual(self.spots(run.pieces), self.spots(game.run.pieces))
                    self.assertEqual(run.coins, game.run.coins)

    def test_a_piece_picked_up_turned_is_turned_back(self):
        """布莱德－使徒 for (0,1) lay half off the board, turned once already;
        the one light to be seen, on (0,2), is green in both turns (live
        2026-12-27)."""
        unlit = {(1, 1), (1, 2), (0, 1), (0, 0)}
        floor = [Piece(1, 20001, at=(0, 1))]
        blade = next(one for one in all_items().values() if one.name == "布莱德－使徒")
        for ahead in range(4):
            with self.subTest(ahead=ahead):
                game = Game()
                task = self.task(game)
                run = task._start(task._choose_board(0))
                game.run.pieces = [*floor]
                run.pieces = (*floor,)
                game.ahead, game.unlit = ahead, unlit
                game.offers[0] = SimpleNamespace(id=blade.id, price=3, sold=False, locked=False)
                piece = Piece(0, blade.id, at=(0, 1))
                self.assertEqual(cells_at(blade.id, (0, 1), 0), {(0, 1), (1, 1), (0, 2), (1, 2)})
                with patch.object(screen, "glowing_cells", lambda _frame: frozenset(unlit)):
                    self.assertTrue(
                        task._buy(run, planner.Offer(0, blade.id, 3), piece), task.logged[-4:]
                    )
                self.assertEqual(self.spots(run.pieces), self.spots(game.run.pieces))

    def test_cells_seen_one_by_one_are_enough(self):
        """帕莱特－惊悚之梦 for (3,0) (4,0) (5,0) was picked up turned; turned
        back she lay right, but a head or a figure hid one of the three in
        every look, and she was not let go (live 2026-12-27)."""
        palette = next(one for one in all_items().values() if one.name == "帕莱特－惊悚之梦")
        wanted = cells_at(palette.id, (4, 0), 0)
        self.assertEqual(wanted, {(3, 0), (4, 0), (5, 0)})
        for ahead in range(4):
            with self.subTest(ahead=ahead):
                game = Game()
                task = self.task(game)
                run = task._start(task._choose_board(0))
                floor = [Piece(n, 20010, at=cell) for n, cell in enumerate(sorted(wanted), 1)]
                game.run.pieces, run.pieces = [*floor], (*floor,)
                game.ahead = ahead
                game.flicker = itertools.cycle([{(5, 0)}, {(3, 0)}, {(4, 0), (5, 0)}])
                game.offers[0] = SimpleNamespace(id=palette.id, price=3, sold=False, locked=False)
                piece = Piece(0, palette.id, at=(4, 0))
                with patch.object(screen, "glowing_cells", lambda _frame: wanted):
                    self.assertTrue(
                        task._buy(run, planner.Offer(0, palette.id, 3), piece), task.logged[-4:]
                    )
                self.assertEqual(self.spots(run.pieces), self.spots(game.run.pieces))

    def test_a_held_tile_may_hide_the_light_of_its_own_cells(self):
        """诅咒地块 over (4,2) (5,1) (5,2) (6,1): no light on (5,1) is seen, 4K
        clone 2026-12-26; turned any other way it is still not taken for it."""
        picture = cv2.imread(str(FIXTURES / "held_tile_cn.jpg"))
        task = self.task(Game())
        task.capture_frame = lambda: picture
        tile = next(one for one in all_items().values() if one.name == "诅咒地块")
        wanted, took = {(4, 2), (5, 1), (5, 2), (6, 1)}, []
        for x in range(SIZE):
            for y in range(SIZE):
                for turns in range(4):
                    cells = cells_at(tile.id, (x, y), turns)
                    if cells and (5, 2) in cells:
                        fits = []
                        piece = Piece(0, tile.id, at=(x, y), turns=turns)
                        if task._turned_right(piece, lambda: None, fits):
                            took.append(cells)
        self.assertEqual(set(took), {frozenset(wanted)})

    def test_red_clothes_are_no_red_cells(self):
        """海伦娜－顶尖偶像 over (1,3), 鲁－小红帽 on (5,3): 4K clone 2026-12-26."""
        picture = cv2.imread(str(FIXTURES / "held_beside_red_cloak_cn.jpg"))
        self.assertTrue(screen.lit_cells(picture)[1])
        task = self.task(Game())
        task.capture_frame = lambda: picture
        one = next(one for one in all_items().values() if one.name == "海伦娜－顶尖偶像")
        self.assertTrue(task._turned_right(Piece(0, one.id, at=(1, 3)), lambda: None, []))
        self.assertFalse(task._turned_right(Piece(0, one.id, at=(2, 3)), lambda: None, []))

    def test_a_cell_behind_another_units_head_may_show_no_light(self):
        """达非－机智恋人 over (3,0), a unit on (3,1): 4K clone 2026-12-26."""
        picture = cv2.imread(str(FIXTURES / "held_behind_a_head_cn.png"))
        self.assertEqual(screen.lit_cells(picture), (frozenset(), frozenset()))
        task = self.task(Game())
        task.capture_frame = lambda: picture
        one = next(one for one in all_items().values() if one.name == "达非－机智恋人")
        piece = Piece(0, one.id, at=(3, 0))
        heads = {(3, 0)}
        self.assertTrue(task._turned_right(piece, lambda: None, [], unseen=heads))
        beside = (frozenset({(4, 0)}), frozenset())
        with patch.object(screen, "lit_cells", lambda _frame: beside):
            self.assertFalse(task._turned_right(piece, lambda: None, [], unseen=heads))

    def test_light_that_runs_over_the_line_is_no_other_turn(self):
        """帕莱特－惊悚之梦 over (1,0) (2,0) (3,0): the green of (1,0) ran over
        into (1,1), and she was not let go (4K clone 2026-12-26)."""
        picture = cv2.imread(str(FIXTURES / "held_light_runs_over_cn.png"))
        self.assertEqual(screen.lit_cells(picture)[0], {(1, 0), (2, 0), (3, 0)})
        task = self.task(Game())
        one = next(one for one in all_items().values() if one.name == "帕莱特－惊悚之梦")
        piece = Piece(0, one.id, at=(2, 0))
        over = (frozenset({(1, 0), (1, 1), (2, 0), (3, 0)}), frozenset())
        for look in (screen.lit_cells(picture), over):
            with patch.object(screen, "lit_cells", lambda _frame, look=look: look):
                self.assertTrue(task._turned_right(piece, self.fail, []))

    def test_the_glow_of_a_tile_may_drown_part_of_the_light(self):
        """席比雅－沙漠之花 over (2,4)-(3,5), (3,5) the middle of a 攻击地块:
        4K clone 2026-12-26."""
        picture = cv2.imread(str(FIXTURES / "held_over_attack_tile_cn.png"))
        self.assertEqual(screen.lit_cells(picture)[0], {(2, 4), (2, 5), (3, 4)})
        task = self.task(Game())
        task.capture_frame = lambda: picture
        one = next(one for one in all_items().values() if one.name == "席比雅－沙漠之花")
        glow = screen.glowing_cells(picture)
        self.assertEqual(glow, {(3, 5)})
        self.assertTrue(task._turned_right(Piece(0, one.id, at=(2, 4)), self.fail, [], unseen=glow))
        for beside in ((1, 4), (3, 4), (2, 3)):
            piece = Piece(0, one.id, at=beside)
            self.assertFalse(task._turned_right(piece, lambda: None, [], unseen=glow))

    def test_no_wrong_turn_is_taken_for_the_right_one(self):
        """Every shape, with any of the cells hidden that a figure can hide,
        and the cells of the wrong turn green or red."""
        task, shapes = self.task(Game()), {}
        for one in all_items().values():
            if one.is_unit or one.is_tile:
                shapes.setdefault((one.is_tile, one.cells), one.id)
        task._wait = lambda check, _seconds: check()
        for (is_tile, _cells), item_id in shapes.items():
            for want in range(4):
                wanted = cells_at(item_id, (3, 3), want)
                for turn in range(4):
                    cells = cells_at(item_id, (3, 3), turn)
                    hides = {(3, 3), (3, 2)} | (
                        {(x, y - 1) for x, y in cells} if is_tile else set()
                    )
                    seen = cells - hides
                    for green, red in ((cells, set()), (seen, set()), (seen, cells - seen)):
                        look = (frozenset(green), frozenset(red))
                        piece = Piece(0, item_id, at=(3, 3), turns=want)
                        for heads in ((), {(2, 3), (4, 3)}, {(3, 1), (3, 4)}):
                            shown = tuple(frozenset(one - set(heads)) for one in look)
                            with patch.object(
                                screen, "lit_cells", lambda _frame, shown=shown: shown
                            ):
                                taken = task._turned_right(piece, lambda: None, [], unseen=heads)
                            # Behind the figures both ways can look the same,
                            # and what shows nothing at all is let go.
                            if any(shown) and not cells ^ wanted <= hides | set(heads):
                                self.assertFalse(taken, (item_id, want, turn, shown, heads))

    def test_the_planned_turn_is_kept_when_figures_hide_all_its_cells(self):
        """威格－炸弹狂 over (0,2) (1,2), 奥尔施塔因－青云道士 on (1,3): she was
        turned on and the game refused both drops (4K clone 2026-12-26)."""
        task, turned = self.task(Game()), []
        task._wait = lambda check, _seconds: check()
        one = next(one for one in all_items().values() if one.name == "威格－炸弹狂")
        piece = Piece(0, one.id, at=(0, 2))
        self.assertEqual(cells_at(one.id, (0, 2), 0), {(0, 2), (1, 2)})
        heads, dress = {(1, 2)}, frozenset({(1, 2)})
        for before in ((), dress):
            for green in ((), dress, {(0, 2)}):
                with patch.object(
                    screen, "lit_cells", lambda _f, g=green: (frozenset(g), frozenset())
                ):
                    self.assertTrue(
                        task._turned_right(piece, lambda: turned.append(1), [], (before, ()), heads)
                    )
        self.assertEqual(turned, [])
        # Seen turned the wrong way first: later on, nothing is not enough.
        looks = iter([frozenset({(0, 3)})] + [dress] * 20)
        with patch.object(screen, "lit_cells", lambda _f: (next(looks), frozenset())):
            self.assertFalse(task._turned_right(piece, lambda: None, [], (dress, ()), heads))

    def test_red_behind_the_figure_speaks_against_an_extra_turn(self):
        """拉德尔－孤独生还者 over (2,2) (3,2), 黎维塔 on (3,3): turned twice too
        often he was let go with (2,1) red (4K clone 2026-12-26)."""
        task = self.task(Game())
        task._wait = lambda check, _seconds: check()
        one = next(one for one in all_items().values() if one.name == "拉德尔－孤独生还者")
        piece, green, red = Piece(0, one.id, at=(2, 2)), {(2, 2)}, {(2, 1)}
        self.assertEqual(cells_at(one.id, (2, 2), 0), {(2, 2), (3, 2)})

        def taken(*looks):
            looks = iter(looks + ((green, red),) * 20)
            with patch.object(screen, "lit_cells", lambda _f: tuple(map(frozenset, next(looks)))):
                turns = []
                done = task._turned_right(
                    piece, lambda: turns.append(1), [], ((), {(3, 2)}), {(3, 2)}
                )
                return done, len(turns)

        # The planned turn: his own red clothes say nothing.
        self.assertEqual(taken((green, red)), (True, 0))
        self.assertEqual(taken((set(), {(2, 2), (3, 2)})), (True, 0))
        # Seen turned another way first.
        self.assertFalse(taken(({(2, 3), (2, 2)}, set()))[0])
        self.assertEqual(taken(({(2, 3), (2, 2)}, set()), ({(2, 2), (3, 2)}, set())), (True, 1))

    def test_what_fits_nowhere_goes_back_to_the_shop(self):
        game, task, run, done = self.bought(1, missed=set(range(1, 99)))
        self.assertFalse(done)
        self.assertEqual((run.coins, len(run.pieces), game.offers[0].sold), (25, 3, False))
        self.assertIn("soul_wager_drag_misfit", task.logged)

    def test_what_ends_beside_the_board_is_paid_but_not_counted(self):
        game, _task, run, done = self.bought(1, beside=1, missed=set(range(1, 99)))
        self.assertFalse(done)
        self.assertEqual((run.coins, len(run.pieces)), (game.run.coins, 3))
        self.assertEqual(run.coins, 22)

    def test_buying_stops_when_everything_ends_in_the_storage(self):
        """A player's run, 2027-01-01: stage 4, the first unit alone on the
        board, five units and four tiles bought into the storage."""
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        game.beside = 99
        # No light is seen under what is held, whatever the cause.
        with patch.object(task, "_turned_right", lambda *_a, **_k: False):
            done = task._shop(run, NAMES[0], STAGES[0])
        self.assertFalse(done)
        self.assertEqual(task._beside, module.BESIDE_MAX)
        self.assertIn("仓库", task._why)
        self.assertIn("soul_wager_beside_board", task.logged)
        self.assertEqual(task._no_redo_why, task._why)  # from 主页 again it would only buy more

    def test_one_piece_beside_the_board_stops_nothing(self):
        game, task, run, done = self.bought(1, beside=1, missed=set(range(1, 99)))
        self.assertEqual((done, task._beside), (False, 1))
        game.missed = set()
        game.offers[1] = SimpleNamespace(id=10036, price=3, sold=False, locked=False)
        board = Board(run.pieces)
        piece = next(
            piece
            for x in range(SIZE)
            for y in range(SIZE)
            if cells_at(10036, (x, y), 0)
            and board.allows(piece := Piece(0, 10036, at=(x, y), turns=0))
        )
        self.assertTrue(task._buy(run, planner.Offer(1, 10036, 3), piece))
        self.assertEqual(task._beside, 0)

    def test_a_piece_is_sold_off_the_board(self):
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        self.assertTrue(task._sell(run, run.pieces[2]))
        self.assertEqual((run.coins, len(run.pieces)), (25 + (item(10036).price + 1) // 2, 2))
        run_state.save(run)
        self.same_board(game)

    def test_a_piece_that_lands_beside_the_board_is_not_counted_on(self):
        """Not sold and gone from its cell (4K clone 2026-12-26, a lost run)."""
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        game.beside = 1
        self.assertFalse(task._sell(run, run.pieces[2]))
        self.assertEqual((run.coins, len(run.pieces)), (25, 2))
        run_state.save(run)
        self.same_board(game)

    def test_a_sale_is_not_believed_when_the_coins_cannot_be_read(self):
        for sold in (False, True):
            with self.subTest(sold=sold):
                game = Game()
                task = self.task(game)
                run = task._start(task._choose_board(0))
                drag = task._drag

                def unread(*args, sold=sold, game=game, drag=drag, **more):
                    if sold:
                        drag(*args, **more)
                    game.misread = ["-"] * 6

                task._drag = unread
                task._wait = lambda check, _seconds: check()
                task._piece_left_in_hand = lambda: False
                task._open_card = lambda _point, game=game: (
                    screen.Card(10036, 0, None) if len(game.run.pieces) == 3 else None
                )
                task._find_piece = lambda _run, _piece: (screen.grab_point((4, 3)), None)
                self.assertEqual(task._sell(run, run.pieces[2]), sold)
                self.assertEqual((run.coins, len(run.pieces)), (game.run.coins, 3 - sold))

    def test_a_piece_pressed_in_vain_twice_is_not_counted_on(self):
        game = Game()
        task = self.task(game)
        run = task._start(task._choose_board(0))
        gone = run.pieces[2]
        game.run.pieces.remove(gone)
        self.assertFalse(task._upgrade(run, gone))
        self.assertIn(gone, run.pieces)
        self.assertFalse(task._upgrade(run, gone))
        self.assertNotIn(gone, run.pieces)


class TurnedDragTest(unittest.TestCase):
    def interaction(self, posted):
        from src.interaction import BD2Interaction as interaction

        one = object.__new__(interaction.BD2Interaction)
        one._input_lock = threading.RLock()
        one.client_point = lambda x, y: (x, y)
        one.capture = SimpleNamespace(get_abs_cords=lambda x, y: (x, y))
        one.post = lambda message, _w=0, spot=None, hwnd=None: posted.append((message, spot))
        return one

    def test_right_clicks_come_at_the_end_with_the_piece_still_held(self):
        """Before the piece moves a right click switches 装备模式 (live 2026-12-25)."""
        from src.interaction import BD2Interaction as interaction

        posted = []
        one = self.interaction(posted)
        with (
            patch.object(interaction, "SetCursorPos", lambda *_: None),
            patch.object(interaction, "GetCursorPos", lambda: (0, 0)),
            patch.object(interaction.time, "sleep", lambda _s: None),
        ):
            one.post_swipe(10, 20, 50, 60, right_clicks=2)
        con = interaction.win32con
        down, up = con.WM_RBUTTONDOWN, con.WM_RBUTTONUP
        self.assertEqual([m for m, _ in posted[-5:]], [down, up, down, up, con.WM_LBUTTONUP])
        self.assertEqual({spot for _, spot in posted[-5:]}, {(50, 60)})

    def test_a_piece_not_wanted_there_is_slid_back_before_it_is_let_go(self):
        from src.interaction import BD2Interaction as interaction

        def stopped(_turn):
            raise KeyboardInterrupt

        for before_drop, end in (
            (lambda turn: turn() or True, (50, 60)),
            (lambda _turn: False, (10, 20)),
            (stopped, (10, 20)),
        ):
            posted = []
            one = self.interaction(posted)
            with (
                patch.object(interaction, "SetCursorPos", lambda *_: None),
                patch.object(interaction, "GetCursorPos", lambda: (0, 0)),
                patch.object(interaction.time, "sleep", lambda _s: None),
                contextlib.suppress(KeyboardInterrupt),
            ):
                one.post_swipe(10, 20, 50, 60, before_drop=before_drop)
            self.assertEqual(posted[-1], (interaction.win32con.WM_LBUTTONUP, end))


class LoginTest(unittest.TestCase):
    """Live 2026-12-26: 开始打 with the game closed opened it, failed on the
    title screen, and nothing began once the login was through."""

    def make(self, enabled=True, finished=False):
        task = object.__new__(SoulWagerTask)
        login = SimpleNamespace(_enabled=enabled, _finished=finished)
        found = {SoulWagerTask: task, AutoLoginTask: login}
        started = []
        task._executor = login.executor = SimpleNamespace(
            get_task_by_class=found.get,
            enqueue_onetime_task=lambda one: started.append(one) or True,
        )
        task.name, task._why, task.shown = module.LABEL, "", {}
        task.config = {}
        task._take_missions = lambda: ""
        task.info_set = task.shown.__setitem__
        task.log_info = task.log_warning = task.log_completion = lambda *_args, **_more: None
        task._open_lobby = lambda: task._note_why("不在主页，也没能回到主页")
        return task, login, started

    def test_it_waits_for_the_login_and_is_started_by_it(self):
        task, login, started = self.make()
        self.assertTrue(task.run())
        self.assertIn("等自动登录", task.shown["状态"])
        AutoLoginTask._release_login_gated_batch(login)
        self.assertEqual(started, [task])
        self.assertTrue(task._enabled)
        AutoLoginTask._release_login_gated_batch(login)
        self.assertEqual(len(started), 1)

    def test_without_a_login_under_way_it_fails_and_the_page_says_why(self):
        for state in ({"enabled": False}, {"finished": True}):
            with self.subTest(**state):
                task, login, started = self.make(**state)
                self.assertFalse(task.run())
                self.assertIn("不在主页", task.shown["魂之盘结果"])
                AutoLoginTask._release_login_gated_batch(login)
                self.assertEqual(started, [])

    def test_it_waits_only_so_often_and_not_after_a_stop(self):
        task, login, started = self.make()
        for _ in range(module.LOGIN_WAITS_MAX):
            self.assertTrue(task.run())
        self.assertFalse(task.run())
        self.assertIn("又回到标题画面", task.shown["魂之盘结果"])
        task.cancel_resume()
        self.assertTrue(task.run())
        task.cancel_resume()  # 停止 while it waits
        AutoLoginTask._release_login_gated_batch(login)
        self.assertEqual(started, [])

    def test_the_result_says_when_nothing_was_left_to_clear(self):
        task, _login, _started = self.make()
        task._open_lobby = task._go_home = lambda: True
        for done, names, said in (
            (True, [], "之前都通关了"),
            (True, ["癫狂神殿"], "癫狂神殿"),
            (False, [], "没有"),
        ):
            task._play_boards = lambda cleared, done=done, names=names: (
                cleared.extend(names) or done
            )
            self.assertEqual(task.run(), done)
            self.assertEqual(task.shown["魂之盘结果"], f"这次通关：{said}")

    def test_the_shop_is_only_gone_to_when_switched_on(self):
        task, _login, _started = self.make()
        task._open_lobby = task._go_home = lambda: True
        task._play_boards = lambda cleared: True
        task._exchange = lambda: "换了金币×10"
        self.assertTrue(task.run())
        self.assertEqual(task.shown["魂之盘结果"], "这次通关：之前都通关了")
        task.config[module.SHOP_KEY] = True
        self.assertTrue(task.run())
        self.assertEqual(task.shown["魂之盘结果"], "这次通关：之前都通关了；换了金币×10")


class RunFileTest(unittest.TestCase):
    def test_a_broken_file_is_no_run(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "run.json"
            with patch.object(run_state, "RUN_FILE", file):
                self.assertIsNone(run_state.load())
                file.write_text('{"board": 1', encoding="utf-8")
                self.assertIsNone(run_state.load())
                run_state.save(run_state.Run(2, stage=3, coins=7, capped=frozenset({10036})))
                self.assertEqual(run_state.load(), run_state.Run(2, 3, 7))  # the cap is asked again
                run_state.forget()
                run_state.forget()

    def test_only_the_last_fights_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "fights.json"
            with patch.object(run_state, "FIGHTS_FILE", file):
                for tries in range(run_state.FIGHTS_KEPT + 5):
                    run_state.note_fight(run_state.Run(1), True, tries)
                kept = run_state.json.loads(file.read_text("utf-8"))
        self.assertEqual((len(kept), kept[0]["tries"]), (run_state.FIGHTS_KEPT, 5))


class BoardsClearedTest(unittest.TestCase):
    def test_what_the_game_showed_is_kept_for_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "boards.json"
            with patch.object(run_state, "BOARDS_FILE", file):
                self.assertEqual({}, run_state.boards_cleared())
                run_state.note_board(3, False)
                run_state.note_board(1, True)
                run_state.note_board(3, True)
                self.assertEqual({1: True, 3: True}, run_state.boards_cleared())
                self.assertLess(file.stat().st_size, 200)

    def test_every_board_looked_at_is_kept_when_all_are_cleared(self):
        names = ("一", "二", "三", "四", "五")
        shown = ["五"]
        task = object.__new__(SoulWagerTask)
        task._lobby = lambda: screen.Lobby(names, shown[0], 1, 5, 5, True, False, cleared=True)
        task._wait = lambda ready, _seconds: ready()
        task._click_reference = lambda _x, y, **_: shown.__setitem__(
            0, names[round((y - screen.FIRST_ROW_Y) / screen.ROW_PITCH)]
        )
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(run_state, "BOARDS_FILE", Path(folder) / "boards.json"):
                self.assertFalse(task._next_board().to_play)
                self.assertEqual(dict.fromkeys(range(1, 6), True), run_state.boards_cleared())


if __name__ == "__main__":
    unittest.main()
