"""Fishing rods: the shop's rods, Leo's buying ladder and the shop / gear
page readings for 自动买钓竿并装备.

Leo 2026-12-11: 「釣魚幣到一定數量時選擇購買對應釣竿並裝備 1,000釣魚竿選擇
萬能竿 5,000釣魚竿選擇高功能竿 12,500經典竿 50,000二選一」「50,000 釣魚竿選擇
泰坦拖網 命運之線 讓用戶選」「用戶本來就有更好的釣竿了 就不要去買平級和低級的」.

Names, prices and stats: browndust2-db.souseha.com/tw/fishing/rods, the 简中
names and all stats read in the 4K clone's shop / 钓鱼包 (diag fishing-1209
rodshop/, 15 of 15 the same).  Prices are in the fishing scene's silver
coins (幸運銀幣, Leo's 釣魚幣).

Shop (scene key T): 购买 tab, a grid of 4 columns (4 rows on Leo's 4K 简中
client, 5 on a 繁中 one in a video with the monthly 金币 / 强化粉末 / 装饰币
cells first); each cell: picture, name, then the price (an unowned rod) or
「购买成功」 (简中) / 「購買完成」 (繁中) when owned, then the limit
「各账号限量1次 1／1」 / 「每個帳戶限1次 0／1」.  Clicking an owned rod only
toasts 「购买次数已达上限，无法继续购买。」.  An unowned rod's buy box (Leo's
video picture 2026-12-19, 繁中 泰坦拖網) is the bait's box: name top left,
stats, 「1個 ◎ 50,000」, MIN / -10 / +10 / MAX, 「可購買1個」 and 購買 (1254,734),
X (1420,325).  A purchase is pressed only when the box shows the rod's name
and 「1个 <its price>」.

OCR of a 繁中 client goes through src/utils/game_text (OpenCC t2s), so a 繁中
name reaches here simplified (泰坦拖網 → 泰坦拖网): each rod also answers to
that form.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.utils.chinese import to_simplified
from src.utils.ocr_utils import normalize_ocr_text


@dataclass(frozen=True)
class Rod:
    id: str
    tw: str
    cn: str
    price: int | None  # silver; None: not sold (the first rod)
    stamina: int
    strength: int
    level: int  # better = higher; the same price is the same level

    @property
    def names(self) -> tuple[str, ...]:
        return (self.cn, self.tw, to_simplified(self.tw))


# The 20,000 rods (巨型拋竿, 幸運木釣竿) have base stats below the 12,500 ones
# (the guide Leo linked): they rank between 5,000 and 12,500, so owning one
# does not stop the 12,500 經典竿 being bought.
RODS: tuple[Rod, ...] = (
    Rod("rod_old", "舊釣竿", "旧鱼竿", None, 0, 0, 0),
    Rod("rod_breath_control", "調節呼吸", "调息", 1000, 6, 0, 1000),
    Rod("rod_awakening", "覺醒", "觉醒", 5000, 8, 1, 5000),
    Rod("rod_selfless", "無我", "忘我", 12500, 10, 2, 12500),
    Rod("rod_steel_awl", "鋼鐵錐", "钢锥", 1000, 0, 1, 1000),
    Rod("rod_drill_lance", "鑽入式長槍", "破甲矛钩", 5000, 1, 6, 5000),
    Rod("rod_obsidian_wedge", "黑曜石楔子", "黑曜之楔", 12500, 1, 10, 12500),
    Rod("rod_all_purpose", "萬能竿", "通用款", 1000, 1, 0, 1000),
    Rod("rod_high_performance", "高功能竿", "高性能款", 5000, 2, 3, 5000),
    Rod("rod_classic", "經典竿", "典藏款", 12500, 3, 6, 12500),
    Rod("rod_giant_caster", "巨型拋竿", "巨物投手", 20000, 2, 4, 10000),
    Rod("rod_titan_trawl", "泰坦拖網", "泰坦征服者", 50000, 6, 20, 50000),
    Rod("rod_lucky_wood", "幸運木釣竿", "幸运木鱼竿", 20000, 2, 4, 10000),
    Rod("rod_thread_of_fate", "命運之線", "命运之丝", 50000, 6, 20, 50000),
    Rod("rod_masterpiece", "至尊", "大师之作", 750000, 12, 40, 750000),
)
BY_ID = {rod.id: rod for rod in RODS}

# Leo's ladder (12-11): one rod per price, the balanced one by default; the
# 50,000 one the user's pick.  12-19 「每個檔位也可以選擇要不要買」「那你其他檔位的
# 不能選嗎」: each tier has a switch and a pick among its rods.  (The 20,000
# rods are weaker than the 12,500 ones: not a tier.)
TIER_PRICES = (1000, 5000, 12500, 50000)
TIER_CHOICES = {
    1000: ("rod_all_purpose", "rod_breath_control", "rod_steel_awl"),
    5000: ("rod_high_performance", "rod_awakening", "rod_drill_lance"),
    12500: ("rod_classic", "rod_selfless", "rod_obsidian_wedge"),
    50000: ("rod_thread_of_fate", "rod_titan_trawl"),
}


def choice_id(price: int, name: str) -> str:
    """The rod of tier ``price`` a setting names (简中 / 繁中 name or id);
    the tier's first (balanced) rod when it names none of them."""
    for rod_id in TIER_CHOICES[price]:
        if name == rod_id or name in BY_ID[rod_id].names:
            return rod_id
    return TIER_CHOICES[price][0]


