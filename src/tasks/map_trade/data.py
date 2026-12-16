from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.utils.calibration import FHD_1080

# User-calibrated favorite-button centers. The source listed each point label below
# its coordinates, so the entries are reordered here by point number. Keep these as
# ratios derived from the supplied 1920x1080 reference points so runtime clicks scale
# with the game client. The shop currently has 15 favorite-button positions.
SHOP_FAVORITE_POINTS: dict[int, tuple[float, float]] = {
    1: (580 / FHD_1080.width, 140 / FHD_1080.height),
    2: (913 / FHD_1080.width, 141 / FHD_1080.height),
    3: (1244 / FHD_1080.width, 140 / FHD_1080.height),
    4: (1576 / FHD_1080.width, 140 / FHD_1080.height),
    5: (581 / FHD_1080.width, 250 / FHD_1080.height),
    6: (912 / FHD_1080.width, 251 / FHD_1080.height),
    7: (1244 / FHD_1080.width, 250 / FHD_1080.height),
    8: (1575 / FHD_1080.width, 250 / FHD_1080.height),
    9: (580 / FHD_1080.width, 359 / FHD_1080.height),
    10: (912 / FHD_1080.width, 362 / FHD_1080.height),
    11: (1243 / FHD_1080.width, 360 / FHD_1080.height),
    12: (1576 / FHD_1080.width, 360 / FHD_1080.height),
    13: (580 / FHD_1080.width, 469 / FHD_1080.height),
    14: (913 / FHD_1080.width, 470 / FHD_1080.height),
    15: (1244 / FHD_1080.width, 471 / FHD_1080.height),
}

# Gray-star positions that must remain unfavorited for each cartridge. Keys use
# the established S=story, R=character, and E=event numbering; an empty set means
# every detected product star on that cartridge should be favorited. These values
# follow the latest supplied position calibration. Event cartridges retain their
# actual numbers (1, 2, 3, 5, 7).
SHOP_UNFAVORITED_POINTS: dict[str, frozenset[int]] = {
    "S1": frozenset({6}),
    "S2": frozenset({1}),
    "S3": frozenset({8, 9, 12, 13}),
    "S4": frozenset({3, 4, 11, 12, 13}),
    "S5": frozenset({2, 4, 8}),
    "S6": frozenset({8, 9}),
    "S7": frozenset({5, 9}),
    "S8": frozenset({3, 4, 9, 10, 11, 12}),
    "S9": frozenset({1, 2, 3, 4, 5, 6, 7, 8}),
    "S10": frozenset({2, 3, 4, 5, 9, 12}),
    "S11": frozenset({9}),
    "S12": frozenset({3, 4, 6, 11, 12, 13}),
    "S13": frozenset({7, 8, 9, 11, 12, 13}),
    "S14": frozenset({2, 3, 4, 5, 9, 11, 12}),
    "S15": frozenset({1, 8, 9}),
    "S16": frozenset({7, 9, 10}),
    "S17": frozenset({2, 8, 9, 10}),
    "S18": frozenset({2, 9}),
    "S19": frozenset({3, 8, 9}),
    "R1": frozenset(),
    "R2": frozenset({4}),
    "R3": frozenset({3, 10}),
    "R4": frozenset(),
    "R5": frozenset({3, 7, 8, 9, 11}),
    "R6": frozenset({3, 7, 8, 9, 11}),
    "R7": frozenset({4}),
    "E1": frozenset(),
    "E2": frozenset({4}),
    "E3": frozenset({3, 8, 10}),
    "E5": frozenset({4}),
    "E7": frozenset({5}),
}

# Favourited goods a player may drop once the bag clearly holds more than
# cooking needs: Leo's trade sheet of 2026-11-19 (「對跑圖+跑商的玩家 購買優化
# 事項」: 高價的 蘑菇、蝦仁、雞胸肉袋), slots checked on Leo's 繁中 shop
# screenshots of the same day.  蘑菇 and 雞胸肉袋 on 剧情卡带 13 and 角色卡带 7
# are already left unfavourited above.
SHOP_SPARE_FAVORITE_POINTS: dict[str, frozenset[int]] = {
    "S3": frozenset({3, 7}),  # 淡水虾, 蘑菇
    "S13": frozenset({3}),  # 淡水虾
    "S16": frozenset({1}),  # 淡水虾
    "R1": frozenset({4}),  # 袋装鸡胸肉
}

