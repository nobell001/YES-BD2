"""The steal walk by the minimap (map_walk): real minimap frames placed on
the shipped base maps, and the planned ways keep to the floor and off the
doors that are not the goal (Leo 2026-12-06 「固定計秒數的方式很不好」,
「小地圖可以放大 縮小」, 「穩定度很重要」)."""

from __future__ import annotations

import unittest
from math import hypot
from pathlib import Path

import cv2
import numpy as np

from src.tasks.steal import map_walk
from src.tasks.steal.runner import StealRunner
from src.tasks.steal.targets import TARGETS
from src.utils import minimap_nav as nav

FIXTURES = Path(__file__).parent / "fixtures" / "steal" / "minimap"

# 4K 桌面分身 简中 2026-12-06 22:59-23:08 (diag/steal-minimap-1206 frames/,
# the moment each steal was done): frame, map, the NPC beside him.
STEAL_FRAMES = (
    ("01_s01_1", "好奇青年"),
    ("03_s02_1", "达雷普高利贷业主"),
    ("05_s03_6", "从容自若的佣兵"),
    ("06_s04_6", "客栈客人"),
    ("07_s04_1", "吹风的青年"),
    ("09_s05_1", "坠入爱河的青年"),
    ("10_s06_01", "魔塔见习魔法师"),
    ("12_s07_01", "悠闲的渡船船夫"),
    ("13_s08_01", "罗戴夫征税官"),
)


def frame_from(name: str, height: int = 1080, width: int = 1920) -> np.ndarray:
    """The fixture is the frame's top-left corner; the rest is black."""
    corner = cv2.imread(str(FIXTURES / name))
    frame = np.zeros((height, width, 3), np.uint8)
    frame[: corner.shape[0], : corner.shape[1]] = corner
    return frame


class MinimapFrameTest(unittest.TestCase):
    def test_small_minimap_found_on_every_steal_frame(self):
        for stem, _who in STEAL_FRAMES:
            with self.subTest(stem):
                circle = nav.find_minimap(frame_from(f"{stem}_cn_1080_topleft.jpg"))
                self.assertIsNotNone(circle)
                self.assertLess(abs(circle.cx - 207), 12)
                self.assertLess(abs(circle.r - 73), 10)

    def test_big_minimap_found_on_4k(self):
        # Leo 2026-12-06: the minimap made big (⊖ beside it) on his 4K.
        for name in ("kailuo_big_minimap_leo_4k_topleft.jpg", "lugo_big_minimap_leo_4k_topleft.jpg"):
            with self.subTest(name):
                circle = nav.find_minimap(frame_from(name, 2160, 3840))
                self.assertIsNotNone(circle)
                self.assertGreater(circle.r, 280)  # 4K px: about 155 at 1080

    def test_no_minimap_on_a_black_frame(self):
        self.assertIsNone(nav.find_minimap(np.zeros((1080, 1920, 3), np.uint8)))

    def test_each_steal_frame_is_placed_beside_its_npc(self):
        for stem, who in STEAL_FRAMES:
            with self.subTest(who):
                leg = map_walk.LEGS[who][-1]
                self.assertEqual(stem[3:], leg.map_id)
                base, _walk = map_walk.load_map(leg.map_id)
                locator = nav.MinimapLocator(base, map_walk.MAP_SCALES[leg.map_id])
                fix = locator(frame_from(f"{stem}_cn_1080_topleft.jpg"))
                self.assertIsNotNone(fix)
                # Where he stood when stealing, by the smiley.
                self.assertLess(hypot(fix.x - leg.goal[0], fix.y - leg.goal[1]), 25)

    def test_big_minimap_places_him_on_the_circle(self):
        # Both of Leo's frames: standing on the town's magic circle.
        for name, map_id, circle in (
            ("kailuo_big_minimap_leo_4k_topleft.jpg", "s04_1", (96, 253)),
            ("lugo_big_minimap_leo_4k_topleft.jpg", "s01_1", (132, 260)),
        ):
            with self.subTest(map_id):
                base, _walk = map_walk.load_map(map_id)
                fix = nav.MinimapLocator(base, map_walk.MAP_SCALES[map_id])(frame_from(name, 2160, 3840))
                self.assertIsNotNone(fix)
                self.assertLess(hypot(fix.x - circle[0], fix.y - circle[1]), 8)

    def test_wrong_map_is_not_a_place(self):
        base, _walk = map_walk.load_map("s08_01")
        fix = nav.MinimapLocator(base, map_walk.MAP_SCALES["s08_01"])(frame_from("07_s04_1_cn_1080_topleft.jpg"))
        self.assertIsNone(fix)


