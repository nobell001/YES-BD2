from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from src.tasks.map_trade.models import MatchResult, TemplateSpec
from src.utils import game_language
from src.utils.calibration import FHD_1080, reference_rect_to_relative_roi
from src.utils.wait_limits import STUCK_SECONDS

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CALENDAR_DIR = PROJECT_ROOT / "assets" / "map_trade"
SHOP_CARTRIDGE_SCROLL_REGION = (
    228 / FHD_1080.width,
    117 / FHD_1080.height,
    463 / FHD_1080.width,
    959 / FHD_1080.height,
)
SHOP_CARTRIDGE_RECOGNITION_REGION = (
    200 / FHD_1080.width,
    70 / FHD_1080.height,
    500 / FHD_1080.width,
    1.0,
)
SHOP_CARTRIDGE_SCROLL_POINT = (
    (SHOP_CARTRIDGE_SCROLL_REGION[0] + SHOP_CARTRIDGE_SCROLL_REGION[2]) / 2,
    (SHOP_CARTRIDGE_SCROLL_REGION[1] + SHOP_CARTRIDGE_SCROLL_REGION[3]) / 2,
)
SHOP_CARTRIDGE_SCALE_RATIOS = (0.95, 1.0, 1.05)
# 商品卡带竞争 OCR 区域：1920×1080 参考矩形 (200, 70, 300, 1010) 的 LTRB 相对形式。
# 必须走 ocr_boxes 的 relative_roi 路径；roi= 路径按 720p 参考缩放，会裁错区域。
SHOP_CARTRIDGE_OCR_RELATIVE_ROI = reference_rect_to_relative_roi(
    (200, 70, 300, 1010),
    FHD_1080,
)
SHOP_CARTRIDGE_CANDIDATE_SCORE = 0.70
SHOP_CARTRIDGE_CONFIRM_SCORE = 0.78
# 余量门禁需容忍未选中行的去色渲染损耗：1280x720 下色彩丰富的行（如剧情游戏卡3）
# 自身匹配降到 ~0.90，而 S11 等浅色模板在其他行普遍刷出 0.80-0.86 的 runner 分，
# 实测余量低至 0.078；行身份另有 OCR 类目与名称一致性把关。
SHOP_CARTRIDGE_MIN_MARGIN = 0.05
SHOP_CARTRIDGE_OCR_MIN_CONFIDENCE = 0.85
SHOP_CARTRIDGE_NAME_MIN_SIMILARITY = 0.70
SHOP_CARTRIDGE_ROW_CLUSTER_RADIUS = 28
SHOP_CARTRIDGE_OCR_ROW_LINK_RADIUS = 42
# 繁中 client: 故事遊戲卡帶 1, read as 剧情游戏卡带1 (2026-10-23 clone).
SHOP_CARTRIDGE_CATEGORY_PATTERN = re.compile(r"(剧情|角色|活动)游戏卡带?\s*(\d+)")
# A label read without its number.
SHOP_CARTRIDGE_BARE_CATEGORY_PATTERN = re.compile(r"(剧情|角色|活动)游戏卡带?$")
SHOP_CARTRIDGE_CATEGORY_PREFIX = {"剧情": "S", "角色": "R", "活动": "E"}
SHOP_FIRST_PAGE_MAX_UP_SCROLLS = 40
# 出售会话起点定位：OCR 估算顶部行号后向上快滚，多滚 3 格保险（滚过头的列表
# 会停在顶部，不会影响后续识别）。
SHOP_LIST_TOP_EXTRA_UP_SCROLLS = 3
SHOP_UP_SCROLL_RECOGNITION_INTERVAL = 0.5
SHOP_DOWN_SCROLL_INTERVAL = 0.1
STAR_TEMPLATE_FILE = "shop/cartridges/star_gray.png"
# 灰星搜索区域按 1920×1080 参考像素定义并转为相对比例，随客户端分辨率同比缩放。
# 720p 实机测量中灰星中心相对标定点偏移约 (-7,+13) 客户端像素，因此区域必须明显大于
# 旧 ±15 参考像素；4K 下同一相对偏移约 (-21,+38) 像素，相对比例可同时覆盖 720p 与 4K。
STAR_ROI_HALF_SIZE_X = 42
STAR_ROI_HALF_SIZE_Y = 52
STAR_TEMPLATE_THRESHOLD = 0.82
STAR_PIXEL_THRESHOLD = 0.90
STAR_VERIFY_ATTEMPTS = 5
STAR_VERIFY_INTERVAL = 0.25
STAR_POST_CLICK_DELAY = 1.0
STAR_REMOVE_TOAST_KEYWORD = "从收藏中移除"
STAR_ADD_TOAST_KEYWORD = "加入收藏"
BUY_ALL_FAVORITES_KEYWORD = "购买全部收藏"
BUY_ALL_FAVORITES_STABLE_HITS = 2
# Leo 2026-10-14 「頂多等8秒到10秒」: the shop waits were 30 s.
BUY_ALL_FAVORITES_TIMEOUT = STUCK_SECONDS
BUY_ALL_FAVORITES_INTERVAL = 0.25
BUY_CONFIRM_DIALOG_REGION = (
    701 / FHD_1080.width,
    328 / FHD_1080.height,
    1219 / FHD_1080.width,
    753 / FHD_1080.height,
)
BUY_CONFIRM_POINT = (1045 / FHD_1080.width, 697 / FHD_1080.height)
# The English question takes two lines, its buttons are lower (2K 2026-12-24).
BUY_CONFIRM_POINT_EN = (1045 / FHD_1080.width, 728 / FHD_1080.height)
# 「一键购买全部收藏」 on the 购买 page (1920x1080 frame, 2026-10).  Pressed
# when its words cannot be read (Leo 2026-10-19 「買如果沒有成功就點固定位置
# 確保買到」).  「一键购买」 (everything, not only favourites) sits 240 px right.
BUY_ALL_FAVORITES_POINT = (1435 / FHD_1080.width, 1005 / FHD_1080.height)
BUY_CONFIRM_KEYWORDS = (
    "一键购买全部收藏",
    "是否购买所有加入收藏的商品",
)
BUY_CONFIRM_TIMEOUT = STUCK_SECONDS
# A press that opened nothing is pressed once more after this long (a
# player's 2026-10-16 run sat 10 s on the unchanged shop and was stopped).
BUY_CONFIRM_FIRST_TIMEOUT = 4.0
BUY_CONFIRM_INTERVAL = 0.25
BUY_CONFIRM_CLOSE_TIMEOUT = 5.0
BUY_CONFIRM_PRE_CLICK_DELAY = 0.8
BUY_CONFIRM_POST_CLICK_DELAY = 0.8
BUY_TO_SELL_SOLD_OUT_TEMPLATE = TemplateSpec(
    "买后售罄",
    "soled-out.png",
    0.84,
    min_pixel_score=0.93,
    min_zncc_score=0.84,
    minimum_safe_threshold=0.84,
    # Brightness stress test 2026-12-06: the stamp's plain pixel score fell
    # to 0.90-0.92 on a picture 20 % darker / 20 levels darker (gate 0.93),
    # so a finished purchase never switched to 出售.  Brightness-matched it
    # reads 0.944-0.954 at every change; a dimming popup also halves the
    # contrast, which the contrast guard rejects.
    brightness_tolerant=True,
    brightness_min_ratio=0.55,
    relative_roi=(
        360 / FHD_1080.width,
        140 / FHD_1080.height,
        1620 / FHD_1080.width,
        510 / FHD_1080.height,
    ),
)
# English client: 「Sold out」 (2K 2026-12-22), the median of five stamps.
BUY_TO_SELL_SOLD_OUT_TEMPLATE_EN = replace(
    BUY_TO_SELL_SOLD_OUT_TEMPLATE, name="买后售罄英文", file_name="soled-out-en.png"
)