# How many goods each cartridge sells, numbered row by row and four to a row
# like SHOP_FAVORITE_POINTS.  Counted on the same favourites chart the table
# above follows; the 跑商 page draws its 收藏清单 (which cells to favourite)
# from the two tables together.
# Leo 2026-11-14: 活动卡带 2 and 5 sell seven goods (second row has three), not
# eight: the chart drew a lit eighth cell that is not in the shop.
SHOP_PRODUCT_COUNTS: dict[str, int] = {
    "S1": 7,
    "S2": 8,
    "S3": 13,
    "S4": 13,
    "S5": 8,
    "S6": 9,
    "S7": 9,
    "S8": 13,
    "S9": 8,
    "S10": 12,
    "S11": 10,
    "S12": 15,
    "S13": 13,
    "S14": 12,
    "S15": 9,
    "S16": 10,
    "S17": 10,
    "S18": 9,
    "S19": 9,
    "R1": 7,
    "R2": 8,
    "R3": 10,
    "R4": 8,
    "R5": 11,
    "R6": 11,
    "R7": 7,
    "E1": 7,
    "E2": 7,
    "E3": 10,
    "E5": 7,
    "E7": 8,
}


@dataclass(frozen=True)
class ShopPurchaseReference:
    """Local cartridge and favorite-button calibration used by the buy flow."""

    shop_id: str
    label: str
    cartridge_templates: tuple[str, ...]
    unfavorited_points: tuple[tuple[int, tuple[float, float]], ...]
    # Every crop the list can be matched against: the 简中 one first, then the
    # 繁中 client's (its name text differs).  The client's own set is used
    # (trader_cartridge.shop_cartridge_templates_for_client).
    match_templates: tuple[str, ...] = ()

    @property
    def unfavorited_slots(self) -> frozenset[int]:
        return frozenset(slot for slot, _point in self.unfavorited_points)


@dataclass(frozen=True)
class ShopCartridgePage:
    """One shop cartridge viewport and the wheel steps needed to reach it."""

    page_number: int
    scroll_down_from_previous: int
    shop_ids: tuple[str, ...]
    confirmation_shop_ids: tuple[str, ...]


@dataclass(frozen=True)
class ShopCartridgeBrightnessCalibration:
    """Selected/unselected brightness calibration from the supplied S1 crops."""

    normal_template: str
    unselected_template: str
    foreground_min_gray: int
    unselected_reference_ratio: float
    selected_brightness_threshold: float

    def is_selected(self, brightness_ratio: float) -> bool:
        return float(brightness_ratio) >= self.selected_brightness_threshold


# Shop labels follow the cartridge numbers shown in the shop UI. Event cartridges
# retain the non-contiguous numbers 1, 2, 3, 5, and 7 from the supplied screenshots.
SHOP_CARTRIDGE_LABELS: dict[str, str] = {
    "S1": "剧情游戏卡1 血骑士",
    "S2": "剧情游戏卡2 苍蓝魔女",
    "S3": "剧情游戏卡3 迷雾神射手",
    "S4": "剧情游戏卡4 眼镜与猫",
    "S5": "剧情游戏卡5 沙漠之花",
    "S6": "剧情游戏卡6 异教塔",
    "S7": "剧情游戏卡7 愤怒天使",
    "S8": "剧情游戏卡8 血之狂想曲",
    "S9": "剧情游戏卡9 铁假面",
    "S10": "剧情游戏卡10 霍尔蒙克斯",
    "S11": "剧情游戏卡11 虚假游戏",
    "S12": "剧情游戏卡12 黑羽毛",
    "S13": "剧情游戏卡13 雪之歌",
    "S14": "剧情游戏卡14 神圣审判",
    "S15": "剧情游戏卡15 复仇的誓言",
    "S16": "剧情游戏卡16 三国同盟",
    "S17": "剧情游戏卡17 试炼之路",
    "S18": "剧情游戏卡18 救赎",
    "S19": "剧情游戏卡19 被遗忘的战争",
    "R1": "角色游戏卡1 杰登之门",
    "R2": "角色游戏卡2 火晶片",
    "R3": "角色游戏卡3 美丽无望",
    "R4": "角色游戏卡4 大逃脱",
    "R5": "角色游戏卡5 鲁的迷宫",
    "R6": "角色游戏卡6 御剑传",
    "R7": "角色游戏卡7 合约之战",
    # 2026-12-03 game update: the 活动 cartridges are character ones now;
    # the shop list shows them as 角色游戏卡13-17 right under 角色游戏卡7
    # (解放版 live frame 12-03).  The ids stay E1..E7 (price list, records).
    "E1": "角色游戏卡13 夏日骑士",
    "E2": "角色游戏卡14 恶梦之冬",
    "E3": "角色游戏卡15 海滨天使",
    "E5": "角色游戏卡16 记忆边缘",
    "E7": "角色游戏卡17 戏水女王",
}