class PlannedWayTest(unittest.TestCase):
    # Where the trip before each leg puts him (from the area maps; the walk
    # itself starts wherever the minimap says).
    STARTS = {
        ("好奇青年", 0): (132, 262),
        ("达雷普高利贷业主", 0): (296, 352),
        ("从容自若的佣兵", 0): (268, 122),
        ("从容自若的佣兵", 1): (226, 290),
        ("从容自若的佣兵", 2): (323, 345),
        ("从容自若的佣兵", 3): (242, 275),
        ("客栈客人", 0): (140, 186),
        ("吹风的青年", 0): (262, 262),
        ("吹风的青年", 1): (232, 292),
        ("坠入爱河的青年", 0): (248, 156),
        ("魔塔见习魔法师", 0): (276, 130),
        ("悠闲的渡船船夫", 0): (400, 212),
        ("罗戴夫征税官", 0): (140, 300),
        ("罗戴夫征税官", 1): (338, 242),
    }

    def test_every_walking_npc_has_legs_on_shipped_maps(self):
        walking = {t.name for t in TARGETS if t.walk}
        self.assertEqual(walking, set(map_walk.LEGS))
        for legs in map_walk.LEGS.values():
            for leg in legs:
                self.assertIsNotNone(map_walk.load_map(leg.map_id), leg.map_id)

    def test_ways_keep_to_the_floor_and_off_other_doors(self):
        for (who, index), start in self.STARTS.items():
            leg = map_walk.LEGS[who][min(index, len(map_walk.LEGS[who]) - 1)]
            with self.subTest(who=who, leg=index, start=start):
                path = map_walk.plan_leg(leg, start)
                self.assertTrue(path)
                self.assertEqual(leg.goal, path[-1])
                _base, walk = map_walk.load_map(leg.map_id)
                # The planner starts from the nearest floor when the start is
                # on an edge, and a door goal lies on the wall's edge.
                points = [start, *path] if walk[start[1], start[0]] else list(path)
                if leg.door:
                    points = points[:-1]
                for (ax, ay), (bx, by) in zip(points, points[1:]):
                    for t in np.linspace(0, 1, 40):
                        x, y = ax + (bx - ax) * t, ay + (by - ay) * t
                        self.assertTrue(walk[int(round(y)), int(round(x))], (who, x, y))
                        for dx, dy in leg.avoid:
                            if hypot(dx - start[0], dy - start[1]) > map_walk.DOOR_KEEP_OFF:
                                self.assertGreater(hypot(x - dx, y - dy), map_walk.DOOR_KEEP_OFF - 1.5)


class _Task:
    def __init__(self):
        self.logs = []

    def sleep(self, _seconds):
        pass

    def log_info(self, message):
        self.logs.append(message)

    log_warning = log_info

    def info_set(self, *_args):
        pass


class _Vision:
    """Gives the frames in turn; the last one again and again."""

    def __init__(self, *frames):
        self.frames = list(frames)

    def capture(self):
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]


def _target(name):
    return next(t for t in TARGETS if t.name == name)


