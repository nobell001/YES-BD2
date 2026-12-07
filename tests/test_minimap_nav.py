"""Walking by the minimap (Leo 2026-12-06 「固定計秒數的方式很不好」, MaaEnd's
MapLocator / MapNavigator way), against a simulated town.

The town is a drawn map (streets, houses, a plaza); the minimap is its
square around the character, with the character's marker drawn on top,
the tint changed and noise added, as the game's minimap would differ from
the stitched one.  The game is slow and uneven: a key pulse moves the
character 20-100 % of the full distance, some pulses not at all, and walls
stop him.  The walk must still end where it should, by looking only.

No game text is read here (the goal check is a callable), so 繁中 and 简中
clients are the same for this part; the name check stays the steal panel's
(tests/test_steal.py, both languages).
"""

from __future__ import annotations

import random
import unittest
from math import hypot

import cv2
import numpy as np

from src.utils import minimap_nav as nav

SIZE = 2 * nav.MINIMAP_RADIUS + 1
SPEED = 60.0  # minimap px per second of a held key


def draw_town(seed: int, width: int = 640, height: int = 460) -> tuple[np.ndarray, np.ndarray]:
    """A town drawn like the game's area map (live 盧戈鎮 2026-12-06): light
    beige floor in winding streets and squares on a dark ground, small
    white icons and smileys on the floor.  Returns it and its floor (1 =
    walkable)."""
    rng = np.random.default_rng(seed)
    town = np.full((height, width, 3), (38, 44, 40), np.uint8)
    walk = np.zeros((height, width), np.uint8)
    # Winding streets: polylines of random width between random squares.
    squares = [
        (int(rng.integers(60, width - 60)), int(rng.integers(60, height - 60))) for _ in range(9)
    ]
    for x, y in squares:
        r = int(rng.integers(18, 40))
        cv2.circle(walk, (x, y), r, 1, -1)
    order = list(range(len(squares)))
    for a, b in zip(order, order[1:] + [order[0]]):
        (x0, y0), (x1, y1) = squares[a], squares[b]
        mid = (
            int((x0 + x1) / 2 + rng.integers(-60, 60)),
            int((y0 + y1) / 2 + rng.integers(-60, 60)),
        )
        pts = np.array([(x0, y0), mid, (x1, y1)], np.int32)
        cv2.polylines(walk, [pts], False, 1, int(rng.integers(14, 26)))
    floor_colour = np.array((196, 204, 206), np.float32)
    town[walk > 0] = floor_colour
    # Paving texture and shading on the floor (lighter and darker beige).
    noise = cv2.GaussianBlur(rng.normal(0, 12, (height, width)).astype(np.float32), (0, 0), 3)
    shaded = town.astype(np.float32) + (noise[:, :, None] * (walk[:, :, None] > 0))
    town = np.clip(shaded, 0, 255).astype(np.uint8)
    # Icons and smileys on the floor (walked over).
    ys, xs = np.nonzero(walk)
    for i in rng.choice(len(xs), 25, replace=False):
        cv2.circle(town, (int(xs[i]), int(ys[i])), 4, (235, 235, 235), -1)
        cv2.circle(town, (int(xs[i]), int(ys[i])), 4, (60, 60, 60), 1)
    return town, walk


