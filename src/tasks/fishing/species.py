"""The 84 fish of the game, and which one a result card shows.

For 自动补图鉴 (dex.py): which missing fish a catch was.

The table and the pictures (assets/fishing/species/NN.webp) are BD2DB's
(browndust2-db.souseha.com/tw/fishing): the 简中 name, the 繁中 name, which of
scene.SPOTS it lives in (each fish in one only), how many shells (1 一般,
2 稀有, 3 传说) and whether it only comes by day or by night.

A card is told two ways: the name beside the picture (「锯鲨 x1」), then the
picture itself.  Measured on 659 real cards of both clients (diag/fishing-1209,
rounds 3-6, 72 of the 84 fish): 585 told by both and never two different fish,
19 with a character misread (宽鳍鱲, 天空鲂鮄 ...) by the picture alone, 23 by
the name alone; the other 32 were taken while the card was still growing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from src.utils import game_text
from src.utils.game_text_en import fold
from src.utils.image_utils import template_match_response

PICTURE_DIR = Path(__file__).resolve().parents[3] / "assets" / "fishing" / "species"
DAY, NIGHT = "day", "night"


@dataclass(frozen=True)
class Fish:
    number: int  # the game's icon_fishing_fish_NNN
    name: str  # 简中
    name_tw: str
    spot: int  # index in scene.SPOTS
    shells: int
    when: str  # "", DAY or NIGHT

    @property
    def picture(self) -> Path:
        return PICTURE_DIR / f"{self.number:02d}.webp"


FISH = tuple(
    Fish(*row)
    for row in (
        (1, "鲤鱼", "鯉魚", 0, 1, ""),
        (2, "食人鱼", "食人魚", 0, 1, ""),
        (3, "宽鳍鱲", "平頜鱲", 0, 1, ""),
        (4, "鲶鱼", "鯰魚", 0, 1, ""),
        (5, "北方狗鱼", "小梭魚", 0, 1, "day"),
        (6, "突眼金鱼", "龍睛金魚", 0, 1, ""),
        (7, "太阳鱼", "瓜仁太陽魚", 0, 1, "night"),
        (8, "大口黑鲈", "大口黑鱸", 0, 1, "day"),
        (9, "虹鳟", "虹鱒", 0, 1, ""),
        (10, "黑鱼", "蛇頭魚", 0, 2, "night"),
        (11, "鲟鱼", "鱘魚", 0, 2, "night"),
        (12, "龙鱼", "龍魚", 0, 2, "day"),
        (13, "内萨", "內薩", 0, 3, "day"),
        (14, "巨骨舌鱼", "巨骨舌魚", 0, 3, "night"),
        (15, "鲈鱼", "鱸魚", 1, 1, ""),
        (16, "海马", "海馬", 1, 1, ""),
        (17, "小丑鱼", "小丑魚", 1, 1, ""),
        (18, "蓝刺尾鱼", "藍刺尾魚", 1, 1, ""),
        (19, "鰤鱼", "青甘魚", 1, 1, ""),
        (20, "叶海龙", "葉形海龍", 1, 1, "day"),
        (21, "石鲷", "條石鯛", 1, 1, "night"),
        (22, "刺豚", "氣球魚", 1, 1, ""),
        (23, "锤头鲨", "錘頭雙髻鯊", 1, 1, "night"),
        (24, "海龟", "海龜", 1, 2, "day"),
        (25, "波纹唇鱼", "拿破崙魚", 1, 2, "day"),
        (26, "腔棘鱼", "腔棘魚", 1, 2, "night"),
        (27, "奥蕾亚", "奧芮雅", 1, 3, "day"),
        (28, "蟹妈妈幼崽", "幼年螃蟹媽媽", 1, 3, "night"),
        (29, "柳叶鱼", "毛鱗魚", 2, 1, ""),
        (30, "太平洋鲱", "鯡魚", 2, 1, ""),
        (31, "鳕鱼", "大頭鱈", 2, 1, ""),
        (32, "林延寿鱼", "花魚", 2, 1, ""),
        (33, "北太平洋海星", "多棘海盤車", 2, 1, ""),
        (34, "鲑鱼", "鮭魚", 2, 1, "day"),
        (35, "明太鱼", "黃線狹鱈", 2, 1, ""),
        (36, "狼鱼", "狼鰻", 2, 1, "night"),
        (37, "马尔玛红点鲑", "花羔紅點鮭", 2, 1, "day"),
        (38, "七鳃鳗", "七星鰻", 2, 2, "night"),
        (39, "裸海蝶", "裸海蝶", 2, 2, "day"),
        (40, "石蟹", "帝王蟹", 2, 2, "night"),
        (41, "弗罗斯特", "弗洛斯特", 2, 3, "day"),
        (42, "格陵兰睡鲨", "格陵蘭鯊", 2, 3, "night"),
        (43, "鳀鱼", "鯷魚", 3, 1, ""),
        (44, "翻车鱼", "翻車魚", 3, 1, ""),
        (45, "黑带刺水母", "海刺水母", 3, 1, ""),
        (46, "蓝鳍金枪鱼", "太平洋黑鮪", 3, 1, "night"),
        (47, "鲯鳅", "鬼頭刀", 3, 1, "day"),
        (48, "青花鱼", "鯖魚", 3, 1, ""),
        (49, "蓝枪鱼", "旗魚", 3, 1, "night"),
        (50, "水滴鱼", "水滴魚", 3, 1, ""),
        (51, "大白鲨", "大白鯊", 3, 2, "day"),
        (52, "黄安康鱼", "深海鮟鱇", 3, 2, "night"),
        (53, "桶眼鱼", "桶眼魚", 3, 2, "night"),
        (54, "无鳍豚", "江豚", 3, 2, "day"),
        (55, "布拉德", "布拉德", 3, 3, "night"),
        (56, "鲸鲨", "鯨鯊", 3, 3, "day"),
        (57, "斗鱼", "鬥魚", 4, 1, ""),
        (58, "鹦鹉螺", "鸚鵡螺", 4, 1, ""),
        (59, "蓝龙海神鳃", "海蛞蝓", 4, 1, ""),
        (60, "神仙鱼", "天使魚", 4, 1, "day"),
        (61, "罗汉鱼", "花羅漢", 4, 1, "night"),
        (62, "鲳鱼", "銀鯧", 4, 1, ""),
        (63, "蝴蝶鱼", "蝶魚", 4, 1, ""),
        (64, "鸳鸯鱼", "七彩麒麟魚", 4, 1, "day"),
        (65, "锯鲨", "鋸鯊", 4, 2, "day"),
        (66, "狮子鱼", "獅子魚", 4, 2, "day"),
        (67, "魔鬼鱼", "鬼蝠魟", 4, 2, "night"),
        (68, "丝带鳗", "彩帶鰻", 4, 2, "night"),
        (69, "独角鲸", "大獨角鯨", 4, 3, ""),
        (70, "罗泽亚", "羅澤亞", 4, 3, "day"),
        (71, "艾里斯", "艾里斯", 4, 3, "night"),
        (72, "棉云鲫鱼", "棉雲鯽魚", 5, 1, "day"),
        (73, "云雾章鱼", "雲霧章魚", 5, 1, ""),
        (74, "飞鱼", "飛魚", 5, 1, ""),
        (75, "红绿灯鱼", "霓虹脂鯉", 5, 1, ""),
        (76, "星尘沙丁鱼", "星塵沙丁魚", 5, 1, "night"),
        (77, "天空雀鳝", "天空鮠魚", 5, 1, "day"),
        (78, "天空鲂鮄", "天空角魚", 5, 1, ""),
        (79, "银河水母", "銀河水母", 5, 2, "night"),
        (80, "雷鳗鱼", "雷鳴鰻魚", 5, 2, ""),
        (81, "云旗鱼", "雲朵旗魚", 5, 2, ""),
        (82, "银色天空海豚", "銀光天空海豚", 5, 2, ""),
        (83, "弗拉维亚", "芙拉薇亞", 5, 3, "day"),
        (84, "布兰什", "布蘭琪", 5, 3, "night"),
    )
)

# The result card, 1920x1080: the picture's tile is 76 px at (796, 112), the
# name at (880, 132), the size under it.  The card grows out of the middle
# for a moment, so an early look shows it small and pale: look again.
NAME_ROI = (780, 60, 640, 190)
PICTURE_ROI = (774, 90, 120, 120)
PICTURE_SIZE = 88  # how big BD2DB's square is drawn on the card
# 604 full-grown cards: their own fish 0.82-0.99 (the tiny 裸海蝶 0.72: its name
# tells it), any other fish at least 0.11 below.
PICTURE_MIN = 0.80
PICTURE_LEAD = 0.06


# The English client's names, in the order of FISH (BD2DB's, 2026-12-23).
NAMES_EN = (
    "Carp", "Piranha", "Minnow", "Catfish", "Pike", "Telescope Goldfish", "Pumpkinseed Sunfish",
    "Largemouth Bass", "Rainbow Trout", "Snakehead", "Sturgeon", "Arowana", "Nessa", "Arapaima", "Sea Bass",
    "Seahorse", "Clownfish", "Blue Tang", "Yellowtail", "Leafy Seadragon", "Barred Knifejaw", "Puffer Fish",
    "Hammerhead Shark", "Sea Turtle", "Napoleon Fish", "Coelacanth", "Aurea", "Crab Mother Baby", "Capelin",
    "Herring", "Cod", "Okhotsk Atka Mackerel", "Northern Pacific Seastar", "Salmon", "Alaska Pollock",
    "Wolffish", "Dolly Varden Trout", "Lamprey", "Sea Angel", "King Crab", "Frost", "Greenland Shark",
    "Anchovy", "Ocean Sunfish", "Sea Nettle Jellyfish", "Bluefin Tuna", "Mahi-Mahi", "Mackerel",
    "Blue Marlin", "Blobfish", "Great White Shark", "Football Fish", "Barreleye", "Finless Porpoise", "Blood",
    "Whale Shark", "Betta", "Chambered Nautilus", "Blue Dragon Sea Slug", "Angelfish", "Flowerhorn",
    "Pomfret", "Butterflyfish", "Mandarinfish", "Saw Shark", "Lionfish", "Manta Ray", "Ribbon Eel", "Narwhal",
    "Rosia", "Aris", "Cotton Cloud Crucian Carp", "Misty Octopus", "Flying Fish", "Neon Tetra",
    "Stardust Sardine", "Sky Gar", "Sky Gurnard", "Milky Way Jellyfish", "Thunder Eel", "Cloud Sailfish",
    "Silver Sky Dolphin", "Flavia", "Blanche",
)


def in_spot(spot: int) -> tuple[Fish, ...]:
    return tuple(fish for fish in FISH if fish.spot == spot)


@lru_cache(maxsize=1)
def _words() -> tuple[tuple[str, Fish], ...]:
    """Every name as the tool reads it on either client, longest first
    (云旗鱼 before 旗鱼)."""
    words = {}
    for fish in FISH:
        for word in (
            fish.name,
            game_text.to_tool_text(fish.name, False),
            game_text.to_tool_text(fish.name_tw, True),
            game_text.to_tool_text(fish.name_tw, False),
        ):
            words.setdefault(word, fish)
    return tuple(sorted(words.items(), key=lambda pair: -len(pair[0])))


@lru_cache(maxsize=1)
def _words_en() -> dict[str, Fish]:
    """The English names, as ``game_text_en.fold`` leaves them."""
    words = {fold(name): fish for name, fish in zip(NAMES_EN, FISH)}
    # Salmon is 跑商's 三文鱼 as well: that is what the text comes as.
    words["三文鱼"] = words[fold("Salmon")]
    return words


def by_name(texts) -> Fish | None:
    """The fish one of the card's lines names, whole: 「鱼 x1」 or a name with
    a wrong character is no answer (one character tells 鲤鱼 from 鲶鱼)."""
    for text in texts:
        line = re.sub(r"\s+", "", str(text or ""))
        line = re.sub(r"[xX×*]\d*$", "", line)
        for word, fish in _words():
            if line == word:
                return fish
        # 「Flying Fish x1」: the count's 1 may come as an l.
        english = _words_en().get(fold(re.sub(r"[xX×*][\dIl|]*$", "", line)))
        if english is not None:
            return english
    return None


@lru_cache(maxsize=1)
def _pictures() -> tuple[tuple[Fish, np.ndarray, np.ndarray], ...]:
    pictures = []
    for fish in FISH:
        data = np.fromfile(str(fish.picture), dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        image = cv2.resize(image, (PICTURE_SIZE, PICTURE_SIZE), interpolation=cv2.INTER_AREA)
        solid = (image[..., 3] > 200).astype(np.uint8) * 255
        # Only the part with the fish on it: the rest is empty.
        x, y, w, h = cv2.boundingRect(solid)
        cut = (slice(y, y + h), slice(x, x + w))
        pictures.append((fish, image[cut][..., :3], cv2.merge([solid[cut]] * 3)))
    return tuple(pictures)


def picture_scores(frame, spot: int | None = None) -> list[tuple[float, Fish]]:
    """How well each fish's picture fits the card's, best first (~3 ms a
    fish: only those of ``spot`` when it is known)."""
    height, width = frame.shape[:2]
    sx, sy = width / 1920, height / 1080
    x, y, w, h = PICTURE_ROI
    crop = frame[round(y * sy) : round((y + h) * sy), round(x * sx) : round((x + w) * sx), :3]
    if crop.size == 0:
        return []
    if crop.shape[:2] != (h, w):
        crop = cv2.resize(crop, (w, h), interpolation=cv2.INTER_AREA if sx > 1 else cv2.INTER_CUBIC)
    scores = []
    for fish, picture, solid in _pictures():
        if spot is not None and fish.spot != spot:
            continue
        fits = template_match_response(crop, picture, solid, zero_mean=True)
        scores.append((float(fits.max()), fish))
    scores.sort(key=lambda pair: -pair[0])
    return scores


def by_picture(frame, spot: int | None = None) -> Fish | None:
    scores = picture_scores(frame, spot)
    if len(scores) < 2 or scores[0][0] < PICTURE_MIN or scores[0][0] - scores[1][0] < PICTURE_LEAD:
        return None
    return scores[0][1]