def sold_out_template() -> TemplateSpec:
    """The stamp in the client's own language (never both)."""
    if game_language.client_is_english():
        return BUY_TO_SELL_SOLD_OUT_TEMPLATE_EN
    return BUY_TO_SELL_SOLD_OUT_TEMPLATE


BUY_TO_SELL_SOLD_OUT_STABLE_HITS = 2
BUY_TO_SELL_TIMEOUT = STUCK_SECONDS
BUY_TO_SELL_INTERVAL = 0.25
BUY_TO_SELL_PRE_CLICK_DELAY = 0.5
BUY_TO_SELL_POST_CLICK_DELAY = 0.5
SHOP_MODE_TITLE_REGION = (
    226 / FHD_1080.width,
    24 / FHD_1080.height,
    359 / FHD_1080.width,
    80 / FHD_1080.height,
)
# When the title box reads neither 购买 nor 出售, it is read once more with
# room around it (a player's PC, v0.1.21 2026-10-11: 「购买」 showing, read
# 「-」; the same frame read 购买 every time with this room).  The back
# arrow on the left and the cartridge list below stay out.
SHOP_MODE_TITLE_WIDER_REGION = (
    186 / FHD_1080.width,
    4 / FHD_1080.height,
    399 / FHD_1080.width,
    100 / FHD_1080.height,
)
SELL_MODE_POINT = (173 / FHD_1080.width, 250 / FHD_1080.height)
# The 购买→出售 switch clicks plus an OCR read each used up 4 s on a slow PC.
SHOP_MODE_TIMEOUT = 8.0
SHOP_MODE_INTERVAL = 0.25
SHOP_MODE_SWITCH_MAX_CLICKS = 3
# 卖：在对应卡带页用 OCR 定位商品名，用真实模板定位 ↑120% 标志。
# 商品名识别框左侧的局部 ↑120% 搜索区（1920×1080 参考像素，运行时按
# 客户区宽高分别同比缩放）。标志识别必须由商品名 OCR 驱动，禁止脱离商品
# 在全画面搜索。
SALE_MARKER_SEARCH_WIDTH = 150
SALE_MARKER_VERTICAL_PADDING = 12
# 全帧 OCR 读商品名：原尺寸读，不缩小（src/utils/ocr_size.py）。↑120% 标志本身不依赖 OCR。
# 售出一组后的短暂重排/动画仍可能漏读商品名，同一帧再加边读、放大 1.5 倍读各一次。
# 以前是缩到 900/840/960 各读一次，缩小会让笔画多的字读错（4K 2026-11-06）。
SALE_FULL_PAGE_OCR_LOOKS = ({}, {"bordered": True}, {"ocr_scale": 1.5})
# beta 模板移除了人工标注中不稳定的数字像素，仅在商品名左侧局部 ROI 内
# 使用；全局误匹配由局部空间门禁阻断。
SALE_120_PERCENT_MARKER_BETA_TEMPLATE = TemplateSpec(
    "sale_120_percent_marker_beta",
    "shop/sale_120_percent_marker_beta_transparent.png",
    0.80,
    scale_ratios=(0.95, 0.99, 1.0, 1.005, 1.05),
    min_pixel_score=0.93,
    minimum_safe_threshold=0.80,
)
SALE_120_PERCENT_MARKER_TEMPLATE = SALE_120_PERCENT_MARKER_BETA_TEMPLATE
# At 3840x2160 the upscaled template scored pixel 0.928 on a real ↑120% badge,
# just under 0.93, while ↑109% scored 0.898 and ↑116% 0.876 (live
# 2026-09-26): the digit-free template cannot tell them apart there.  A
# marker between this floor and the template's own floor therefore also
# needs OCR of the badge to contain "120" (read as "1.20%" / "4120%"; the
# arrow comes out as a stray 1 or 4, 117% as "4117%").
SALE_MARKER_RELAXED_PIXEL_SCORE = 0.85
SALE_MARKER_OCR_DIGITS = "120"
# When the page OCR has no box over a relaxed marker at all, the badge is
# cut out and read alone at these enlargements (Leo's 2K PC 2026-10-12:
# pixel 0.923 and no page box over a real ↑120%).
SALE_MARKER_CROP_OCR_SCALES = (2.0, 3.0)
SALE_120_PERCENT_MARKER_MAX_RESULTS = 40
SALE_120_PERCENT_MARKER_PEAK_RADIUS = 5
SALE_MARKER_MIN_MARGIN = 0.03
# 商品名反向子串匹配（OCR框文本是名称的一部分）要求片段至少 2 个字符：
# 单字母噪声框（如卡带缩略图旁的杂散"C"）不得命中英文别名而被当成商品
# 仍在售；正向匹配（框包含完整商品名）不受此限制。
SALE_NAME_FRAGMENT_MIN_CHARS = 2
# A 价目表 name one OCR character off (4+ characters: ratio 0.75) still names
# the planned item; 3-character names only match by a held fragment.
OWNED_NAME_FUZZY_MIN_CHARS = 4
OWNED_NAME_FUZZY_RATIO = 0.75
# The item list right of the cartridge column.  The shop keeper's line above
# it can name the day's item ("这里好像正在收购黄金罗勒", live 2026-09-26),
# which must not count as the item itself.
SALE_ITEM_LIST_REGION = (
    500 / FHD_1080.width,
    140 / FHD_1080.height,
    1.0,
    975 / FHD_1080.height,
)
# The list is taller than the screen (since the game's 2026-12-17 update one
# 料理／食材 section, sorted by today's rate, then 圣石, 装备材料 ...): items further down
# only show after scrolling (user, 2026-09-26).  It is moved by dragging: after
# a shop tab switch the list ignored every mouse wheel, posted or real, while
# a drag still moved it (live 2026-09-26).
SALE_LIST_DRAG_X = 1300 / FHD_1080.width
SALE_LIST_DRAG_TOP = 330 / FHD_1080.height
SALE_LIST_DRAG_BOTTOM = 870 / FHD_1080.height
SALE_LIST_DRAG_SECONDS = 0.5
# A second pull down, pressed on the first item card (left column, first
# row), only when the usual one at (SALE_LIST_DRAG_X, SALE_LIST_DRAG_TOP)
# did not move the list at all.  The game shows the sections below 食物 only
# after a pull (Leo 「每次點開卡帶 程式都會下拉一下 讓其他種類載入」); with only
# a few cards the usual spot is empty space, the list did not move and 葡萄,
# in the section below, was never shown (player v0.3.16 2026-11-15,
# 剧情游戏卡3 with two 食物 cards).  Since the game's 2026-12-17 update the
# pull at the top often empties the whole list instead (2K 繁中 clone
# 2026-12-21), so a cartridge's list is searched as it opened first and pulled
# only when the item was not found that way (_start_sale_search).
SALE_LIST_PULL_X = 620 / FHD_1080.width
SALE_LIST_PULL_FROM_Y = 225 / FHD_1080.height
SALE_LIST_PULL_TO_Y = 765 / FHD_1080.height
SALE_LIST_MAX_SCROLLS = 15
# Drag up in steps until the list stops moving (it is at the top).
SALE_LIST_TOP_ATTEMPTS = 8
SALE_LIST_SETTLE_SECONDS = 0.8
# Mean grey difference of the list below which a scroll did not move it.
SALE_LIST_END_DIFF = 2.0
SALE_LIST_SCROLL_WAIT_TIMEOUT = 3.0
COOKING_BACK_POINT = (175 / FHD_1080.width, 50 / FHD_1080.height)
SALE_DIALOG_REGION = (
    470 / FHD_1080.width,
    294 / FHD_1080.height,
    1450 / FHD_1080.width,
    785 / FHD_1080.height,
)
# Keeping a reserve: the slider is corrected this many clicks, and the kept
# amount may exceed the reserve by this much (never fall below it): up to
# +20% of the reserve is fine (Leo 2026-10-07, keep 10000 -> 10000..12000).
SALE_RESERVE_ADJUST_ATTEMPTS = 6
SALE_RESERVE_MIN_SLACK = 300
SALE_RESERVE_SLACK_RATIO = 0.20
SALE_MIN_POINT = (677 / FHD_1080.width, 721 / FHD_1080.height)
SALE_MAX_POINT = (903 / FHD_1080.width, 724 / FHD_1080.height)
# The dialog's real MIN button (MIN | -10 | +10 | MAX; SALE_MIN_POINT sits on -10,
# which only reaches 1 from a freshly opened dialog).  Read off Leo's 2026-11-10
# frames; used by the one-unit developer test.
SALE_ONE_UNIT_POINT = (562 / FHD_1080.width, 721 / FHD_1080.height)
# − and + beside the slider, -10 and +10 under it (same frames): an exact
# count the slider's pixels cannot hit is reached with them.
SALE_MINUS_ONE_POINT = (524 / FHD_1080.width, 666 / FHD_1080.height)
SALE_PLUS_ONE_POINT = (938 / FHD_1080.width, 666 / FHD_1080.height)
SALE_MINUS_TEN_POINT = (675 / FHD_1080.width, 721 / FHD_1080.height)
SALE_PLUS_TEN_POINT = (788 / FHD_1080.width, 721 / FHD_1080.height)
# Stepping is for the last few: further away the slider goes first.
SALE_STEP_MAX_DELTA = 59
SALE_STEP_ROUNDS = 3
SALE_CONFIRM_POINT = (1312 / FHD_1080.width, 728 / FHD_1080.height)
SALE_CLOSE_POINT = (1420 / FHD_1080.width, 323 / FHD_1080.height)
SALE_SLIDER_REGION = (
    552 / FHD_1080.width,
    647 / FHD_1080.height,
    912 / FHD_1080.width,
    683 / FHD_1080.height,
)
SALE_DIALOG_TITLE_REGION = (
    495 / FHD_1080.width,
    310 / FHD_1080.height,
    795 / FHD_1080.width,
    390 / FHD_1080.height,
)
# English client: the count line 「1 (coin) 55 62 ↑114%」, y 601..633.
SALE_COUNT_LINE_REGION = (
    490 / FHD_1080.width,
    598 / FHD_1080.height,
    965 / FHD_1080.width,
    637 / FHD_1080.height,
)
SALE_COIN_HSV_LOW = (12, 110, 110)
SALE_COIN_HSV_HIGH = (32, 255, 255)
SALE_COIN_MIN_SIZE = 14
SALE_DIALOG_TIMEOUT = 5.0
SALE_DIALOG_TITLE_STABLE_HITS = 2
SALE_DIALOG_OPEN_MAX_CLICKS = 3
# The name and ↑120% badge must still look the same right before the click
# (normalised correlation); a list still coasting after a drag fails this.
SALE_CANDIDATE_STILL_MIN = 0.8
SALE_CANDIDATE_SETTLE_RETRIES = 3
SALE_OCR_INTERVAL = 0.25
SALE_COMPLETION_TIMEOUT = 8.0
SALE_COMPLETION_INTERVAL = 0.25
SALE_COMPLETION_STABLE_HITS = 2
# The shop's gold count, top right (FHD sell_short_list_player_1080_v0316:
# 「8,710,926」 at x 1600..1712, y 45..73; the 「普通」 line under it is left
# out).  It rises the moment a sale goes through, and reading this small
# area takes a few hundredths of a second where the whole page takes ~3 s
# at 2K (Leo's own run 2026-12-04: each sale waited ~8 s on page reads).
SALE_GOLD_REGION = (
    1540 / FHD_1080.width,
    30 / FHD_1080.height,
    1745 / FHD_1080.width,
    85 / FHD_1080.height,
)
# On the 购买 page there is no % button right of it, so the count stands
# further right (2K English 2026-12-24: 「312,770,665」 at x 1656..1785, where
# the area above cut its last three digits).
BUY_GOLD_REGION = (
    1540 / FHD_1080.width,
    30 / FHD_1080.height,
    1800 / FHD_1080.width,
    78 / FHD_1080.height,
)
SALE_GOLD_PATTERN = re.compile(r"[0-9]{1,3}(?:[,，.][0-9]{3})*")
# Card stock number, in name-box heights from the name's top left (the
# 1440x810 sell_page fixture: name 香草牛排 at x=435 y=149 h=20, stock 2650
# at x=378..423 y=198..219; in an FHD frame card names start near x=596).
SALE_CARD_STOCK_LEFT_LINES = 5.0
SALE_CARD_STOCK_RIGHT_SLACK_LINES = 0.3
SALE_CARD_STOCK_TOP_LINES = 1.6
SALE_CARD_STOCK_BOTTOM_LINES = 3.6
# Require two consecutive scans without the target name before treating a
# post-sale page as empty; a single OCR miss can occur during card reflow.
SALE_EMPTY_NAME_STABLE_HITS = 2
SALE_TOAST_ID_PATTERN = re.compile(r"交易差价\s*([0-9]+)\s*完成")
SALE_OWNED_PATTERN = re.compile(r"拥有[^0-9]{0,8}([0-9][0-9,，.]*)")
SALE_AVAILABLE_PATTERN = re.compile(r"可购买[^0-9]{0,8}([0-9][0-9,，.]*)")
COOK_SUBMENU_TEMPLATE = TemplateSpec(
    "料理子菜单",
    "image/green/UI_cooking_submenu.png",
    0.72,
    roi=(670, 540, 230, 180),
)