def minimap_of(
    town: np.ndarray, x: float, y: float, rng: random.Random, tint: float = 1.0
) -> np.ndarray:
    """The game's minimap square with the character at (x, y)."""
    half = SIZE // 2
    padded = cv2.copyMakeBorder(
        town, half + 2, half + 2, half + 2, half + 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)
    )
    ix, iy = int(round(x)) + half + 2, int(round(y)) + half + 2
    crop = padded[iy - half : iy + half + 1, ix - half : ix + half + 1].astype(np.float32)
    crop = crop * tint + rng.uniform(-8, 8)
    crop += np.random.default_rng(rng.randrange(1 << 30)).normal(0, 4, crop.shape)
    crop = np.clip(crop, 0, 255).astype(np.uint8)
    # UI frame outside the circle, the character's arrow in the middle.
    outside = nav.ring_mask(SIZE, radius=nav.MINIMAP_RADIUS, inner=0) == 0
    crop[outside] = (30, 25, 20)
    centre = (half, half)
    cv2.drawMarker(crop, centre, (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 3)
    return crop


class Game:
    """A slow, uneven game: pulses move 20-100 % of the way, some none."""

    def __init__(self, town, walk, start, *, seed=1, drop=0.15, lag=(0.2, 1.0)):
        self.town, self.walk = town, walk
        self.x, self.y = start
        self.rng = random.Random(seed)
        self.drop, self.lag = drop, lag
        self.presses = []

    def hold(self, steps) -> bool:
        """Keys held together, each for its own time (hold_keys)."""
        self.presses.append(tuple(steps))
        if not steps or self.rng.random() < self.drop:
            return True  # the game swallowed it
        factor = self.rng.uniform(*self.lag)
        # Slices of time: while both keys are down the walk is diagonal.
        times = sorted({0.0, *(seconds for _, seconds in steps)})
        for start, end in zip(times, times[1:]):
            down = [key for key, seconds in steps if seconds >= end]
            dx = ("d" in down) - ("a" in down)
            dy = ("s" in down) - ("w" in down)
            if dx and dy:
                dx, dy = dx * 0.7071, dy * 0.7071
            for _ in range(int(round(SPEED * (end - start) * factor))):
                nx, ny = self.x + dx, self.y + dy
                if not self.walk[int(round(ny)), int(round(nx))]:
                    break  # a wall
                self.x, self.y = nx, ny
        return True

    def minimap(self) -> np.ndarray:
        return minimap_of(self.town, self.x, self.y, self.rng, tint=self.rng.uniform(0.85, 1.15))


def street_points(walk, count, seed):
    rng = np.random.default_rng(seed)
    ys, xs = np.nonzero(walk[80:-80, 80:-80])
    picks = rng.choice(len(xs), count, replace=False)
    return [(float(xs[i] + 80), float(ys[i] + 80)) for i in picks]


class LocateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.town, cls.walk = draw_town(7)
        cls.base = nav.BaseMap("town", cls.town)

    def test_finds_the_character_anywhere_on_the_map(self):
        """Never a wrong place; 「not sure」 (None) now and then is allowed:
        the walk looks again, and it tracks from the last place anyway."""
        rng = random.Random(3)
        found = 0
        for x, y in street_points(self.walk, 25, 5):
            fix = self.base.locate(minimap_of(self.town, x, y, rng, tint=rng.uniform(0.8, 1.2)))
            if fix is None:
                continue
            found += 1
            self.assertLess(abs(fix.x - x) + abs(fix.y - y), 2.5, (x, y, fix))
        self.assertGreaterEqual(found, 22)

    def test_tracks_near_the_last_place(self):
        rng = random.Random(4)
        x, y = street_points(self.walk, 1, 9)[0]
        fix = self.base.locate(minimap_of(self.town, x + 6, y - 4, rng), near=(x, y))
        self.assertLess(abs(fix.x - (x + 6)) + abs(fix.y - (y - 4)), 2.5)

    def test_tracking_keeps_the_nearer_of_look_alike_places(self):
        # A corridor of pillars every 34 px looks the same one pillar on
        # (布伦's guild, 桌面分身 2026-12-06: the place jumped 42 px in 0.1 s).
        town = np.full((300, 700, 3), (38, 44, 40), np.uint8)
        cv2.rectangle(town, (20, 120), (680, 180), (196, 204, 206), -1)
        for px in range(30, 680, 34):
            cv2.rectangle(town, (px, 120), (px + 8, 140), (38, 44, 40), -1)
        base = nav.BaseMap("corridor", town)
        rng = random.Random(6)
        x, y = 30 + 34 * 10 + 17, 160
        crop = minimap_of(town, x, y, rng)
        # Last seen 4 px off; the look-alike place one pillar back comes first in the search.
        fix = base.locate(crop, near=(x + 4, y))
        self.assertIsNotNone(fix)
        self.assertLess(abs(fix.x - x), 6, fix)

    def test_another_town_is_not_here(self):
        other, other_walk = draw_town(99)
        rng = random.Random(5)
        misses = 0
        for x, y in street_points(other_walk, 10, 6):
            if self.base.locate(minimap_of(other, x, y, rng)) is None:
                misses += 1
        self.assertGreaterEqual(misses, 9)

    def test_keys_toward(self):
        self.assertEqual("w", nav.keys_toward(0, -10))
        self.assertEqual("d", nav.keys_toward(10, 1))
        self.assertEqual("sa", nav.keys_toward(-10, 10))
        self.assertEqual("wd", nav.keys_toward(9, -10))


class WalkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.town, cls.walk = draw_town(21)
        cls.base = nav.BaseMap("town", cls.town)
        cls.floor = nav.walkable_from_area_map(cls.town)

    def trip(self, seed, length=120.0):
        """A start and a goal on the floor, about ``length`` apart."""
        rng = np.random.default_rng(seed)
        ys, xs = np.nonzero(cv2.erode(self.walk, np.ones((7, 7), np.uint8))[60:-60, 60:-60])
        while True:
            i, j = rng.choice(len(xs), 2, replace=False)
            a = (float(xs[i] + 60), float(ys[i] + 60))
            b = (float(xs[j] + 60), float(ys[j] + 60))
            if 0.6 * length <= hypot(a[0] - b[0], a[1] - b[1]) <= 1.4 * length:
                return a, b

    def locate_with(self, game, fail_every=0):
        count = {"n": 0}

        def locate(name, near):
            count["n"] += 1
            if fail_every and count["n"] % fail_every == 0:
                return None  # a passer-by over the minimap
            fix = self.base.locate(game.minimap(), near)
            return None if fix is None else fix.point

        return locate

    @staticmethod
    def goal_near(game, point, reach=3.0):
        return lambda: abs(game.x - point[0]) + abs(game.y - point[1]) <= reach

    def go(self, game, goal, *, locate=None, arrived=None):
        path = nav.plan_path(self.floor, (game.x, game.y), goal)
        self.assertIsNotNone(path)
        return nav.walk_route(
            [nav.Waypoint(*p) for p in path],
            locate or self.locate_with(game),
            game.hold,
            arrived or self.goal_near(game, goal),
            "town",
        )

    def test_planned_trips_with_a_slow_uneven_game(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                start, goal = self.trip(seed)
                game = Game(self.town, self.walk, start, seed=seed)
                result = self.go(game, goal)
                self.assertTrue(result.arrived, result.reason)
                self.assertLessEqual(abs(game.x - goal[0]) + abs(game.y - goal[1]), 3.0)

    def test_very_laggy_game_only_takes_more_looks(self):
        start, goal = self.trip(11)
        pulses = []
        for drop, lag in ((0.0, (1.0, 1.0)), (0.4, (0.1, 0.4))):
            game = Game(self.town, self.walk, start, seed=1, drop=drop, lag=lag)
            result = self.go(game, goal)
            self.assertTrue(result.arrived, result.reason)
            pulses.append(result.pulses)
        self.assertGreater(pulses[1], pulses[0])

    def test_looks_that_fail_now_and_then_do_not_stop_it(self):
        start, goal = self.trip(12)
        game = Game(self.town, self.walk, start, seed=2)
        result = self.go(game, goal, locate=self.locate_with(game, fail_every=3))
        self.assertTrue(result.arrived, result.reason)

    def test_goal_seen_on_the_way_ends_the_walk(self):
        start, goal = self.trip(13)
        game = Game(self.town, self.walk, start, seed=5)
        half = ((start[0] + goal[0]) / 2, (start[1] + goal[1]) / 2)
        far = hypot(goal[0] - half[0], goal[1] - half[1])
        result = self.go(
            game, goal, arrived=lambda: hypot(game.x - goal[0], game.y - goal[1]) <= far
        )
        self.assertTrue(result.arrived)
        self.assertGreater(hypot(game.x - goal[0], game.y - goal[1]), 3.0)

    def test_minimap_never_read_gives_up_with_the_reason(self):
        start, goal = self.trip(14)
        game = Game(self.town, self.walk, start, seed=2)
        result = self.go(game, goal, locate=lambda name, near: None, arrived=lambda: False)
        self.assertFalse(result.arrived)
        self.assertIn("认不出位置", result.reason)

    def test_walled_in_gives_up_with_where_it_stood(self):
        start, goal = self.trip(15)
        closet = np.zeros_like(self.walk)
        x, y = int(start[0]), int(start[1])
        closet[y - 4 : y + 5, x - 4 : x + 5] = 1
        game = Game(self.town, closet, start, seed=3, drop=0.0)
        result = nav.walk_route(
            [nav.Waypoint(*goal)], self.locate_with(game), game.hold, lambda: False, "town"
        )
        self.assertFalse(result.arrived)
        self.assertIn("走不动", result.reason)
        self.assertLess(len(game.presses), nav.PULSES_MAX)

    def test_planner_keeps_to_the_floor(self):
        for seed in range(5):
            start, goal = self.trip(20 + seed, length=200)
            path = nav.plan_path(self.floor, start, goal)
            self.assertIsNotNone(path)
            points = [start, *path]
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                for t in np.linspace(0, 1, 30):
                    px, py = ax + (bx - ax) * t, ay + (by - ay) * t
                    self.assertTrue(self.walk[int(round(py)), int(round(px))], (seed, px, py))

    def test_door_switches_to_the_next_map(self):
        inside, inside_walk = draw_town(33, 360, 300)
        inside_base = nav.BaseMap("inside", inside)
        start, door = self.trip(16, length=60)
        game = Game(self.town, self.walk, start, seed=6, drop=0.0)
        ys, xs = np.nonzero(cv2.erode(inside_walk, np.ones((9, 9), np.uint8)))
        entry = (float(xs[len(xs) // 2]), float(ys[len(ys) // 2]))

        def hold(steps):
            game.hold(steps)
            if game.town is self.town and abs(game.x - door[0]) + abs(game.y - door[1]) <= 4:
                game.town, game.walk = inside, inside_walk  # through the door
                game.x, game.y = entry
            return True

        def locate(name, near):
            if (name == "inside") != (game.town is inside):
                return None
            fix = (inside_base if name == "inside" else self.base).locate(game.minimap(), near)
            return None if fix is None else fix.point

        path = nav.plan_path(self.floor, start, door)
        route = [nav.Waypoint(*p) for p in path[:-1]] + [
            nav.Waypoint(*door, radius=3, next_map="inside"),
            nav.Waypoint(*entry),
        ]
        result = nav.walk_route(
            route,
            locate,
            hold,
            lambda: game.town is inside and abs(game.x - entry[0]) + abs(game.y - entry[1]) <= 3,
            "town",
        )
        self.assertTrue(result.arrived, result.reason)
        self.assertIs(game.town, inside)


if __name__ == "__main__":
    unittest.main()