def _shop_cartridge_templates(shop_id: str) -> tuple[str, ...]:
    category = {"S": "story", "R": "character", "E": "event"}[shop_id[0]]
    number = int(shop_id[1:])
    normal = f"shop/cartridges/{category}_cartridge_{number:02d}.png"
    if shop_id == "S1":
        return normal, "shop/cartridges/story_cartridge_01_dimmed.png"
    return (normal,)


# The crops hold the cartridge's name, and the 繁中 client's names differ: on
# 10-24 角色游戏卡 2/3 scored about 0.69 (under the candidate floor) and
# 剧情游戏卡 7 0.779 with a 0.015 margin.  Every cartridge has a 繁中 crop
# beside the 简中 one as ``<name>_zh_tw.png``, cut at the same framing.
SHOP_TW_TEMPLATE_IDS = frozenset(SHOP_CARTRIDGE_LABELS)


_TEMPLATE_DIR = Path(__file__).resolve().parents[3] / "recognition-assets" / "template-assets"


def _shop_match_templates(shop_id: str) -> tuple[str, ...]:
    normal = _shop_cartridge_templates(shop_id)[0]
    tw = normal.replace(".png", "_zh_tw.png")
    if shop_id in SHOP_TW_TEMPLATE_IDS and (_TEMPLATE_DIR / tw).is_file():
        return normal, tw
    return (normal,)


# This is the self-contained local purchase reference. Each cartridge points to
# its local tab template and to the exact gray-star slots/relative coordinates that
# must remain unfavorited. It deliberately does not depend on OCR product names or
# the online highest-price calendar.
SHOP_PURCHASE_REFERENCES: dict[str, ShopPurchaseReference] = {
    shop_id: ShopPurchaseReference(
        shop_id=shop_id,
        label=SHOP_CARTRIDGE_LABELS[shop_id],
        cartridge_templates=_shop_cartridge_templates(shop_id),
        match_templates=_shop_match_templates(shop_id),
        unfavorited_points=tuple(
            (slot, SHOP_FAVORITE_POINTS[slot])
            for slot in sorted(SHOP_UNFAVORITED_POINTS[shop_id])
        ),
    )
    for shop_id in SHOP_CARTRIDGE_LABELS
}


# The normal and dimmed S1 crops align at the same scale with ~0.994 structural
# correlation. On foreground pixels whose normal gray value is at least 50, the
# unselected crop measures about 0.50 of the normal brightness. A midpoint threshold
# of 0.75 keeps the two supplied states well separated.
SHOP_CARTRIDGE_BRIGHTNESS = ShopCartridgeBrightnessCalibration(
    normal_template="shop/cartridges/story_cartridge_01.png",
    unselected_template="shop/cartridges/story_cartridge_01_dimmed.png",
    foreground_min_gray=50,
    unselected_reference_ratio=0.50,
    selected_brightness_threshold=0.75,
)


