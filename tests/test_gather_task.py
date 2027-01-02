"""自动采集 (Leo 2026-12-30): the sites off real pictures, and whole rounds in
a small stand-in 领地 that walks and gathers as measured on the 2K clone."""

import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import GatherTask as task_file
from src.tasks.gather import scene

PICTURES = Path(__file__).parent / "fixtures" / "gather"


def picture(name):
    return cv2.imread(str(PICTURES / f"{name}.jpg"))


class SceneTest(unittest.TestCase):
    def test_ground_and_back(self):
        for point in ((300, 200), (960, 557), (1700, 900)):
            again = scene.screen(*scene.ground(*point))
            self.assertAlmostEqual(point[0], again[0], places=3)
            self.assertAlmostEqual(point[1], again[1], places=3)

    def test_boards_on_real_pictures(self):
        # (picture, quarry board, forest board) (middle of the cut picture), 1920x1080.
        for name, quarry, forest in (
            ("quarry_tw", (1130, 377), None),
            ("forest_tw", (645, 699), (1192, 411)),
            ("quarry_cn", (1415, 560), None),
        ):
            frame = picture(name)
            for site, at in ((scene.QUARRY, quarry), (scene.FOREST, forest)):
                if at is None:
                    continue
                board = scene.find_board(frame, site)
                self.assertIsNotNone(board, (name, site))
                self.assertLess(abs(board.screen[0] - at[0]) + abs(board.screen[1] - at[1]), 24, (name, site, board))

    def test_turned_sites_on_real_pictures(self):
        # 旋转 in 装饰: the mirror picture; the board is a drawing of its own.
        for name, site, at, bare in (
            ("quarry_turned", scene.QUARRY, (394, 227), {3, 11}),
            ("forest_turned", scene.FOREST, (1009, 376), set()),
        ):
            frame = picture(name)
            boards = scene.find_boards(frame, site)
            self.assertEqual([True], [board.mirrored for board in boards], name)
            self.assertLess(abs(boards[0].screen[0] - at[0]) + abs(boards[0].screen[1] - at[1]), 12, name)
            places = range(len(scene.PLACES[site]))
            self.assertEqual(bare, {n for n in places if scene.surely_empty(frame, boards[0], n)}, name)
            self.assertEqual(set(), {n for n in places if scene.still_growing(frame, boards[0], n)}, name)

    def test_how_far_a_step_led(self):
        # The same ground seen from 300 px further right, a little lower down.
        before = picture("quarry_tw")
        height, width = before.shape[:2]
        after = cv2.warpAffine(before, np.float32([[1, 0, -300], [0, 1, 0]]), (width, height))
        way = scene.moved(scene.step_picture(before), scene.step_picture(after), (350, 0))
        self.assertIsNotNone(way)
        self.assertLess(abs(way[0] - 300) + abs(way[1]), 25, way)
        self.assertIsNone(scene.moved(scene.step_picture(before), np.zeros((270, 480), np.uint8), (350, 0)))

    def test_two_boards_of_a_kind_in_one_picture(self):
        frame = picture("quarry_tw")
        first = scene.find_board(frame, scene.QUARRY)
        x, y = first.screen
        high, wide = scene._board_picture(scene.QUARRY).shape[:2]
        cut = frame[y - high // 2 : y + high // 2, x - wide // 2 : x + wide // 2].copy()
        for at in ((400, y), (x, 800)):
            two = frame.copy()
            two[at[1] - high // 2 : at[1] + high // 2, at[0] - wide // 2 : at[0] + wide // 2] = cut
            boards = scene.find_boards(two, scene.QUARRY)
            self.assertEqual(2, len(boards), at)
            for board, want in zip(sorted(boards, key=lambda b: b.screen), sorted([first.screen, at])):
                self.assertLess(abs(board.screen[0] - want[0]) + abs(board.screen[1] - want[1]), 16, at)

    def test_sites_built_close_together(self):
        """YES-BD2 #225 (two of each side by side): another site's fence ran
        through the 伐木场's board and it read 0.47, never seen."""
        frame = picture("dense_cn")
        for site, at in ((scene.QUARRY, (1622, 586)), (scene.FOREST, (264, 688))):
            boards = scene.find_boards(frame, site)
            # (The second 伐木场's board at the bottom lies under the buttons.)
            self.assertEqual(1, len(boards), (site, boards))
            self.assertLess(abs(boards[0].screen[0] - at[0]) + abs(boards[0].screen[1] - at[1]), 24, boards)

    def test_a_board_half_hidden(self):
        """The pet stands beside the 采石场's board: the sign alone tells it,
        and the 伐木场 behind it stays the only one."""
        frame = picture("quarry_cat_tw")
        board = scene.find_board(frame, scene.QUARRY)
        self.assertIsNotNone(board)
        self.assertLess(abs(board.screen[0] - 1096) + abs(board.screen[1] - 688), 60, board)
        forests = scene.find_boards(frame, scene.FOREST)
        self.assertEqual(1, len(forests), forests)
        self.assertLess(abs(forests[0].screen[0] - 1601) + abs(forests[0].screen[1] - 395), 24, forests)

    def test_the_sign_says_which_site(self):
        for name in ("quarry_tw", "quarry_cn", "forest_tw", "no_site", "dense_cn"):
            small = cv2.resize(picture(name), (960, 540), interpolation=cv2.INTER_AREA)
            found = {site: [sign[1:] for sign in scene._signs(small, site)] for site in scene.SITES}
            self.assertFalse(set(found[scene.QUARRY]) & set(found[scene.FOREST]), (name, found))
            if name == "no_site":
                self.assertEqual([[], []], list(found.values()))

    def test_no_board_where_there_is_none(self):
        frame = picture("no_site")
        for site in scene.SITES:
            self.assertIsNone(scene.find_board(frame, site), site)

    def test_empty_places_of_the_quarry(self):
        frame = picture("quarry_tw")
        board = scene.find_board(frame, scene.QUARRY)
        empty = {n for n in range(12) if scene.surely_empty(frame, board, n)}
        self.assertFalse(empty & {1, 2, 8}, empty)  # iron, stone, iron stand there
        self.assertTrue({4, 5, 6} <= empty, empty)

    def test_small_trees_are_told_from_full_ones(self):
        frame = picture("small_trees")
        board = scene.find_board(frame, scene.FOREST)
        growing = {n for n in range(9) if scene.still_growing(frame, board, n)}
        self.assertTrue({2, 5} <= growing, growing)
        self.assertFalse({0, 6, 7, 8} & growing, growing)

    def test_what_it_gathered_as_words_and_back(self):
        gathered = {"铁矿石": 42, "坚硬木材": 3}
        self.assertEqual(gathered, task_file.read_items(task_file.items_text(gathered)))
        self.assertEqual({}, task_file.read_items(""))

    def test_the_menu_is_seen(self):
        self.assertTrue(scene.menu_open(picture("menu_tw")))
        for name in ("quarry_tw", "quarry_cn", "forest_tw", "no_site"):
            self.assertFalse(scene.menu_open(picture(name)), name)

    def test_gain_lines_in_both_scripts(self):
        self.assertEqual(("铁矿石", 2), scene.gain("铁矿石×2"))
        self.assertEqual(("石头", 4), scene.gain("石头x4"))
        self.assertEqual(("坚硬木材", 1), scene.gain("坚硬木材×1"))
        self.assertEqual(("坚硬木材", 1), scene.gain("坚硬木材 x1"))
        self.assertEqual(("普通木材", 3), scene.gain("普通木材×3"))
        self.assertEqual(("树枝", 2), scene.gain("Wooden Branch x2"))
        for text in ("获得采矿经验值", "33秒", "领地", "累计资源", ""):
            self.assertIsNone(scene.gain(text), text)


class Field(task_file.GatherTask):
    """The game, played by numbers."""

    ORIGIN = {scene.QUARRY: (-451, -316), scene.FOREST: (93, -630)}

    def __init__(self, origin=None, start=(0, 0), language=0, second=None, turned=()):
        self.name = task_file.LABEL
        self.config = {
            task_file.STOP_KEY: task_file.STOP_ONCE, task_file.HOURS_KEY: 1,
            task_file.MINE_KEY: True, task_file.CHOP_KEY: True,
            task_file.HOME_KEY: False, task_file.NOTIFY_KEY: False,
        }
        self.info = {}
        self.now = 0.0
        self.origin = dict(self.ORIGIN if origin is None else origin)
        self.me = start
        self.facing = "s"
        self.takes_neighbours = False  # what is nearest, not what is in front
        self.language = language
        self.second = dict(second or {})  # the other one of a kind
        self.turned = set(turned)  # keys of ``full`` that are the mirror picture
        self.land = None  # half its width and height: a tilted square
        self.full = {site: set(range(9)) for site in scene.SITES if site in self.origin}
        self.full.update({(site, 1): set(range(9)) for site in self.second})
        self.toasts = []  # (from, to, line)
        self.window = False
        self.window_after = None
        self.small = set()  # trees that have not grown up
        self.menu = 0  # pages of the U menu open; 9: something that stays
        self.menu_after = None
        self.page = False  # another page over the 领地
        self.page_after = None
        self.entered = 0
        self.dead = False  # presses bring nothing
        self.hidden_by_trees = False  # no place of the 采石场 ever looks bare
        self.smoke = set()  # (site, place): smoke drifts over it now and then
        self.behind_a_tree = False  # the board of the 伐木场 shows only now and then
        self.lines_hide = False  # what lies under 「堅硬的木材×1」 reads as bare
        self.presses = Counter()
        self.walls = []
        self.solid = 0  # an ore keeps her this far from its middle
        self.logs = []
        self._reset()

    info_set = lambda self, key, value: self.info.__setitem__(key, value)
    log_info = log_warning = log_completion = lambda self, text, *a: self.logs.append(text)
    notification = lambda self, *a, **k: None
    _save_flow_diagnostic = lambda self, name: None
    capture_frame = lambda self: SimpleNamespace(shape=(1080, 1920, 3), game=self)

    def sleep(self, seconds):
        self.now += seconds

    def in_territory(self, frame):
        return not self.page

    def enter(self):
        if self.page:
            self.page, self.me = False, (0, 0)
            self._lose_place()
            self.entered += 1
        return True

    def hold_keys(self, steps, after_sleep=0.0):
        self.now += max(s.seconds for s in steps) + after_sleep
        if self.window or self.menu or self.page:
            return True
        self.facing = max(steps, key=lambda step: step.seconds).key
        dx, dy = task_file.walked(steps)
        to = (self.me[0] + dx * 0.9, self.me[1] + dy * 1.1)
        if self.land:
            to = self.on_the_land(to, up_and_down=bool(dy))
        while self.solid and self.runs_into_an_ore(to):  # up to it, no further
            to = tuple((a + b) / 2 for a, b in zip(self.me, to)) if scene.distance(to[0] - self.me[0], to[1] - self.me[1]) > 5 else self.me
        if not any(x0 < to[0] < x1 and y0 < to[1] < y1 for x0, y0, x1, y1 in self.walls):
            self.me = to
        return True

    def runs_into_an_ore(self, to):
        for key, (x, y) in self.places(scene.QUARRY):
            for n, (dx, dy) in enumerate(scene.places(scene.Board(scene.QUARRY, x, y, (0, 0), 1.0, key in self.turned))):
                near = scene.distance(dx + x - to[0], dy + y - to[1])
                if n in self.full[key] and near < self.solid and near < scene.distance(dx + x - self.me[0], dy + y - self.me[1]):
                    return True
        return False

    def on_the_land(self, to, up_and_down):
        """At the edge she slides along it, towards the corner in her way."""
        for _slide in range(40):
            if abs(to[0]) / self.land[0] + abs(to[1]) / self.land[1] <= 1:
                return to
            to = (to[0] * 0.95, to[1]) if up_and_down else (to[0], to[1] * 0.9)
        return self.me

    def places(self, site):
        """(its key in ``full``, where its board is) for each one of that kind."""
        return [(key, at[site]) for key, at in ((site, self.origin), ((site, 1), self.second)) if site in at]

    def board(self, key, origin):
        site = key if isinstance(key, str) else key[0]
        x, y = origin[0] - self.me[0], origin[1] - self.me[1]
        return scene.Board(site, x, y, scene.screen(x, y), 0.9, key in self.turned)

    def stands(self, board, n):
        at = self.me[0] + board.x, self.me[1] + board.y
        key = min(self.places(board.site), key=lambda item: scene.distance(item[1][0] - at[0], item[1][1] - at[1]))[0]
        return n in self.full[key]

    def _send_game_key(self, code, seconds):
        self.presses[chr(code)] += 1
        site = {"3": scene.QUARRY, "2": scene.FOREST}[chr(code)]
        if self.window or self.menu or self.page or self.dead or site not in self.origin:
            return True
        pressed = sum(self.presses.values())
        if pressed == self.menu_after:
            self.menu = 1
        if pressed == self.page_after:
            self.page = True
        near = [
            (self.ahead(site, ox + x - self.me[0], oy + y - task_file.STAND_UP - self.me[1]), n, str(key), key)
            for key, (ox, oy) in self.places(site)
            for n, (x, y) in enumerate(scene.places(self.board(key, (ox, oy))))
            if n in self.full[key]
        ]
        if near and min(near)[0] < 999:
            self.full[min(near)[3]].discard(min(near)[1])
            line = ("铁矿石×2", "树枝×3")[site == scene.FOREST]
            self.toasts.append((self.now + 3, self.now + 5.5, line))
            if self.window_after is not None and sum(self.presses.values()) >= self.window_after:
                self.window, self.window_after = True, None
        return True

    def ahead(self, site, dx, dy):
        """How far in front it stands; a press takes nothing behind or beside her
        (now and then it does)."""
        if self.takes_neighbours:
            far = scene.distance(dx, dy + task_file.STAND_UP)
            return far if far <= 145 else 999
        dy /= scene.DEPTH
        front, side = {"a": (-dx, dy), "d": (dx, dy), "w": (-dy, dx), "s": (dy, dx)}[self.facing]
        return front if 0 < front <= {scene.QUARRY: 165, scene.FOREST: 125}[site] and abs(side) <= 85 else 999

    def _reference_boxes(self, frame, roi, name):
        if name == "升级提示":
            return [SimpleNamespace(name="点击画面关闭")] if self.window else []
        return [SimpleNamespace(name=line) for start, end, line in self.toasts if start <= self.now < end]

    def _click_reference(self, x, y, after_sleep=0.0):
        self.window = False
        if (x, y) == task_file.MENU_AWAY:
            self.menu -= self.menu < 9

    def find_boards(self, frame, site):
        boards = [] if self.page else [self.board(*place) for place in self.places(site)]
        if site == scene.FOREST and self.behind_a_tree and self.now % 5 < 2.5:
            return []
        return [board for board in boards if 60 < board.screen[0] < 1860 and 40 < board.screen[1] < 1040]

    @staticmethod
    def moved(before, after, guess):
        """The ground tells, unless another page lies over it."""
        if before[1] or after[1]:
            return None
        return after[0][0] - before[0][0], after[0][1] - before[0][1]

    def bare(self, frame, board, n):
        hidden = self.lines_hide and self.now - self._counted_at < 3 and scene.under_gain_lines(board, n)
        smoke = (board.site, n) in self.smoke and self.now % 11 < 1.5 and board.site == scene.QUARRY
        if board.site == scene.QUARRY and self.hidden_by_trees:
            return False
        return hidden or smoke or not self.stands(board, n)

    def growing(self, frame, board, n):
        reckoned = board.score == 1.0  # beside the tree: it may look like any other
        smoke = (board.site, n) in self.smoke and self.now % 11 < 1.5
        return board.site == scene.FOREST and (n in self.small or reckoned or smoke)

    def play(self):
        with mock.patch.object(task_file, "monotonic", lambda: self.now), mock.patch.object(
            scene, "find_boards", self.find_boards
        ), mock.patch.object(scene, "surely_empty", self.bare), mock.patch.object(scene, "in_sight", lambda board, n: True), mock.patch.object(
            scene, "still_growing", self.growing
        ), mock.patch.object(
            scene, "step_picture", lambda frame: (self.me, self.page)
        ), mock.patch.object(scene, "moved", self.moved), mock.patch.object(
            scene, "menu_open", lambda frame: 0 < self.menu < 9
        ), mock.patch(
            "src.tasks.problem_report.keep_skip_frame"
        ):
            return self.run()


class RoundTest(unittest.TestCase):
    def test_the_gain_lines_hide_no_tree(self):
        # 2K clone 12-30: 「堅硬的木材×1」 lay over a full tree, it was left standing.
        frame = picture("gain_lines_over_tree")
        board = scene.find_board(frame, scene.FOREST)
        self.assertEqual("full", scene.tree_size(frame, board, 1))
        self.assertTrue(scene.under_gain_lines(board, 1))
        self.assertFalse(scene.under_gain_lines(board, 5))
        for start in ((0, 0), (-900, 300), (900, -700)):
            game = Field(start=start)
            game.lines_hide = True
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(18, game.done, start)

    def test_one_round_takes_all_eighteen(self):
        game = Field()
        self.assertTrue(game.play())
        self.assertEqual([set(), set()], list(game.full.values()))
        self.assertEqual(18, game.done, game.logs)
        self.assertEqual({"铁矿石": 18, "树枝": 27}, dict(game.gathered))

    def test_another_layout_and_other_starts(self):
        layouts = (
            {scene.QUARRY: (1400, 500), scene.FOREST: (-900, 700)},
            {scene.QUARRY: (300, -1200), scene.FOREST: (1500, -300)},
        )
        for origin in layouts:
            for start in ((0, 0), (-600, 300), (500, -500)):
                game = Field(origin, start)
                self.assertTrue(game.play(), (origin, start, game.logs))
                self.assertEqual(18, game.done, (origin, start))

    def test_a_land_twice_as_wide(self):
        # Neither site in sight at first (Leo 2026-12-31), both in the far corner.
        game = Field({scene.QUARRY: (3300, 0), scene.FOREST: (2300, 500)}, start=(-3300, 0))
        game.land = (3850, 2270)
        self.assertTrue(game.play(), game.logs)
        self.assertEqual(18, game.done, game.logs)

    def test_houses_in_the_way_of_the_first_look(self):
        # Every way tried once was shut by a house or the edge: from elsewhere it is open.
        game = Field({scene.QUARRY: (1104, 68), scene.FOREST: (723, 588)}, start=(-142, -342))
        game.land = (1750, 1030)
        game.walls = [(-304, -56, -64, 64), (-173, 0, 67, 120), (-312, 330, -72, 450)]
        self.assertTrue(game.play(), game.logs)
        self.assertEqual(18, game.done, game.logs)

    def test_smoke_over_an_ore_does_not_leave_it_standing(self):
        # 2K clone 12-30: the chimney's smoke lay over ore 8 in 3 looks of 60.
        for start in ((0, 0), (-600, 300), (900, -700)):
            game = Field(start=start)
            game.smoke = {(scene.QUARRY, 1), (scene.QUARRY, 7), (scene.QUARRY, 11)}
            game.full[scene.QUARRY] = {0, 1, 3, 4, 5, 7, 8, 9, 11}
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(18, game.done, (start, game.logs))
        # Over the foot of a full tree it makes a small one of it.
        for start in ((0, 0), (-600, 300), (900, -700)):
            game = Field(start=start)
            game.smoke = {(scene.FOREST, n) for n in (2, 5, 7)}
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(18, game.done, (start, game.logs))

    def test_what_was_taken_is_not_pressed_at_again(self):
        # 2K clone 12-30: full trees in front of the quarry, eight presses in vain in a row.
        game = Field()
        game.hidden_by_trees = True
        self.assertTrue(game.play(), game.logs)
        self.assertEqual(18, game.done)
        self.assertLessEqual(game.presses["3"], 30)  # 40 before

    def test_a_tree_that_looked_full_behind_another_is_left_to_grow(self):
        # 2K clone 12-31, English: eight looks "full", then "middle" to the end.
        game = Field()
        game._signs[4].update(looks=20, sized=20, growing=9, growing_now=9)
        self.assertNotIn(4, game._still_standing(scene.FOREST))
        game._signs[4].update(growing_now=-8)  # smoke for one look
        self.assertIn(4, game._still_standing(scene.FOREST))

    def test_a_press_that_took_the_neighbour(self):
        # 2K clone 12-31: aimed at the ore in front, took the one behind it.
        for start in ((0, 0), (-600, 300), (900, -700), (-900, 300)):
            for site in scene.SITES:
                game = Field(start=start)
                game.takes_neighbours = True
                game.full[site] = {0, 2, 3, 4, 6, 7, 8}
                self.assertTrue(game.play(), game.logs)
                self.assertEqual(16, game.done, (start, site, game.logs))

    def test_full_trees_are_felled_while_the_board_is_hidden(self):
        # 2K clone 12-30: a full tree beside its reckoned place was taken for a small one.
        for start in ((0, 0), (900, -700)):
            game = Field(start=start)
            game.behind_a_tree = True
            game.small = {4}
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(17, game.done, (start, game.logs))

    def test_two_of_each(self):
        # The game's build list: 采石场 1/2, 伐木场 1/2.
        for second in (
            {scene.QUARRY: (1500, 300)},
            {scene.FOREST: (-1700, 200), scene.QUARRY: (700, 900)},
            {scene.QUARRY: (-451, 900)},
        ):
            game = Field(second=second)
            self.assertTrue(game.play(), game.logs)
            self.assertEqual({0}, {len(left) for left in game.full.values()}, (second, game.full, game.logs))
            self.assertEqual(18 + 9 * len(second), game.done)

    def test_turned_sites(self):
        # 旋转 in 装饰 (2K clone 2026-12-30): the mirror picture of the site.
        for turned in ({scene.QUARRY}, {scene.FOREST}, {scene.QUARRY, scene.FOREST}, {(scene.QUARRY, 1)}):
            game = Field(second={scene.QUARRY: (1500, 300)}, turned=turned)
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(27, game.done, (turned, game.logs))

    def test_a_site_in_the_far_corner(self):
        # The land measured on the 2K clone: 3,500 wide, 2,060 high.
        for start, quarry, forest in (((1500, 0), (-650, 0), (700, 300)), ((0, 800), (500, -200), (-700, 200))):
            game = Field({scene.QUARRY: quarry, scene.FOREST: forest}, start)
            game.land = (1750, 1030)
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(18, game.done, (start, game.now, game.logs))

    def test_the_second_is_looked_for_once(self):
        game = Field()
        self.assertTrue(game.play())
        first = game.now
        game.full = {site: set(range(9)) for site in scene.SITES}
        self.assertTrue(game.play())
        self.assertLess(game.now - first, first)
        self.assertEqual(18, game.done)

    def test_a_site_not_where_the_map_has_it(self):
        # She was held up on the way: the map puts a second one where none is.
        game = Field()
        looked = game._second_sites

        def second_sites(sites):
            looked(sites)
            game._boards[task_file.Slot(scene.QUARRY, 1)] = (2500, 900)
            game._boards_doubt[task_file.Slot(scene.QUARRY, 1)] = 90
            game._turned[task_file.Slot(scene.QUARRY, 1)] = False
            for left in game.full.values():
                left.update(range(9))

        game._second_sites = second_sites
        game.config[task_file.STOP_KEY] = task_file.STOP_HOURS
        with mock.patch.object(task_file, "REFILL_SECONDS", 1700):
            self.assertTrue(game.play(), game.logs)
        self.assertEqual({0, 9}, {len(left) for left in game.full.values()} | {0, 9})
        self.assertGreaterEqual(game.done, 36, game.logs)
        self.assertFalse(game._blocked)

    def test_lost_on_the_way_it_enters_anew(self):
        game = Field(origin={scene.QUARRY: (-451, -316)})
        game.config.update({task_file.CHOP_KEY: False, task_file.STOP_KEY: task_file.STOP_HOURS})
        waited = game._wait_for_refill

        def wait(round_at):
            if game.rounds == 1:
                game.me = (9000, 9000)
                game.full[scene.QUARRY] = set(range(9))
            return waited(round_at)

        def anew():
            game.me = (0, 0)
            game.entered += 1
            game._lose_place()
            return True

        game._wait_for_refill, game._enter_anew = wait, anew
        self.assertTrue(game.play(), game.logs)
        self.assertEqual((1, 18), (game.entered, game.done), game.logs)

    def test_level_up_window_loses_nothing(self):
        game = Field()
        game.window_after = 5
        self.assertTrue(game.play())
        self.assertEqual(18, game.done, game.logs)

    def test_a_house_in_the_way_is_walked_around(self):
        game = Field()
        game.walls = [(-400, -260, -200, -120)]
        self.assertTrue(game.play())
        self.assertGreaterEqual(game.done, 17, game.logs)

    def test_the_ore_itself_holds_her_off(self):
        """She stands beside it already: no walk around it, she turns and presses."""
        for solid, start in ((100, (-900, -700)), (120, (0, 0)), (120, (-900, -700))):
            with self.subTest(solid=solid, start=start):
                game = Field(start=start)
                game.solid = solid
                self.assertTrue(game.play())
                self.assertGreaterEqual(game.done, 17, game.logs)
                self.assertLess(game.now, 480)

    def test_small_trees_are_left_to_grow(self):
        for wait, left in ((True, {0, 3, 7}), (False, set())):
            game = Field()
            game.config[task_file.GROW_KEY] = wait
            game.small = {0, 3, 7}
            self.assertTrue(game.play(), game.logs)
            self.assertEqual(left, game.full[scene.FOREST])
            self.assertEqual(18 - len(left), game.done, game.logs)

    def test_only_small_trees_is_no_failure(self):
        game = Field(origin={scene.FOREST: (93, -630)})
        game.config[task_file.MINE_KEY] = False
        game.small = set(range(9))
        self.assertTrue(game.play(), game.logs)
        self.assertEqual((0, 0), (game.done, sum(game.presses.values())))

    def test_the_settings_count_at_once(self):
        # Leo 2026-12-23 「能不能直接生效」: switched to 只采一轮 while it waits.
        game = Field()
        game.config[task_file.STOP_KEY] = task_file.STOP_NEVER
        slept = game.sleep

        def sleep(seconds):
            slept(seconds)
            if game.info.get("下一轮"):
                game.config[task_file.STOP_KEY] = task_file.STOP_ONCE

        game.sleep = sleep
        self.assertTrue(game.play())
        self.assertEqual(1, game.rounds)

    def test_only_what_is_ticked(self):
        game = Field()
        game.config[task_file.CHOP_KEY] = False
        self.assertTrue(game.play())
        self.assertEqual(0, game.presses["2"])
        self.assertEqual(9, len(game.full[scene.FOREST]))

    def test_no_site_tells_the_player(self):
        game = Field(origin={})
        self.assertFalse(game.play())
        self.assertIn("盖好采石场和伐木场", game._why)
        self.assertEqual(0, sum(game.presses.values()))

    def test_one_site_missing_goes_on_with_the_other(self):
        game = Field(origin={scene.FOREST: (93, -630)})
        self.assertTrue(game.play())
        self.assertEqual(9, game.done)
        self.assertTrue(any("没找到采石场" in line for line in game.logs))

    def test_hours_end_the_run_between_rounds(self):
        game = Field()
        game.config[task_file.STOP_KEY] = task_file.STOP_HOURS
        self.assertTrue(game.play())
        self.assertGreaterEqual(game.now, 3600)
        self.assertLess(game.now, 3700)
        self.assertGreaterEqual(game.rounds, 4)

    def test_the_amount_read_most_often_counts(self):
        # 2K clone, last live round: ×1 read ×3 while the line slid in.
        first = Counter({("坚硬木材", 3): 1, ("树枝", 2): 1})
        after = Counter({("坚硬木材", 1): 1, ("普通木材", 3): 1, ("树枝", 2): 1})
        self.assertEqual(after, task_file.steady_lines([first, after, after]))
        self.assertEqual(after, task_file.steady_lines([first, after]))
        self.assertEqual(first, task_file.steady_lines([first, Counter(), Counter()]))

    def test_a_fading_line_read_again_is_not_new(self):
        # 2K clone, 1448 s into the one-hour run: copper + stone counted, one
        # picture without the copper, then both again.
        task = SimpleNamespace(gathered=Counter(), now=100.0)
        both = Counter({("铜矿石", 2): 1, ("石头", 2): 1})
        reads = iter([Counter(), both, both, both, Counter({("石头", 2): 1}), Counter({("石头", 7): 1}), both] + [Counter()] * 60)
        task._counted, task._counted_at = Counter(), float("-inf")
        task._gain_lines = lambda: next(reads)
        task._still_shown = lambda: task_file.GatherTask._still_shown(task)
        task._not_counted = lambda lines: task_file.GatherTask._not_counted(task, lines)
        task._press = lambda key: True
        task._close_level_up = task._close_menu = lambda: False
        task.sleep = lambda seconds: setattr(task, "now", task.now + seconds + 0.15)
        task._count = lambda new: task.gathered.update({name: number * n for (name, number), n in new.items()})
        with mock.patch.object(task_file, "monotonic", lambda: task.now):
            self.assertTrue(task_file.GatherTask._hit(task, scene.QUARRY))
            self.assertFalse(task_file.GatherTask._hit(task, scene.QUARRY))
        self.assertEqual({"铜矿石": 2, "石头": 2}, dict(task.gathered))

    def test_the_open_menu_is_closed_first(self):
        # 2K clone 2026-12-30: 325 s of keys that did not walk, then 采完了, 0 个.
        game = Field()
        game.menu = 2
        self.assertTrue(game.play())
        self.assertEqual((0, 18), (game.menu, game.done))

    def test_the_menu_opens_in_the_middle(self):
        game = Field()
        game.menu_after = 5
        self.assertTrue(game.play())
        self.assertEqual((0, 18), (game.menu, game.done))

    def test_another_page_opens_in_the_middle(self):
        game = Field()
        game.page_after = 5
        self.assertTrue(game.play())
        self.assertEqual((1, 18), (game.entered, game.done))

    def test_a_round_that_brings_nothing_is_a_failure(self):
        game = Field()
        game.dead = True
        self.assertFalse(game.play())
        self.assertEqual(0, game.done)
        self.assertIn("一个都没采到", game._why)
        self.assertFalse(any("采完了" in line for line in game.logs))

    def test_a_bare_site_is_no_failure(self):
        game = Field()
        game.full = {site: set() for site in game.full}
        self.assertTrue(game.play())
        self.assertEqual(0, game.done)

    def test_nothing_walks_and_it_says_so(self):
        game = Field()
        game.menu = 9
        self.assertFalse(game.play())
        self.assertIn("角色走不动", game._why)
        self.assertLess(game.now, 120)

    def test_nothing_ticked(self):
        game = Field()
        game.config.update({task_file.MINE_KEY: False, task_file.CHOP_KEY: False})
        self.assertFalse(game.play())
        self.assertIn("至少勾一个", game._why)


if __name__ == "__main__":
    unittest.main()
