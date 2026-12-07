"""The walk to a steal NPC by the minimap (Leo 2026-12-06 「固定計秒數的方式
很不好」「讓工具跟隨小地圖」, 「穩定度很重要」, 「依然要能夠去修正回來」,
「最好也不要一直頻繁打開大地圖確認」).

After the ≡ / magic-circle trip the character stands somewhere near him.
Each leg of his way is one map: the small minimap (top left, any size) is
matched on that map's floor to know where the character is, a path over
the floor is planned to the leg's goal (a door, or the NPC's smiley), and
the walk goes a short pulse at a time, looking again after each one
(``minimap_nav.walk_route``).  The area map (M) is never opened.

The maps are the game's own area maps as souseha BD2DB shows them (512 px,
north up; tools/dev/steal_maps.py keeps only their floor).  Every goal
below was checked on the steal frames of 2026-12-06 (4K 桌面分身 简中,
diag/steal-minimap-1206 frames/: the place found from the minimap at the
moment of each steal lies 5-15 px from the smiley) and on 1-8章可偷竊NPC
位置圖 (Leo 2026-12-05).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import hypot
from pathlib import Path

import cv2
import numpy as np

from src.utils import image_io
from src.utils import minimap_nav as nav

MAP_DIR = Path(__file__).resolve().parents[3] / "assets" / "steal_maps"

# Base-map px per 1080p minimap px, measured on the steal frames (the walk
# measures it again when the first look fails at this one).
MAP_SCALES = {
    "s01_1": 0.92, "s01_6": 0.88, "s02_1": 0.95, "s03_1": 0.90, "s03_4": 0.89,
    "s03_6": 0.89, "s04_1": 0.87, "s04_6": 1.10, "s05_1": 0.90, "s06_01": 1.10,
    "s06_02": 1.14, "s07_01": 0.78, "s08_01": 0.96,
}

# An entrance the path keeps this far from (base px) unless it is the goal.
DOOR_KEEP_OFF = 9.0


@dataclass(frozen=True)
class Leg:
    """One map of the way: walk to ``goal`` (base-map px).  ``door``: the
    goal is a door to walk into (the next leg is the map behind it)."""

    map_id: str
    goal: tuple[float, float]
    door: bool = False
    # Entrances near the way that must not be walked over: (x, y).
    avoid: tuple[tuple[float, float], ...] = ()
    # Where the trip before puts him on this map, when known: the first
    # look searches around it too (a sure score still needed).  Some places
    # look alike along a whole corridor (布伦's guild hall: the best place
    # stands only 0.09 above the next).
    start: tuple[float, float] | None = None
    # A shop whose floor fills the minimap (桌面分身 2026-12-06 round 3:
    # 罗戴夫's shop placed once, then nowhere, and a wrong first place):
    # the target's timed steps take him to its door from where ≡ 商店 put
    # him (beside the shopkeeper, the same spot each time).
    steps_to_door: bool = False


# By the 简中 name in targets.TARGETS.  Starts: where the trip before puts
# him (≡ 探索告示板 → before the board; ≡ 商店 → by the shopkeeper; the
# town circle) -- only the goals are needed, the walk starts wherever the
# minimap says he stands.
LEGS: dict[str, tuple[Leg, ...]] = {
    # Just above 卢戈镇's circle.
    "好奇青年": (Leg("s01_1", (132, 220)),),
    # East of 达雷普's board.
    "达雷普高利贷业主": (Leg("s02_1", (323, 343)),),
    # 布伦: board -> the 佣兵公会 door, then inside by the second smiley.
    # Through the door he is first placed about (242,275): 7 entries on
    # 桌面分身 2026-12-06 (maps-2b6bfdc), 25-27 px from the first guess
    # (226,292); one entry placed 42 px off it was refused.
    "从容自若的佣兵": (
        Leg("s03_1", (308, 138), door=True),
        Leg("s03_6", (277, 296), avoid=((216, 295),), start=(242, 275)),
    ),
    # 凯洛酒馆: from the barkeeper east to the guest.
    "客栈客人": (Leg("s04_6", (328, 174), avoid=((112, 190),)),),
    # 凯洛商店 -> out of its door -> down the street to the corner.
    "吹风的青年": (
        Leg("s04_5", (112, 267), door=True, steps_to_door=True),
        Leg("s04_1", (280, 358), avoid=((228, 280), (362, 342))),
    ),
    # 亚拉里克: from the silk tent up the north-east lane.
    "坠入爱河的青年": (Leg("s05_1", (299, 81)),),
    # 施塔因之塔1F: from the board west; the stair door to 2F is beside him.
    "魔塔见习魔法师": (Leg("s06_01", (103, 171), avoid=((118, 132), (118, 335))),),
    # 拉勒凯: from the circle west along the road, onto the south-west pier.
    "悠闲的渡船船夫": (Leg("s07_01", (253, 240)),),
    # 罗戴夫: out of the 赃物商人's shop, then just below its door.
    # Out of the shop's door he stands just below the money bag (4K
    # 2026-12-05 c8_005).
    "罗戴夫征税官": (
        Leg("s08_05", (82, 352), door=True, steps_to_door=True),
        Leg("s08_01", (338, 276), start=(342, 232)),
    ),
}

STEAL_MAP_IDS = tuple(sorted({leg.map_id for legs in LEGS.values() for leg in legs}))


@lru_cache(maxsize=None)
def load_map(map_id: str) -> tuple[nav.BaseMap, np.ndarray] | None:
    """(the map for locating, its walkable floor), or None when missing."""
    packed = image_io.read(MAP_DIR / f"{map_id}.png", cv2.IMREAD_GRAYSCALE)
    if packed is None:
        return None
    floor = ((packed.astype(np.int32) // 85) & 1).astype(np.uint8)
    walk = ((packed.astype(np.int32) // 85) >> 1 & 1).astype(np.uint8)
    return nav.BaseMap(map_id, floor), walk


def plan_leg(leg: Leg, start: tuple[float, float]) -> list[tuple[float, float]] | None:
    loaded = load_map(leg.map_id)
    if loaded is None:
        return None
    _base, walk = loaded
    avoid = tuple((x, y, DOOR_KEEP_OFF) for x, y in leg.avoid if hypot(x - start[0], y - start[1]) > DOOR_KEEP_OFF)
    return nav.plan_path(walk, start, leg.goal, avoid=avoid)