def rod_named(text: str) -> Rod | None:
    """The rod whose name (简中 or 繁中) the text is, longest name first so
    「幸运木鱼竿」 is not 「旧鱼竿」-ish and 「通用款」 not inside another."""
    clean = normalize_ocr_text(text or "")
    if not clean:
        return None
    best = None
    for rod in RODS:
        for name in rod.names:
            key = normalize_ocr_text(name)
            if key and key in clean and (best is None or len(key) > best[0]):
                best = (len(key), rod)
    return None if best is None else best[1]


def best_owned_level(owned: set[str]) -> int:
    return max((BY_ID[i].level for i in owned if i in BY_ID), default=0)


def _open(owned: set[str], wanted) -> list[Rod]:
    best = best_owned_level(owned)
    return [r for r in wanted if r.id not in owned and r.level > best and r.price is not None]


def pick(owned: set[str], silver: int | None, wanted) -> Rod | None:
    """Of the ``wanted`` rods (one per switched-on tier), the dearest one the
    silver pays for that is above every owned rod's level (never the same
    level or lower); None when none."""
    if silver is None:
        return None
    choices = [r for r in _open(owned, wanted) if r.price <= silver]
    return max(choices, key=lambda r: r.level) if choices else None


def cheapest_wanted(owned: set[str], wanted) -> int | None:
    """The least silver that could buy one of the ``wanted`` rods above ``owned``."""
    prices = [r.price for r in _open(owned, wanted)]
    return min(prices) if prices else None


# Every rod the shop sells up to 50,000 has a cell in both clients' shops
# (4K 简中 12-11, 繁中 video 12-19); 至尊 (750,000) is missing from the video's.
SURE_IN_SHOP = tuple(r.id for r in RODS if r.price is not None and r.price <= 50000)


# ---- shop -----------------------------------------------------------------

# All cells: 4 rows on the 4K (names at y 250-580), a 5th on the 繁中 one in
# Leo's video (命運之線 at y ~695).
SHOP_GRID_ROI = (370, 240, 1320, 560)
CELL_OFFSET = (-48, 47)  # the picture's centre from the name's left-top-ish box (click there)
OWNED_WORDS = ("购买成功", "購買成功", "购买完成", "購買完成")
LIMIT_FULL = re.compile(r"[1１]\s*[／/]\s*[1１]")
PRICE = re.compile(r"^\D{0,2}(\d{1,3}(?:[,，.]\d{3})+|\d{3,7})$")
SILVER_ROI = (1540, 26, 200, 52)  # 「3,174,755」 top right of the shop (x 1568-1718 on the 4K)
OWNED_TOAST_WORDS = ("购买次数已达上限", "購買次數已達上限")