class LegPickTest(unittest.TestCase):
    """Which of his maps he stands on (桌面分身 2026-12-06 a95d7dc round 1:
    ≡ 探索告示板 put him inside 布伦's 佣兵公会, the walk took him for the
    street (score 0.59-0.75) and pushed him along the guild's wall; out of
    罗戴夫's shop the street map placed him nowhere)."""

    def runner(self, *frames):
        return StealRunner(_Task(), _Vision(*frames), None)

    def test_inside_the_guild_is_placed_in_the_guild(self):
        # 4K 2026-12-05 c3_r271_start: in the guild's south-east end.
        runner = self.runner(frame_from("merc_board_arrival_s03_6_cn_1080_topleft.jpg"))
        legs = map_walk.LEGS["从容自若的佣兵"]
        picked = runner._pick_leg(_target("从容自若的佣兵"), legs, runner._leg_locators(_target("从容自若的佣兵"), legs))
        self.assertIsNotNone(picked)
        index, point = picked
        self.assertEqual("s03_6", legs[index].map_id)
        self.assertLess(hypot(point[0] - 323, point[1] - 345), 15)

    def test_beside_the_mercenary_is_the_guild_too(self):
        runner = self.runner(frame_from("05_s03_6_cn_1080_topleft.jpg"))
        legs = map_walk.LEGS["从容自若的佣兵"]
        index, point = runner._pick_leg(_target("从容自若的佣兵"), legs, runner._leg_locators(_target("从容自若的佣兵"), legs))
        self.assertEqual("s03_6", legs[index].map_id)
        self.assertLess(hypot(point[0] - 277, point[1] - 296), 25)

    def test_out_of_the_shop_door_is_placed_below_it(self):
        # 4K 2026-12-05 c8_005: just out of 罗戴夫's 赃物商店; a loading frame first.
        black = np.zeros((1080, 1920, 3), np.uint8)
        runner = self.runner(black, black, frame_from("tax_shop_exit_s08_01_cn_1080_topleft.jpg"))
        leg = map_walk.LEGS["罗戴夫征税官"][1]
        base, _walk = map_walk.load_map(leg.map_id)
        point = runner._leg_start(leg, nav.MinimapLocator(base, map_walk.MAP_SCALES[leg.map_id]))
        self.assertIsNotNone(point)
        self.assertLess(hypot(point[0] - leg.start[0], point[1] - leg.start[1]), 15)

    def test_nothing_placed_gives_the_scores_in_the_log(self):
        runner = self.runner(np.zeros((1080, 1920, 3), np.uint8))
        legs = map_walk.LEGS["从容自若的佣兵"]
        self.assertIsNone(runner._pick_leg(_target("从容自若的佣兵"), legs, runner._leg_locators(_target("从容自若的佣兵"), legs)))
        self.assertIn("最像的分数", runner.task.logs[-1])


class _StepsRunner(StealRunner):
    def __init__(self):
        super().__init__(_Task(), _Vision(np.zeros((1080, 1920, 3), np.uint8)), None)
        self.done = []

    def _hold(self, keys, seconds):
        self.done.append((keys, seconds))
        return True

    def _through_door(self, target, seconds):
        self.done.append(("door", seconds))
        return True


class StepsToDoorTest(unittest.TestCase):
    def test_shop_not_placed_takes_the_timed_steps_to_its_door_only(self):
        runner = _StepsRunner()
        target = _target("罗戴夫征税官")
        self.assertTrue(runner._timed_to_first_door(target, map_walk.LEGS[target.name]))
        door_at = [keys for keys, _ in target.walk].index("door")
        self.assertEqual(list(target.walk[: door_at + 1]), runner.done)

    def test_street_door_leg_never_walks_blind(self):
        runner = _StepsRunner()
        target = _target("从容自若的佣兵")
        self.assertFalse(runner._timed_to_first_door(target, map_walk.LEGS[target.name]))
        self.assertEqual([], runner.done)

    def test_shop_legs_say_so(self):
        for who in ("吹风的青年", "罗戴夫征税官"):
            with self.subTest(who):
                legs = map_walk.LEGS[who]
                self.assertTrue(legs[0].steps_to_door)
                self.assertIn("door", [keys for keys, _ in _target(who).walk])


class _DoorRunner(StealRunner):
    def __init__(self, *frames):
        super().__init__(_Task(), _Vision(*frames), None)
        self.pushes = []

    def _hold_steps(self, steps):
        self.pushes.append(steps)
        return True

    def _through_door(self, target, seconds):
        return True


