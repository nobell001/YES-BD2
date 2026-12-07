"""The NPCs a steal works on, and how the tool reaches each one.

Official table 「变更后（每周基准）」 (Leo 2026-11-24): story cartridges 1-8,
13 NPCs.  Gold per steal by talent level 初级/进阶/高手/达人/传说:
4,120 / 6,870 / 9,280 / 12,020 / 15,460, and for 达雷普高利贷业主,
丝路商团商人 and 罗戴夫征税官 12,360 / 15,460 / 18,520 / 24,720 / 34,270.

Where each one stands: Leo 2026-12-05 sent a forum post 「1-8章可偷竊NPC位置圖」
(area maps, project files steal-1205/).  繁中 names there differ from the
简中 table (超從容的傭兵 = 从容自若的佣兵, 享受涼風的青年 = 吹风的青年,
酒館客人 = 客栈客人, 達雷普高利貸業者 = 达雷普高利贷业主), so each pattern takes
both.

How the tool gets beside him (live 2K 桌面分身 繁中 2026-11-24, diag/steal-1124):
- shop NPCs: the minimap ≡ menu → 商店 → 确认 lands right beside them.
- 好奇青年: stands just above 卢戈镇's magic circle; from the circle, W for a
  second brings up his 「F 好奇的青年」.
- the others: an anchor the game takes the character to by itself (a ≡ menu
  entry, the town's magic circle), then a fixed walk (``walk``) measured live.
  A target with no known anchor yet (ROUTE_UNKNOWN) is skipped with its reason.

Cartridges 2-8 (live 4K main desktop 简中 2026-12-05, frames diag/steal-1205):
each route below was walked at least three times from different starts and
every steal card used on arrival.  ≡ arrivals are the same each time; walks in
open town may be stopped by a passer-by, so a ≡ route is tried again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ROUTE_SHOP = "shop"  # ≡ → 商店, he stands beside the arrival point
ROUTE_NAV = "nav"  # ≡ → one of ``nav_entries``, then ``walk``
ROUTE_TOWN_CIRCLE = "town_circle"  # the town's magic circle, then ``walk``
ROUTE_UNKNOWN = "unknown"  # no tested way yet: skipped, the report says so

# A ``walk`` step that waits (up to its seconds) for the map behind the door
# the step before walked into.
DOOR_STEP = "door"
# The ≡ entry of the quest board: 简中 「探索告示板」, 繁中 「任務布告欄」.
BOARD = ("探索告示板", "任务布告栏")


@dataclass(frozen=True)
class StealTarget:
    card_id: str
    card_number: int
    name: str  # the 简中 name from the official table
    # His name as OCR gives it (繁中 turned into 简中 first): 「無聊的收藏狂大叔」
    # → 无聊的收藏狂大叔, the table says 无聊收集狂大叔.
    pattern: str
    route: str
    # Keys held from the anchor to stand beside him, in order: ("w", 1.0) holds
    # W for a second, ("wd", 0.8) holds W and D together (diagonal).  The walk
    # stops as soon as his 「F <name>」 shows.
    walk: tuple[tuple[str, float], ...] = ()
    # ROUTE_NAV: the ≡ menu entries that take him to the anchor (first listed).
    nav_entries: tuple[str, ...] = ()

    @property
    def regex(self) -> re.Pattern:
        return re.compile(self.pattern)

    @property
    def label(self) -> str:
        return f"第{self.card_number}章{self.name}"


# In cartridge order.  Within a cartridge the NPC whose spot is by the town
# circle comes last (Leo 2026-12-06 「跑圖偷竊路線盡量順一點」): the map run
# that goes on after the steal starts there instead of a ≡ trip back from
# indoors (4K 12-06: 48-68 s back to the circle; 好奇青年 and 丝路商团商人
# are the two with the circle in view).  The town-circle trip is ≡ 狩猎场
# (or 艾琳) -> teleport map -> the town, so it works from inside the shop too
# (the area-map circle click does not, live 2K 2026-11-24).
TARGETS: tuple[StealTarget, ...] = (
    StealTarget(
        "Q_sp1", 1, "无聊收集狂大叔", r"收[集藏]狂[大人]?叔|无聊的?收[集藏]狂", ROUTE_SHOP
    ),
    StealTarget("Q_sp1", 1, "好奇青年", r"好奇的?青年", ROUTE_TOWN_CIRCLE, walk=(("w", 1.0),)),
    # His 「F <name>」 often does not show where he stands: the walk ends with
    # F and his name in the panel header instead (runner._talk_confirms).
    StealTarget(
        "Q_sp2", 2, "达雷普高利贷业主", r"高利贷|利贷业[主者]", ROUTE_NAV,
        walk=(("d", 0.8), ("w", 0.3)), nav_entries=BOARD,
    ),
    StealTarget("Q_sp3", 3, "布伦商店主人", r"布[伦倫]商店", ROUTE_SHOP),
    # Open town, then a door: passers-by often stop the first walk, the ≡ trip
    # puts him back on the board for the next one.
    StealTarget(
        "Q_sp3", 3, "从容自若的佣兵", r"从容.{0,3}[佣傭]兵|从容自若|超从容", ROUTE_NAV,
        walk=(
            ("s", 1.0), ("d", 2.0), ("w", 0.4), ("wd", 1.0), (DOOR_STEP, 15.0),
            ("sd", 0.6), ("d", 0.7), ("w", 0.15),
        ),
        nav_entries=BOARD,
    ),
    StealTarget(
        "Q_sp4", 4, "客栈客人", r"(客栈|酒馆|旅馆)客人", ROUTE_NAV,
        walk=(("d", 2.7), ("w", 0.3)), nav_entries=("酒馆",),
    ),
    # ≡商店 lands inside 凯洛's shop; out of its door, then along the street.
    StealTarget(
        "Q_sp4", 4, "吹风的青年", r"吹风的?青年|凉风的?青年|享受凉风", ROUTE_NAV,
        walk=(("a", 3.0), (DOOR_STEP, 15.0), ("sd", 1.0), ("s", 1.2), ("d", 1.7)),
        nav_entries=("商店",),
    ),
    # ≡商店 is the silk tent outdoors (丝路商团商人 below); round the stalls.
    StealTarget(
        "Q_sp5", 5, "坠入爱河的青年", r"坠入爱河|爱河的?青年", ROUTE_NAV,
        walk=(("s", 1.0), ("d", 1.0), ("w", 1.5), ("d", 0.5), ("wd", 1.5), ("wa", 0.8), ("w", 0.4)),
        nav_entries=("商店",),
    ),
    # Last: his tent has the city's circle in view.
    StealTarget("Q_sp5", 5, "丝路商团商人", r"丝路商团|商团所属|丝路商", ROUTE_SHOP),
    # S before the last A: A first walks into the stair door to 2F.
    StealTarget(
        "Q_sp6", 6, "魔塔见习魔法师", r"(见习|实习)魔法师|魔塔.{0,2}魔法师", ROUTE_NAV,
        walk=(("a", 3.0), ("s", 0.4), ("a", 0.4)), nav_entries=BOARD,
    ),
    StealTarget("Q_sp6", 6, "仓库管理石怪", r"石怪|管理仓库|仓库管理", ROUTE_SHOP),
    # West along the main road; bushes stop the A by the lake, round them by
    # the north, onto the dock where he sits.
    StealTarget(
        "Q_sp7", 7, "悠闲的渡船船夫", r"渡船船夫|渡船|船夫", ROUTE_TOWN_CIRCLE,
        walk=(
            ("s", 1.0), ("a", 4.2), ("w", 0.5), ("a", 1.8), ("d", 0.45), ("s", 0.6),
            ("a", 0.5), ("sa", 0.4), ("a", 0.6),
        ),
    ),
    # ≡商店 lands inside the 赃物商人's shop; he stands just below its door.
    StealTarget(
        "Q_sp8", 8, "罗戴夫征税官", r"[征徵]税官", ROUTE_NAV,
        walk=(("sa", 1.0), ("a", 1.2), ("sd", 0.4), ("s", 0.8), (DOOR_STEP, 15.0), ("s", 0.9)),
        nav_entries=("商店",),
    ),
)


def known_targets() -> tuple[StealTarget, ...]:
    """The targets the tool knows a way to."""
    return tuple(target for target in TARGETS if target.route != ROUTE_UNKNOWN)


def targets_by_card(targets=None) -> list[tuple[str, list[StealTarget]]]:
    """``targets`` (default TARGETS) grouped by cartridge, in order."""
    groups: list[tuple[str, list[StealTarget]]] = []
    for target in TARGETS if targets is None else targets:
        if groups and groups[-1][0] == target.card_id:
            groups[-1][1].append(target)
        else:
            groups.append((target.card_id, [target]))
    return groups