@dataclass(frozen=True)
class ShopCartridgeTemplateCandidate:
    shop_id: str
    result: MatchResult
    # The crop that matched (简中 or 繁中); empty is the shop's 简中 crop.
    template: str = ""


@dataclass(frozen=True)
class ShopCartridgeOcrText:
    text: str
    confidence: float
    center: tuple[float, float]


@dataclass(frozen=True)
class ShopCartridgeOcrRow:
    shop_id: str
    category: ShopCartridgeOcrText
    chapter: ShopCartridgeOcrText | None
    name_similarity: float


@dataclass(frozen=True)
class ShopCartridgeDetection:
    best: ShopCartridgeTemplateCandidate
    runner_up: ShopCartridgeTemplateCandidate | None
    ocr: ShopCartridgeOcrRow | None

    @property
    def margin(self) -> float:
        if self.runner_up is None:
            return 1.0
        return self.best.result.score - self.runner_up.result.score


@dataclass(frozen=True)
class SaleItemCandidate:
    """One OCR-confirmed sale card on the current shop page."""

    center: tuple[int, int]
    name_box: object
    percent_box: object


def split_items(value: str | list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, str):
        values = re.split(r"[,，;；\n]", value)
    else:
        values = value
    return tuple(str(item).strip() for item in values if str(item).strip())