class DoorTest(unittest.TestCase):
    """Through a door is decided by the map behind it (桌面分身 2026-12-06
    round 3: in 布伦's guild already, the street map placed him nowhere and
    the pushes went on from his last street place)."""

    def test_in_the_guild_counts_as_through_the_street_door(self):
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]
        runner = _DoorRunner(frame_from("merc_guild_entry_s03_6_cn_1080_topleft.jpg"))
        locators = runner._leg_locators(target, (street, guild))
        # His last street place: by the door.
        locators[0].last = nav.Fix(305, 140, 0.8, 0.2)
        path = map_walk.plan_leg(street, (268, 122))
        locate = runner._minimap_locate(locators[0])
        self.assertTrue(runner._walk_into_door(target, street, path, locate, locators[0], (guild, locators[1])))
        # 桌面分身 2026-12-06 00ba553 unknown_010044: just inside the guild.
        self.assertLess(hypot(runner._door_arrival[0] - 253, runner._door_arrival[1] - 248), 12)

    def test_on_the_way_a_missed_street_look_asks_the_guild_map(self):
        # 桌面分身 2026-12-06 maps-2b6bfdc: in the guild already, the street
        # map was looked at for 13.7 s more.
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]
        runner = _DoorRunner(frame_from("merc_guild_entry_s03_6_cn_1080_topleft.jpg"))
        locators = runner._leg_locators(target, (street, guild))
        locators[0].misses = 1
        runner._door_arrival = None
        self.assertTrue(runner._door_passed(street, locators[0], (guild, locators[1])))
        self.assertIsNotNone(runner._door_arrival)

    def test_guild_map_far_from_its_entry_does_not_count_as_through(self):
        # 桌面分身 2026-12-06 @29bf70f, 4 of 4: one street look missed, the
        # whole guild map placed him at its far end (393,342) while he still
        # stood on the street; the walk took that for 「进门了」.
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]

        class _Locator:
            def __init__(self, near_fix, anywhere_fix):
                self.near_fix, self.anywhere_fix = near_fix, anywhere_fix
                self.last, self.misses = None, 1

            def __call__(self, _frame, near=None):
                return self.near_fix if near is not None else self.anywhere_fix

        runner = _DoorRunner(np.zeros((1080, 1920, 3), np.uint8))
        street_locator = _Locator(None, None)
        guild_locator = _Locator(None, nav.Fix(393, 342, 0.9, 0.2))
        runner._door_arrival = None
        self.assertFalse(runner._door_passed(street, street_locator, (guild, guild_locator)))
        self.assertIsNone(runner._door_arrival)

    def test_on_the_street_by_the_board_is_not_through(self):
        # 桌面分身 2026-12-06 walkstart_010010: on the street before the board;
        # one street look missed.  The guild map scores 0.66 near its entry.
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]
        runner = _DoorRunner(frame_from("merc_board_street_s03_1_cn_1080_topleft.jpg"))
        locators = runner._leg_locators(target, (street, guild))
        locators[0].misses = 1
        runner._door_arrival = None
        self.assertFalse(runner._door_passed(street, locators[0], (guild, locators[1])))

    def test_street_surer_than_the_guild_is_not_through(self):
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]

        class _Locator:
            def __init__(self, fix):
                self.fix, self.last, self.misses = fix, None, 1

            def __call__(self, _frame, near=None):
                return self.fix

        runner = _DoorRunner(np.zeros((1080, 1920, 3), np.uint8))
        street_locator = _Locator(nav.Fix(300, 136, 0.93, 0.2))
        guild_locator = _Locator(nav.Fix(guild.start[0], guild.start[1], 0.8, 0.1))
        self.assertIsNone(runner._behind_door(street, street_locator, (guild, guild_locator), None))

    def test_on_the_way_far_from_the_door_no_extra_look(self):
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]

        class _NoLook:
            def capture(self):
                raise AssertionError("looked at the map behind the door too early")

        runner = StealRunner(_Task(), _NoLook(), None)
        locators = runner._leg_locators(target, (street, guild))
        locators[0].last = nav.Fix(268, 122, 0.9, 0.2)
        self.assertFalse(runner._door_passed(street, locators[0], (guild, locators[1])))

    def test_neither_map_placing_him_stops_instead_of_pushing_blind(self):
        target = _target("从容自若的佣兵")
        street, guild = map_walk.LEGS[target.name]
        # A frame of another town: a minimap, but neither of his maps.
        runner = _DoorRunner(frame_from("10_s06_01_cn_1080_topleft.jpg"))
        locators = runner._leg_locators(target, (street, guild))
        locators[0].last = nav.Fix(305, 140, 0.8, 0.2)
        path = map_walk.plan_leg(street, (268, 122))
        locate = runner._minimap_locate(locators[0])
        self.assertFalse(runner._walk_into_door(target, street, path, locate, locators[0], (guild, locators[1])))
        self.assertEqual([], runner.pushes)
        self.assertTrue(runner._reach_why.startswith("门口认不出位置"))

    def test_shop_place_is_not_trusted_the_timed_steps_go_to_its_door(self):
        # 罗戴夫's shop: nothing placed (loading/black here); the timed steps
        # to the door, then the street must place him or the walk fails.
        runner = _StepsRunner()
        target = _target("罗戴夫征税官")
        self.assertFalse(runner._walk_by_minimap(target))
        door_at = [keys for keys, _ in target.walk].index("door")
        self.assertEqual(list(target.walk[: door_at + 1]), runner.done)
        self.assertIn("s08_01", runner._reach_why)


class _HuntNav:
    def __init__(self, inside):
        self.inside = inside
        self.prepared = []

    def _in_hunting_ground(self):
        return self.inside

    def prepare_collection_main_area(self, card_id, via_hunting_ground=False):
        self.prepared.append((card_id, via_hunting_ground))
        self.inside = False
        return True