# The shop cartridge list starts at page 1. Repeated one-notch downward wheel
# events reach the following viewports in order: 9 steps, 10 steps, then 1 step.
# These four viewports cover every cartridge in the local purchase reference.
SHOP_CARTRIDGE_PAGES: tuple[ShopCartridgePage, ...] = (
    ShopCartridgePage(
        page_number=1,
        scroll_down_from_previous=0,
        shop_ids=tuple(f"S{number}" for number in range(1, 11)),
        confirmation_shop_ids=("S1",),
    ),
    ShopCartridgePage(
        page_number=2,
        scroll_down_from_previous=9,
        shop_ids=(*tuple(f"S{number}" for number in range(11, 20)), "R1"),
        confirmation_shop_ids=("R1", "S11"),
    ),
    ShopCartridgePage(
        page_number=3,
        scroll_down_from_previous=10,
        shop_ids=(
            *tuple(f"R{number}" for number in range(2, 8)),
            "E1",
            "E2",
            "E3",
            "E5",
        ),
        # R7 rather than E5 (角色游戏卡16 now): on 12-03 the E crops still held
        # the old grey 「活动游戏卡」 cartridge, so E5 was never seen (解放版
        # live 12-03).  They were cut again from the blue 角色游戏卡13-17 rows
        # on 12-16 (2K 维生素B浓缩液 not sold, 「找不到夏日骑士」); the page
        # check keeps R2/R7, and the target itself also counts.
        confirmation_shop_ids=("R2", "R7"),
    ),
    ShopCartridgePage(
        page_number=4,
        scroll_down_from_previous=1,
        shop_ids=("E7",),
        confirmation_shop_ids=("E7",),
    ),
)

# 2026-12-03: character cartridges 13-17 are the old 活动 shops (E ids).
SHOP_CHARACTER_EVENT_IDS: dict[str, str] = {"R13": "E1", "R14": "E2", "R15": "E3", "R16": "E5", "R17": "E7"}

# 商店卡带列表从上到下为剧情→角色→活动递增，与分页表顺序一致；出售会话按
# 此行号（从 0 起）估算滚动距离，一格滚轮约移动一行。
SHOP_CARTRIDGE_ORDER: tuple[str, ...] = tuple(
    shop_id for page in SHOP_CARTRIDGE_PAGES for shop_id in page.shop_ids
)
SHOP_CARTRIDGE_ROW_INDEX: dict[str, int] = {
    shop_id: index for index, shop_id in enumerate(SHOP_CARTRIDGE_ORDER)
}
SHOP_CARTRIDGE_PAGE_INDEX: dict[str, int] = {
    shop_id: page_index
    for page_index, page in enumerate(SHOP_CARTRIDGE_PAGES)
    for shop_id in page.shop_ids
}


def shop_purchase_reference(shop: str) -> ShopPurchaseReference:
    """Return a local reference for either ``S1`` or a label such as ``S1:血骑士``."""

    shop_id = str(shop).strip().split(":", 1)[0].upper()
    try:
        return SHOP_PURCHASE_REFERENCES[shop_id]
    except KeyError as exc:
        raise KeyError(f"未知商品卡带：{shop}") from exc

ITEM_ALIASES: dict[str, tuple[str, ...]] = {
    "姜黄": ("姜黃", "薑黄", "薑黃"),
    "蜂蜜黄油杏仁": ("蜂蜜奶油杏仁", "Honey Butter Almond"),
    "炸三文鱼便当": ("炸鲑鱼便当", "Salmon Cutlet Lunchbox"),
    "卢戈山参烤串": ("卢戈烤山参串", "Lugo Ginseng Grilled Skewer"),
    "闪闪铁板虾": ("闪耀西班牙蒜味虾", "Shiny Gambas", "Sparkling Griddle Shrimp"),
    "透明沙拉": ("透明化沙拉", "Transparent Salad"),
    "地狱火紫菜包饭": ("地狱火海苔饭卷", "Fire of Hell Kimbab"),
    "巧克力鸡尾酒": ("Chocolat Cocktail",),
    "鱼子酱蛋包饭": ("Caviar Omelette",),
    # The 繁中 client names it 糖 (one character: the word table leaves it).
    "白糖": ("糖",),
}
