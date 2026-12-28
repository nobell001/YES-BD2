"""主页 before the recent cartridge is pressed, and the way into a field that
does not press it (2026-12-10).

Player via Leo 2026-12-10: 「跑商有问题，第一进不去，一直卡在主页。可能是与新
出的后台自动镜中之战出现冲突，必须人工点击」.  Proven on Leo's 2K 桌面分身
(繁中, v0.5.38, diag/home-stuck-1210 b7031dfb):

* A 镜中之战 重复战斗 on 主页 (背景模式) puts 「重複戰鬥中 x/3」 /
  「重複戰鬥完成 3/3」 over the recent-cartridge card.  Pressing that card
  (「MIRROR WARS 返回場域」) then opens 「重複戰鬥中斷」 (確認 would stop the
  battles) while they run, and 「重複戰鬥結果」 once they are done.  So:
  finished → its result is opened and closed first (the card is the plain
  PVP card again, live 0.992); running → the card is never pressed, the
  field is entered through 游戏卡珍藏集 instead.
* The recent card can lead to a page with no field at all: FISHING VOYAGE
  opened the 码头 and 跑商 went round there.  The 珍藏集 way into 梦幻广场 is
  the way out of that too.

The 珍藏集 way: 主页's cartridge machine (P, bottom right) → 游戏卡珍藏集 →
the 生活玩法 row's FANTASIA SQUARE card (found by its picture, the row's
header as the second cue) → 梦幻广场, a field with the quick-switch button.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from ok.task.exceptions import FinishedException, TaskDisabledException

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.utils import known_popups, pvp_repeat, task_vision
from src.utils.calibration import FHD_1080
from src.utils.cartridge_collection import (
    COLLECTION_KEY,
    COLLECTION_SCROLL_NOTCHES,
    COLLECTION_SCROLL_POINT,
    COLLECTION_TITLE_PATTERNS,
    COLLECTION_TITLE_ROI,
    FIRST_CARD_OFFSET,
    HOME_CARTRIDGE_MACHINE_POINT,
    find_row_header,
    row_card_point,
)
from src.utils.chinese import to_simplified
from src.utils.fantasia_square import SQUARE_CARD_TEMPLATE, TEMPLATE_DIR, square_shown
from src.utils.image_utils import reference_roi_frame
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.wait_limits import (
    LOADING_MAX_SECONDS,
    STUCK_SECONDS,
    ProgressWait,
    is_loading_dark,
    scene_at_press,
)

FREE = "free"
RUNNING = "running"
REFERENCE = (FHD_1080.width, FHD_1080.height)

# The result popup after a press on the finished icon (PVPTask waits as long).
RESULT_SECONDS = 5.0

# 生活玩法 row header: 简中 「生活玩法游戏卡带 4/4」, 繁中 「生活遊戲卡帶 4/4」
# (2K 桌面分身 2026-12-09, no 玩法), both read after 繁→简.
LIFE_ROW_PATTERNS = ("生活玩法游戏卡带", "生活游戏卡带", "生活玩法遊戲卡帶", "生活遊戲卡帶")
# The square card's picture on the 珍藏集 shelf: the quick bar's card cut,
# drawn about 1.65× larger there (4K 2026-10-21 frames as 1080: 0.95 at
# 1.65, the other cards of the shelf ≤ 0.42).
SQUARE_SHELF_CARD_TEMPLATE = replace(
    SQUARE_CARD_TEMPLATE,
    name="square_cartridge_shelf_card",
    roi=(40, 90, 1860, 990),
    scale_ratios=(1.6, 1.65, 1.7),
    default_threshold=0.8,
)
# The picture and the row header agree when the card sits this close under
# the header's first-card line (1080p px).
SHELF_CARD_ROW_PX = 60
# Leo's order (FANTASIA SQUARE second in the row), when the picture is not read.
SQUARE_SHELF_COLUMN = 1
# Shelf looks: as opened, then up twice, then down four times.
SHELF_SCROLLS = (0,) + (COLLECTION_SCROLL_NOTCHES,) * 2 + (-COLLECTION_SCROLL_NOTCHES,) * 4
TITLE_READS = 2
SQUARE_HITS = 2
CARD_REPRESS_SECONDS = 2.0


def _stopping(exc) -> bool:
    return isinstance(exc, (TaskDisabledException, FinishedException))


def _text(task, frame, roi, name: str) -> str:
    _left, _top, crop = reference_roi_frame(frame, roi, REFERENCE)
    if crop is None or getattr(crop, "size", 0) == 0:
        return ""
    boxes = task.ocr(frame=crop, name=name, log=False) or []
    return to_simplified(" ".join(str(getattr(box, "name", "")) for box in boxes))


def read_home_repeat(task, frame=None):
    """The 重复战斗 on 主页 (icon or the card), or None."""
    if frame is None:
        frame = task.capture_frame()
    if frame is None:
        return None
    icon = _text(task, frame, pvp_repeat.HOME_REPEAT_ICON_ROI, "主页重复战斗图标")
    card = _text(task, frame, pvp_repeat.HOME_REPEAT_CARD_ROI, "主页重复战斗卡带")
    state = pvp_repeat.home_state(
        icon,
        card,
        lambda: _text(task, frame, pvp_repeat.HOME_RECENT_LOGO_ROI, "主页最近卡带标志"),
        lambda: pvp_repeat.icon_mode(frame),
    )
    if state is not None:
        task.info_set("主页重复战斗", f"{state.words()}（图标：{icon or '-'}；卡带：{card or '-'}）")
    return state


def before_recent_cartridge(task, label: str) -> str:
    """FREE: the recent cartridge may be pressed.  RUNNING: a 重复战斗
    (镜中之战 or 黄金竞技场) is going on and the press would ask to stop it."""
    try:
        repeat = read_home_repeat(task)
    except Exception as exc:  # a look must never break the step
        if _stopping(exc):
            raise
        return FREE
    if repeat is None:
        return FREE
    if repeat.done:
        task.log_info(
            f"{label}：主页的{repeat.mode or ''}{repeat.words()}，结果还没看：先打开再关掉，"
            "不然点最近卡带会先跳出「重复战斗结果」。"
        )
        close_repeat_result(task, label, repeat)
        return FREE
    task.log_info(
        f"{label}：主页的{repeat.mode or ''}{repeat.words()}，这时点最近卡带「返回场域」游戏会问要不要中止，"
        "不点它，改从游戏卡珍藏集进梦幻广场。"
    )
    return RUNNING


def _popup_boxes(task):
    frame = task.capture_frame()
    if frame is None:
        return None, []
    return frame, list(task.ocr(frame=frame, name="重复战斗结果", log=False) or [])


def close_repeat_result(task, label: str, repeat=None) -> bool:
    """Press the finished icon, then close 「重复战斗结果」 by the blank spot
    beside it (the way it closed live).  True when it is gone.

    With 镜中之战 and 黄金竞技场 both there the one icon shows them in turns:
    the press waits for ``repeat``'s turn, and a press that hit the one still
    fighting (the game asks whether to stop it) is cancelled and made again."""
    mode = getattr(repeat, "mode", None)
    turning = getattr(repeat, "other", None) is not None
    for _try in range(2):
        outcome = _press_repeat_result(task, label, mode, turning)  # 不用确认：函数里自己等结果弹窗
        if outcome != "asked":
            return outcome == "closed"
        turning = True
    return False


def _press_repeat_result(task, label: str, mode, turning: bool) -> str:
    """"closed", "asked" (the stop question came up, 取消 pressed) or ""."""
    frame = task.capture_frame()
    if frame is None:
        return ""
    left, top, crop = reference_roi_frame(frame, pvp_repeat.HOME_REPEAT_ICON_ROI, REFERENCE)
    boxes = task.ocr(frame=crop, name="主页重复战斗图标", log=False) or []
    center = None
    for box in boxes:
        text = to_simplified(getattr(box, "name", ""))
        if pvp_repeat.has_repeat_word(text):
            # The word's own place: the box can hold the next icon's label too.
            center = pvp_repeat.icon_press_point(box, text)
            if center is not None:
                break
    if center is None:
        task.log_info(f"{label}：没找到「重复战斗」图标的字，结果留给玩家自己点开。")
        return ""
    if not pvp_repeat.wait_icon_turn(task.capture_frame, mode, turning=turning, sleep=task.sleep):
        task.log_info(f"{label}：「重复战斗」图标一直没轮到{mode}，结果留给玩家自己点开。")
        return ""
    height, width = frame.shape[:2]
    task.info_set("重复战斗图标点击", f"({left + center[0]:.0f},{top + center[1]:.0f})")
    task.operate_click(  # 不用确认：下面等结果弹窗，没出来就回主页
        (left + center[0]) / width, (top + center[1]) / height, after_sleep=1.0
    )
    end_at = monotonic() + RESULT_SECONDS  # 自己等：结果弹窗只认字，最多 5 秒
    shown = False
    while True:
        frame, boxes = _popup_boxes(task)
        cancel = pvp_repeat.interrupt_cancel_box(boxes)
        point = task._ocr_box_center(cancel) if cancel is not None else None
        if point is not None:
            height, width = frame.shape[:2]
            task.log_info(f"{label}：点到还在打的玩法，游戏问要不要停止，按「取消」，不停它。")
            task.operate_click(  # 不用确认：没按到也会由回主页流程再按取消
                point[0] / width, point[1] / height, after_sleep=1.0
            )
            return "asked"
        spot = known_popups.repeat_result_spot(boxes)
        if spot is not None:
            shown = True
            height, width = frame.shape[:2]
            task.operate_click(  # 不用确认：下一圈看结果关掉没有
                spot.x / width, spot.y / height, after_sleep=1.0
            )
        elif shown:
            task.log_info(f"{label}：后台战斗结果已看过并关掉。")
            return "closed"
        if monotonic() >= end_at:
            break
        task.sleep(0.5)
    if shown:
        task.log_warning(f"{label}：后台战斗结果点了旁边空白处还开着。")
    else:
        task.log_info(f"{label}：点了「重复战斗完成」图标没看到结果，留给玩家自己点开。")
    _back_home_after_press(task, label)
    return ""


def _back_home_after_press(task, label: str) -> None:
    """A press that did not show the result may have opened another page
    (2K 2026-12-18: the 亲密度 page; 跑商 then spent ~40 s finding its way
    back, its own return refuses unknown pages).  Back to 主页 at once."""
    try:
        if read_home_repeat(task) is not None:
            return  # 有备案：图标还读得到 = 还在主页，什么都没开
        from src.tasks.recovery import recover_to_home

        task.log_info(f"{label}：按完「重复战斗」图标画面已经不是主页，先回主页。")
        recover_to_home(task)
    except Exception as exc:
        if _stopping(exc):
            raise
        task.log_info(f"{label}：按完「重复战斗」图标回主页时出错：{exc!r}")


# ---- 主页 → 游戏卡珍藏集 → 梦幻广场 -------------------------------------------


def _collection_shown(task) -> bool:
    title = _text(task, task.capture_frame(), COLLECTION_TITLE_ROI, "游戏卡珍藏集")
    read = normalize_ocr_text(title)
    return any(normalize_ocr_text(to_simplified(word)) in read for word in COLLECTION_TITLE_PATTERNS)


def _wait_collection(task) -> bool:
    """Two reads in a row of the 游戏卡珍藏集 title within STUCK_SECONDS."""
    end_at = monotonic() + STUCK_SECONDS  # 自己等：标题只靠 OCR 认，卡住上限 10 秒
    hits = 0
    while True:
        hits = hits + 1 if _collection_shown(task) else 0
        if hits >= TITLE_READS:
            return True
        if monotonic() >= end_at:
            return False
        task.sleep(0.5)


def _open_collection(task, label: str, home_shown) -> bool:
    """主页's cartridge machine by its place, then its key P (only while
    主页 still shows: P elsewhere opens the quick switch)."""
    task.info_set("当前阶段", "点主页卡带机打开游戏卡珍藏集")
    x, y = HOME_CARTRIDGE_MACHINE_POINT
    task.operate_click(  # 不用确认：下面等珍藏集标题，没出来改按 P
        x / REFERENCE[0], y / REFERENCE[1], after_sleep=1.0
    )
    if _wait_collection(task):
        return True
    if not home_shown():  # 有备案：home_shown 本身是 3 秒的主页等待；失败时调用方回主页走原流程
        task.log_info(f"{label}：点了主页卡带机没看到游戏卡珍藏集，也不在主页了。")
        return False
    task.log_info(f"{label}：点了主页卡带机没看到游戏卡珍藏集，改按快捷键 {COLLECTION_KEY}。")
    if not task.tap_key(COLLECTION_KEY, after_sleep=1.5):
        return False
    return _wait_collection(task)


def _shelf_square_point(task, frame, cache: dict, label: str = "跑去广场"):
    """(x, y) 1080p of the square card on this shelf frame, or None; logs
    which cue found it."""
    config = getattr(task, "config", None) or {}
    result = task_vision.match_template(
        frame, SQUARE_SHELF_CARD_TEMPLATE, config, TEMPLATE_DIR, cache, min_size=5
    )
    height, width = frame.shape[:2]
    boxes = task.ocr(frame=frame, name="游戏卡珍藏集", log=False) or []
    simplified = [
        SimpleNamespace(
            name=to_simplified(getattr(box, "name", "")),
            x=getattr(box, "x", None),
            y=getattr(box, "y", None),
            width=getattr(box, "width", None),
            height=getattr(box, "height", None),
        )
        for box in boxes
    ]
    header = find_row_header(simplified, LIFE_ROW_PATTERNS, (width, height))
    task.info_set(
        "珍藏集广场卡带",
        f"图 {result.score:.2f}；生活玩法那一排 {'有' if header is not None else '没读到'}",
    )
    if task_vision.passes_match(result, SQUARE_SHELF_CARD_TEMPLATE, config):
        x = result.center[0] * REFERENCE[0] / width
        y = result.center[1] * REFERENCE[1] / height
        if header is None or abs(header.middle + FIRST_CARD_OFFSET[1] - y) <= SHELF_CARD_ROW_PX:
            # The picture alone scores 0.95 against ≤ 0.42 for every other
            # card; the header, when read, must be its row.
            if y <= 1000:
                return round(x), round(y)
    if header is not None:
        point = row_card_point(header, column=SQUARE_SHELF_COLUMN)
        if point is not None:
            task.log_info(
                f"{label}：珍藏集里没认出广场卡带的图（{result.score:.2f}），"
                f"点生活玩法那一排第 {SQUARE_SHELF_COLUMN + 1} 张。"
            )
            return point
    return None


def _wait_square(task, before) -> bool:
    cache = task.__dict__.setdefault("_square_templates", {})
    config = getattr(task, "config", None)
    wait = ProgressWait(monotonic(), stuck=STUCK_SECONDS, cap=LOADING_MAX_SECONDS, before=before)
    hits = 0
    while True:
        frame = task.capture_frame()
        if frame is not None and square_shown(frame, config, cache):
            hits += 1
            if hits >= SQUARE_HITS:
                return True
            continue
        hits = 0
        loading = frame is not None and is_loading_dark(frame)
        if wait.over(frame, monotonic(), loading=loading):
            return False
        task.sleep(0.5)


def enter_square_by_collection(task, label: str, home_shown) -> bool:
    """From 主页 into 梦幻广场 through 游戏卡珍藏集, never pressing the
    recent cartridge.  ``home_shown()`` is a short 主页 look."""
    try:
        if not home_shown():  # 有备案：home_shown 本身是 3 秒的主页等待；失败时调用方回主页走原流程
            task.log_info(f"{label}：不在主页，没法从游戏卡珍藏集进梦幻广场。")
            return False
        if not _open_collection(task, label, home_shown):
            task.log_info(f"{label}：打不开游戏卡珍藏集。")
            return False
        cache: dict = {}
        point = None
        for notches in SHELF_SCROLLS:
            if notches:
                task.info_set("当前阶段", "滚动游戏卡珍藏集找梦幻广场")
                task.scroll_client(COLLECTION_SCROLL_POINT, notches, after_sleep=0.6)
            point = _shelf_square_point(task, task.capture_frame(), cache, label)
            if point is not None:
                break
        if point is None:
            task.log_info(f"{label}：游戏卡珍藏集里找不到梦幻广场卡带，也没读到生活玩法那一排。")
            return False
        task.info_set("当前阶段", "点珍藏集里的梦幻广场卡带")
        before = scene_at_press(task)
        task.operate_click(  # 不用确认：还停在珍藏集就再点一次，下面等广场
            point[0] / REFERENCE[0], point[1] / REFERENCE[1], after_sleep=CARD_REPRESS_SECONDS
        )
        if _collection_shown(task):
            task.log_info(f"{label}：点了梦幻广场卡带还停在游戏卡珍藏集，再点一次。")
            task.operate_click(  # 不用确认：下面等广场
                point[0] / REFERENCE[0], point[1] / REFERENCE[1], after_sleep=1.0
            )
        if _wait_square(task, before):
            task.log_info(f"{label}：从游戏卡珍藏集进了梦幻广场。")
            return True
        task.log_info(f"{label}：点了珍藏集里的梦幻广场卡带，没认出梦幻广场。")
        return False
    except Exception as exc:
        if _stopping(exc):
            raise
        task.log_info(f"{label}：从游戏卡珍藏集进梦幻广场时出错：{exc!r}")
        return False