@dataclass
class ShopCell:
    rod: Rod
    owned: bool | None  # None: the line under the name did not read
    price: int | None
    x: float  # where to click (the picture)
    y: float


def _xy(box) -> tuple[float, float, float, float]:
    return (float(getattr(box, "x", 0)), float(getattr(box, "y", 0)), float(getattr(box, "width", 0)), float(getattr(box, "height", 0)))


def price_of(text: str) -> int | None:
    found = PRICE.match(normalize_ocr_text(text or "").replace(" ", ""))
    if not found:
        return None
    return int(re.sub(r"\D", "", found.group(1)))


def shop_cells(boxes) -> list[ShopCell]:
    """Each rod cell of the 购买 tab from its OCR boxes: the name box, and the
    box(es) just under it (within the cell's 330 x 90 to the right / below)."""
    out: list[ShopCell] = []
    seen: set[str] = set()
    for box in boxes:
        rod = rod_named(getattr(box, "name", ""))
        if rod is None or rod.price is None or rod.id in seen:
            continue
        x, y, w, h = _xy(box)
        under = []
        for other in boxes:
            if other is box:
                continue
            ox, oy, _ow, _oh = _xy(other)
            if x - 30 <= ox <= x + 250 and y + h * 0.5 < oy <= y + 85:
                under.append((oy, normalize_ocr_text(getattr(other, "name", ""))))
        under.sort()
        texts = [t for _y, t in under]
        joined = " ".join(texts)
        owned = None
        price = None
        if any(normalize_ocr_text(w) in joined for w in OWNED_WORDS):
            owned = True
        else:
            for text in texts:
                price = price_of(text)
                if price is not None:
                    break
            if price is not None and not LIMIT_FULL.search(joined):
                owned = False
        seen.add(rod.id)
        out.append(ShopCell(rod, owned, price, x + CELL_OFFSET[0], y + CELL_OFFSET[1]))
    return out


def silver_of(text: str) -> int | None:
    """「3,174,755」 → 3174755 (the shop's top-right coins)."""
    numbers = re.findall(r"\d[\d,，.]*", (text or "").replace(" ", ""))
    best = None
    for number in numbers:
        digits = re.sub(r"\D", "", number)
        if digits and (best is None or len(digits) > len(best)):
            best = digits
    return int(best) if best else None


# ---- 钓鱼包 > 渔具 (equip) ---------------------------------------------------

GEAR_TAB_POINT = (172, 248)
# The bag's 鱼 tab above it (its label 「鱼」 at (216,125) on the 4K; the
# shop's tabs sit at the same x, 出售 at (172,138)).
FISH_TAB_POINT = (172, 138)
GEAR_ROI = (840, 140, 870, 910)  # the cards
CARD_NAME_DY = 149  # the name is this far under the card's top
CARD_SIZE = (162, 396)
CHANGE_POINT = (724, 498)
CHANGE_WORDS = ("更换",)
WORN_WORDS = ("穿戴中",)
GEAR_SCROLL_POINT = (1270, 600)
GEAR_SCROLL_NOTCHES = 10


def gear_cards(boxes) -> dict[str, tuple[float, float]]:
    """Rod id → the card name's centre on the 渔具 page."""
    out: dict[str, tuple[float, float]] = {}
    for box in boxes:
        rod = rod_named(getattr(box, "name", ""))
        if rod is None or rod.id in out:
            continue
        x, y, w, h = _xy(box)
        out[rod.id] = (x + w / 2, y + h / 2)
    return out


def worn_rod(boxes) -> str | None:
    """The rod whose card carries 「穿戴中」 (the badge sits at the card's top
    left, its name ~149 px under it, within the card's width)."""
    cards = gear_cards(boxes)
    for box in boxes:
        if not any(normalize_ocr_text(w) in normalize_ocr_text(getattr(box, "name", "")) for w in WORN_WORDS):
            continue
        bx, by, bw, bh = _xy(box)
        for rod_id, (cx, cy) in cards.items():
            if bx - 20 <= cx <= bx + CARD_SIZE[0] + 20 and 80 <= cy - by <= 200:
                return rod_id
    return None