class HuntingGroundTest(unittest.TestCase):
    """桌面分身 2026-12-06 round 2: left in 第8章's 角斗士竞技场, the card put
    him back there, ≡ showed the hunting ground's bar and 商店 was missed."""

    def test_leaves_the_hunting_ground_first(self):
        nav_ = _HuntNav(True)
        runner = StealRunner(_Task(), _Vision(np.zeros((1080, 1920, 3), np.uint8)), nav_)
        target = _target("罗戴夫征税官")
        self.assertTrue(runner._out_of_hunting_ground(target))
        self.assertEqual([(target.card_id, True)], nav_.prepared)

    def test_in_town_nothing_extra(self):
        nav_ = _HuntNav(False)
        runner = StealRunner(_Task(), _Vision(np.zeros((1080, 1920, 3), np.uint8)), nav_)
        self.assertTrue(runner._out_of_hunting_ground(_target("罗戴夫征税官")))
        self.assertEqual([], nav_.prepared)


class _ShopNav:
    def __init__(self):
        self.area_map = 0

    def _travel_via_nav_menu(self, *_entries):
        return "商店"

    def _walk_via_area_map(self):
        self.area_map += 1
        return False

    def _in_hunting_ground(self):
        return False


class _ShopRunner(StealRunner):
    def __init__(self, panel_is_his):
        super().__init__(_Task(), _Vision(np.zeros((1080, 1920, 3), np.uint8)), _ShopNav())
        self.panel_is_his = panel_is_his
        self.talks = 0

    def prompt(self, target, frame=None):
        return None  # his name never read

    def wait(self, seconds, look):
        return look()

    def _talk_confirms(self, target):
        self.talks += 1
        return self.panel_is_his


class ShopNameUnreadTest(unittest.TestCase):
    """≡商店 put him beside the shopkeeper, his name unread: F first, the
    area map only when the panel is not his (桌面分身 2026-12-07 cb6ebbd:
    布伦商店主人 ×2, 丝路商团商人 ×1 opened the area map, then F worked)."""

    def test_f_confirms_before_any_area_map(self):
        runner = _ShopRunner(panel_is_his=True)
        self.assertTrue(runner._reach_shop(_target("布伦商店主人")))
        self.assertEqual(1, runner.talks)
        self.assertEqual(0, runner.nav.area_map)

    def test_someone_else_then_the_area_map(self):
        runner = _ShopRunner(panel_is_his=False)
        runner._reach_shop(_target("丝路商团商人"))
        # One more ≡商店 first (2K stress 2026-12-09: a step off the spot,
        # the second trip got him), then the area map.
        self.assertEqual(2, runner.talks)
        self.assertEqual(1, runner.nav.area_map)


class _TalkNav:
    def __init__(self, keycaps):
        self.keycaps = keycaps
        self.prepared = 0
        self.results = []

    def _field_keycaps_shown(self):
        return self.keycaps

    def prepare_collection_main_area(self, card_id, via_hunting_ground=False):
        self.prepared += 1
        return self.results.pop(0)


class _TalkTask(_Task):
    def __init__(self):
        super().__init__()
        self.keys = []

    def tap_key(self, key, after_sleep=0.0):
        self.keys.append(key)
        return True


class _TalkRunner(StealRunner):
    def __init__(self, frame, keycaps):
        super().__init__(_TalkTask(), _Vision(frame), _TalkNav(keycaps))

    def wait(self, seconds, look):
        return None  # no panel: only whether F was pressed counts here


class TalkWithoutKeycapsTest(unittest.TestCase):
    """桌面分身 2026-12-07 eb3b486: beside 达雷普高利贷业主 (6 walks ended
    within 3 px of him) his name never showed and F was never pressed: the
    HUD key caps were not read.  The minimap placing him is a field too."""

    def locator(self):
        base, _walk = map_walk.load_map("s02_1")
        return nav.MinimapLocator(base, map_walk.MAP_SCALES.get("s02_1"))

    def test_minimap_placed_him_so_f_is_pressed(self):
        runner = _TalkRunner(frame_from("03_s02_1_cn_1080_topleft.jpg"), keycaps=False)
        runner._talk_confirms(_target("达雷普高利贷业主"), self.locator())
        self.assertEqual(["f"], [k.lower() for k in runner.task.keys])
        self.assertTrue(any("小地图认出" in line for line in runner.task.logs))

    def test_neither_keycaps_nor_minimap_no_f(self):
        runner = _TalkRunner(np.zeros((1080, 1920, 3), np.uint8), keycaps=False)
        self.assertFalse(runner._talk_confirms(_target("达雷普高利贷业主"), self.locator()))
        self.assertEqual([], runner.task.keys)
        self.assertIn("不按 F", runner.task.logs[-1])

    def test_keycaps_alone_still_enough(self):
        runner = _TalkRunner(np.zeros((1080, 1920, 3), np.uint8), keycaps=True)
        runner._talk_confirms(_target("达雷普高利贷业主"))
        self.assertEqual(1, len(runner.task.keys))


