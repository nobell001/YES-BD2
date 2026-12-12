"""梦幻广场 (Fantasia Square): how its cartridge is picked and how it is told
apart from other fields.  Shared by 广场女神像 and 跑商, which trades at the
square's merchant since Leo 2026-10-20 (「跑商商人我想遷移到廣場去做」)."""

from pathlib import Path

from src.utils.calibration import FHD_1080, HD_720
from src.utils.vision_models import TemplateSpec

# Slot 2 of the 生活玩法游戏卡带 tab on the quick-switch page (1080p client):
# where the square sits on Leo's account.  Only a fallback now: a player's
# row can be in another order (problem summary v0.1.42, 2026-10-15: slot 2
# opened 格鲁菲餐厅), so the card is found by its picture first.
# The cards sit 40 px higher since 2026-12-03 (centre y 970 -> 930).
SQUARE_CARTRIDGE_SLOT_POINT = (331 / FHD_1080.width, 930 / FHD_1080.height)

# The four 生活玩法 slots, for when the square's picture can't be read: slot
# 2 first (Leo's order), then the others.
LIFE_SLOT_NUMBERS = (2, 1, 3, 4)
LIFE_SLOT_POINTS = tuple(
    (x / FHD_1080.width, 930 / FHD_1080.height) for x in (331, 149, 509, 689)
)


def _hd720_to_1080_roi(x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
    def point(px: int, py: int) -> tuple[int, int]:
        return (
            round(px * FHD_1080.width / HD_720.width),
            round(py * FHD_1080.height / HD_720.height),
        )

    left, top = point(x, y)
    right, bottom = point(x + width, y + height)
    return left, top, max(1, right - left), max(1, bottom - top)


# The mirror icon in the square's bottom bar (虚拟角色); the 镜中之战 hub and
# the story fields have none (Leo's 2K frames 2026-10-20: 0.952 in the square,
# no match in the hub).
FANTASIA_SQUARE_TEMPLATE = TemplateSpec(
    name="fantasia_square",
    file_name="image/Mirror_FantasiaSquare_Ico.png",
    threshold_key="梦幻广场阈值",
    default_threshold=0.78,
    roi=_hd720_to_1080_roi(656, 622, 77, 66),
)

# The square cartridge's picture (「FANTASIA SQUARE」 over the meadow), cut
# from the 生活玩法 row without its pin and slot number; the other three
# cards there score under 0.3 against it.
SQUARE_CARD_TEMPLATE = TemplateSpec(
    name="square_cartridge_card",
    file_name="SquareCartridgeCard.png",
    threshold_key="广场卡带图阈值",
    default_threshold=0.75,
    roi=(40, 860, 1860, 150),
    scale_ratios=(0.95, 1.0, 1.05),
)

# 主页's recent-cartridge card (F, bottom right) with 梦幻广场 as the recent
# cartridge: its 「FANTASIA SQUARE」 logo, cut from Leo's 4K clone 简中 home
# (2026-12-12, tests/fixtures/home_recent).  The logo is the same in both
# clients; on Leo's real homes the square scores 0.95-1.0 at 720p-4K and every
# other recent card ≤ 0.62 (FANTASIA TERRITORY, sharing the first word).
# Leo 2026-12-12 「不能點廣場卡帶 直接傳送到商人嗎」: 跑商 presses the recent
# card only when it is the square; any other goes straight to the square card.
HOME_RECENT_SQUARE_TEMPLATE = TemplateSpec(
    name="home_recent_square_logo",
    file_name="HomeRecentSquareLogo.png",
    default_threshold=0.8,
    roi=(1380, 880, 280, 160),
    scale_ratios=(0.95, 1.0, 1.05),
)

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "recognition-assets" / "template-assets"


def recent_card_is_square(frame, config, cache: dict) -> tuple[bool, float]:
    """主页's recent cartridge is 梦幻广场 (its logo on the F card), and the
    score.  No frame: (False, -1.0)."""
    from src.utils import task_vision

    if frame is None or getattr(frame, "size", 0) == 0:
        return False, -1.0
    config = config or {}
    result = task_vision.match_template(
        frame, HOME_RECENT_SQUARE_TEMPLATE, config, TEMPLATE_DIR, cache, min_size=5,
        template_threshold=0.0,
    )
    return task_vision.passes_match(result, HOME_RECENT_SQUARE_TEMPLATE, config), result.score


def square_shown(frame, config, cache: dict) -> bool:
    """The square's bottom-bar icon on this frame."""
    from src.utils import task_vision

    config = config or {}
    result = task_vision.match_template(
        frame, FANTASIA_SQUARE_TEMPLATE, config, TEMPLATE_DIR, cache, min_size=5
    )
    return task_vision.passes_match(result, FANTASIA_SQUARE_TEMPLATE, config)


def square_card_point(frame, config, cache: dict):
    """(x, y) as client ratios of the square cartridge in the 生活玩法 row,
    and the match score; the point is None when the picture isn't there."""
    from src.utils import task_vision

    config = config or {}
    if frame is None or getattr(frame, "size", 0) == 0:
        return None, -1.0
    result = task_vision.match_template(
        frame, SQUARE_CARD_TEMPLATE, config, TEMPLATE_DIR, cache, min_size=5
    )
    if not task_vision.passes_match(result, SQUARE_CARD_TEMPLATE, config):
        return None, result.score
    height, width = frame.shape[:2]
    x, y = result.center
    return (x / width, y / height), result.score