class _PanelRunner(_TalkRunner):
    """F opens what ``opens`` says: "panel" (with ``header`` text), "other"
    (a screen that is not the field) or "nothing"."""

    def __init__(self, opens, header=""):
        super().__init__(np.zeros((1080, 1920, 3), np.uint8), keycaps=True)
        self.opens, self.header = opens, header
        self.pressed = False
        self.closed = 0
        self.escapes = 0
        self.task.tap_key = self._tap
        self.task.tap_escape = self._esc

    def _tap(self, key, after_sleep=0.0):
        self.task.keys.append(key)
        self.pressed = True
        self.nav.keycaps = self.opens != "other"
        return True

    def _esc(self, after_sleep=0.0):
        self.escapes += 1
        self.nav.keycaps = True
        return True

    def wait(self, seconds, look):
        return look()

    def look_panel(self, frame=None):
        from types import SimpleNamespace

        return SimpleNamespace(shown=self.pressed and self.opens == "panel")

    def boxes(self, rect, name, frame=None):
        from src.tasks.steal.panel import Box

        return [Box(self.header, 960, 100)] if self.header else []

    def close_panel(self):
        self.closed += 1
        return True


class PlaceNotNameTest(unittest.TestCase):
    """Leo 2026-12-07 「只要位置有到 F可以按就好了吧」「還要認名子會增加失敗率」
    「如果手 點下去不是想要的畫面 就關掉 繼續」."""

    def test_panel_with_no_name_read_is_his(self):
        runner = _PanelRunner("panel")
        self.assertTrue(runner._talk_confirms(_target("达雷普高利贷业主")))
        self.assertEqual(0, runner.closed)

    def test_panel_with_his_name_is_his(self):
        runner = _PanelRunner("panel", header="达雷普高利贷业主")
        self.assertTrue(runner._talk_confirms(_target("达雷普高利贷业主")))

    def test_panel_of_another_steal_npc_is_closed(self):
        runner = _PanelRunner("panel", header="无聊收集狂大叔")
        self.assertFalse(runner._talk_confirms(_target("好奇青年")))
        self.assertEqual(1, runner.closed)
        self.assertIn("无聊收集狂大叔", runner.task.logs[-1])

    def test_something_else_opened_is_closed_and_the_walk_goes_on(self):
        runner = _PanelRunner("other")
        self.assertFalse(runner._talk_confirms(_target("达雷普高利贷业主")))
        self.assertEqual(1, runner.escapes)

    def test_nothing_opened_no_escape(self):
        runner = _PanelRunner("nothing")
        self.assertFalse(runner._talk_confirms(_target("达雷普高利贷业主")))
        self.assertEqual(0, runner.escapes)


class TownCircleRetryTest(unittest.TestCase):
    """桌面分身 2026-12-07 5f2f5cd: after ≡狩猎场 the circle's hand was not
    seen, F opened nothing, 好奇青年 waited for the catch-up."""

    def runner(self, *results):
        runner = _TalkRunner(np.zeros((1080, 1920, 3), np.uint8), keycaps=True)
        runner.nav.results = list(results)
        runner._walk_to = lambda target: True
        return runner

    def test_second_trip_after_a_failed_one(self):
        from types import SimpleNamespace

        runner = self.runner(SimpleNamespace(success=False, message="没认出交互手势"), SimpleNamespace(success=True, message=""))
        self.assertTrue(runner._reach_by_town_circle(_target("好奇青年")))
        self.assertEqual(2, runner.nav.prepared)

    def test_two_failed_trips_give_up_with_the_reason(self):
        from types import SimpleNamespace

        fail = SimpleNamespace(success=False, message="没认出交互手势")
        runner = self.runner(fail, fail)
        self.assertFalse(runner._reach_by_town_circle(_target("好奇青年")))
        self.assertEqual(2, runner.nav.prepared)
        self.assertIn("没认出交互手势", runner._reach_why)


if __name__ == "__main__":
    unittest.main()
