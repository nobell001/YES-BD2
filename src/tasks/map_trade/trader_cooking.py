from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks.map_trade import trade_detail
from src.tasks.map_trade.action_icons import (
    COOKING_ICON,
    SKILL_GROUP_CENTERS_REFERENCE,
    read_skill_group_waiting,
)
from src.tasks.map_trade.models import (
    COOKING_RECIPE_TEMPLATES,
    DEFAULT_COOKING_RECIPES,
    EXTRA_COOKING_KEY,
    EXTRA_COOKING_RECIPES,
    FINAL_COOKING_RECIPE,
    OPTIONAL_COOKING_RECIPES,
    MatchResult,
    TemplateSpec,
)
from src.tasks.map_trade.calendar import sale_price_calendar_date
from src.tasks.map_trade.sale_days import NEXT_TABLE, table_for
from src.tasks.map_trade.trader_constants import (
    COOK_SUBMENU_TEMPLATE,
    COOKING_BACK_POINT,
    split_items,
)
from src.tasks.map_trade.vision import is_cooking_title, normalize_text
from src.utils.calibration import FHD_1080
from src.utils.image_utils import to_gray
from src.utils.wait_limits import CHANGED_LOAD_SECONDS, LOADING_MAX_SECONDS, STUCK_SECONDS, StillTimer
from src.utils import ocr_size, player_fix
from src.utils.stop_exc import reraise_if_stopping
from src.tasks.map_trade import skill_layout
from src.tasks.map_trade.action_icons import ActionIconDetector, selected_skill_group

# The supplied 1920x1080 PC recording shows the complete recipe grid on one
# page.  Every fixed control below is stored as a ratio; recipe and action
# targets themselves are still clicked at their detected centers.
# The cooking skill sits in whichever skill group the player put it (the
# user keeps it in group 1, upstream assumed group 2), so every group is
# tried in turn.
COOKING_SKILL_GROUP_POINTS = tuple(
    (x / FHD_1080.width, y / FHD_1080.height)
    for _group, (x, y) in sorted(SKILL_GROUP_CENTERS_REFERENCE.items())
)
COOKING_LIST_GRID_ROI = (
    700 / FHD_1080.width,
    85 / FHD_1080.height,
    1795 / FHD_1080.width,
    1015 / FHD_1080.height,
)
COOKING_HEADER_ROI = (
    210 / FHD_1080.width,
    15 / FHD_1080.height,
    470 / FHD_1080.width,
    95 / FHD_1080.height,
)
COOKING_DETAIL_NAME_ROI = (
    210 / FHD_1080.width,
    80 / FHD_1080.height,
    680 / FHD_1080.width,
    175 / FHD_1080.height,
)
COOKING_QUANTITY_CHOICES_ROI = (
    205 / FHD_1080.width,
    825 / FHD_1080.height,
    820 / FHD_1080.width,
    930 / FHD_1080.height,
)
COOKING_START_SEARCH_ROI = (
    1000 / FHD_1080.width,
    890 / FHD_1080.height,
    1600 / FHD_1080.width,
    1.0,
)
COOKING_START_BRIGHT_ROI = (
    1090 / FHD_1080.width,
    970 / FHD_1080.height,
    1540 / FHD_1080.width,
    1035 / FHD_1080.height,
)
COOKING_RESULT_ROI = (
    20 / FHD_1080.width,
    420 / FHD_1080.height,
    660 / FHD_1080.width,
    575 / FHD_1080.height,
)
# 「製作中.. 6%」 under the chef-hat ring in the middle of a detail page while
# a batch cooks (2K clone 2026-11-19 rec_141412 / rec_141418).
COOKING_PROGRESS_ROI = (
    820 / FHD_1080.width,
    540 / FHD_1080.height,
    1100 / FHD_1080.width,
    650 / FHD_1080.height,
)
# A result bar stays on screen a few seconds (2K 2026-11-19: read at
# 14:14:09.9, still there 12.6, gone by 18).  Past this since 开始, a bar
# with the earlier count is the new one (a quick batch of the same size).
COOKING_EARLIER_BAR_HOLD_SECONDS = 8.0
COOKING_IN_PROGRESS_PATTERN = re.compile(r"[制製]作中|\d{1,3}\s*%")
COOKING_BACK_ROI = (
    120 / FHD_1080.width,
    10 / FHD_1080.height,
    215 / FHD_1080.width,
    95 / FHD_1080.height,
)

COOKING_RECIPE_TEMPLATE_SCORE = 0.90
COOKING_RECIPE_PIXEL_SCORE = 0.65
COOKING_START_ENABLED_PIXEL_SCORE = 0.90
COOKING_START_ENABLED_BRIGHT_RATIO = 0.30
COOKING_TEXT_CHARACTER_COVERAGE = 0.75
COOKING_PAGE_TIMEOUT = 10.0
COOKING_START_TIMEOUT = 6.0
# The cooking animation may run this long while it moves; a screen still
# for STUCK_SECONDS ends the wait sooner (Leo 2026-10-14 「頂多等8秒到10秒」).
# Without a 「制作中.. N%」 on screen; with one, see _CookingProgress.
COOKING_COMPLETION_TIMEOUT = 40.0
# A batch of 10000 is 100 server requests (「每次进行100次制作」, 1% each) and
# took 51 s on a player's PC (YES-BD2 #192: 21% at 10 s, 41% at 21 s, 61% at
# 31 s, 100% at 49 s): the 40 s above gave every such batch up.  While the
# percent climbs the batch is waited for, up to this long in all.
COOKING_BATCH_MAX_SECONDS = 300.0
# How often the percent is read while the result bar has not come.
COOKING_PROGRESS_LOOK_SECONDS = 5.0
# 切换技能组2后等待 UI 稳定、点击制作料理技能的识别窗口、
# 以及点击数量选项后的停顿。
COOKING_SKILL_GROUP_SWITCH_SETTLE_SECONDS = 0.5
# Per skill group: the icon is either there right after the switch or not.
COOKING_ICON_QUICK_TIMEOUT = 2.0
COOKING_QUANTITY_CLICK_SETTLE_SECONDS = 0.25
COOKING_EXIT_TIMEOUT = STUCK_SECONDS  # was 12 s
COOKING_POLL_INTERVAL = 0.25
# Fresh looks at a grey / unclear recipe card before it counts as such.
COOKING_CARD_RELOOKS = 2
# Only the last matched recipe card is checked this long into a list wait.
COOKING_LIST_QUICK_SECONDS = 1.5
COOKING_MAX_CHOICE = "MAX"
COOKING_QUANTITY_ATTEMPTS = 3
# After MAX is pressed: the detail page with a bright 开始 button, read again
# for the press.  The slider itself is not compared (Leo 2026-10-15: pressed
# MAX + pressed 制作 is enough; the white-bar check stopped 2K runs at MAX).
COOKING_QUANTITY_VERIFY_SECONDS = 3.0
# MAX in the quantity bar at the 1280x720 map-trade reference that
# click_reference scales from, pressed when the text cannot be read (Leo
# 2026-10-15 「找不到Max 按固定位置」).  Centre of the MAX text on Leo's full
# 2560x1440 detail frame of 2026-10-15 (text box 926-995 x 1165-1187 there),
# scaled to 720.
COOKING_MAX_FIXED_POINT = (480, 588)
# A swallowed press (skill icon / recipe card / 开始制作 / 返回 on a detail
# page) failed the whole phase; after this long with the pre-click screen
# still read on 2 frames the same press is repeated once.
COOKING_RECLICK_AFTER = 3.0
# One batch makes 10000 at most (Leo 2026-11-10 「料理有一次做10000個的上限」):
# a dish whose card is still bright after a batch is cooked again.  The screen
# decides when to stop; this only ends a loop that should never happen.
COOKING_BATCH_LIMIT = 60
COOKING_RECLICK_HITS = 2

COOKING_RECIPE_SPECS = {
    recipe: TemplateSpec(
        f"料理-{recipe}",
        COOKING_RECIPE_TEMPLATES[recipe],
        COOKING_RECIPE_TEMPLATE_SCORE,
        relative_roi=COOKING_LIST_GRID_ROI,
        scale_ratios=(0.95, 1.0, 1.05),
        min_pixel_score=COOKING_RECIPE_PIXEL_SCORE,
        minimum_safe_threshold=COOKING_RECIPE_TEMPLATE_SCORE,
    )
    for recipe in COOKING_RECIPE_TEMPLATES
}
# Identity must survive the disabled card's dark overlay.  Brightness is
# evaluated separately so a recognized disabled recipe can be skipped.
COOKING_IDENTITY_SPECS = {
    recipe: replace(spec, min_pixel_score=None, min_zncc_score=0.85)
    for recipe, spec in COOKING_RECIPE_SPECS.items()
}
COOKING_TEMPLATE_DIR = (
    Path(__file__).resolve().parents[3] / "recognition-assets" / "template-assets"
)
COOKING_DETAIL_TEMPLATE = TemplateSpec(
    "料理详情开始控件",
    COOK_SUBMENU_TEMPLATE.file_name,
    COOKING_RECIPE_TEMPLATE_SCORE,
    relative_roi=COOKING_START_SEARCH_ROI,
    scale_ratios=(0.95, 1.0, 1.05),
    min_pixel_score=COOKING_RECIPE_PIXEL_SCORE,
    minimum_safe_threshold=COOKING_RECIPE_TEMPLATE_SCORE,
)
COOKING_BACK_TEMPLATE = TemplateSpec(
    "料理返回按钮",
    "image/green/BackButGe.png",
    0.90,
    relative_roi=COOKING_BACK_ROI,
    minimum_safe_threshold=0.90,
    min_zncc_score=0.80,
)


MAIN_COOKING_RECIPES = (*DEFAULT_COOKING_RECIPES, FINAL_COOKING_RECIPE)


def _ticked_in_click_order(raw, known) -> tuple[str, ...]:
    """The known dishes in ``raw``, in the order they were saved (= ticked).

    A dish saved twice counts once, at its first place; names the game no
    longer has are dropped.
    """

    values = split_items(raw if isinstance(raw, str) else tuple(raw or ()))
    return tuple(dict.fromkeys(dish for dish in values if dish in known))



def _stopping() -> bool:
    """A stop (or the player taking over) is unwinding the cooking right now."""
    from src.utils.stop_exc import stopping

    return stopping()

class CookingRecipeOutcome(str, Enum):
    COOKED = "cooked"
    UNAVAILABLE = "unavailable"
    # 列表中未识别到该配方：保持原门禁不放宽，直接跳过制作下一个，
    # 结束时以警报汇总说明（BUG-20260913-04 维护者口径）。
    ABSENT = "absent"
    FAILED = "failed"


@dataclass(frozen=True)
class CookingListSnapshot:
    frame: object
    recipe_match: MatchResult


@dataclass(frozen=True)
class CookingDetailSnapshot:
    frame: object
    start_match: MatchResult
    enabled: bool
    bright_ratio: float


class _CookingProgress:
    """「制作中.. N%」 of the batch being waited for (YES-BD2 #192).

    A new percent is the game working; the same percent is one server request
    taking long, waited for like any loading (LOADING_MAX_SECONDS)."""

    def __init__(self, now: float):
        self.text = ""  # as last read, kept for the warning
        self.showing = False
        self.moved_at = now
        self.look_at = now + COOKING_PROGRESS_LOOK_SECONDS

    def due(self, now: float) -> bool:
        return now >= self.look_at

    def note(self, text: str, now: float) -> None:
        self.look_at = now + COOKING_PROGRESS_LOOK_SECONDS
        self.showing = bool(text)
        if text and text != self.text:
            self.text = text
            self.moved_at = now

    def cooking(self, now: float) -> bool:
        return self.showing and now - self.moved_at < LOADING_MAX_SECONDS


def _character_coverage(expected: str, observed: str) -> float:
    expected_text = normalize_text(expected)
    observed_text = normalize_text(observed)
    if not expected_text:
        return 0.0
    available = Counter(observed_text)
    matched = 0
    for character in expected_text:
        if available[character] <= 0:
            continue
        available[character] -= 1
        matched += 1
    return matched / len(expected_text)


def _has_positive_quantity(text: str) -> bool:
    return any(int(value) > 0 for value in re.findall(r"\d+", normalize_text(text)))


class CookingFlowMixin:
    """Cooking flow next to the trade merchant, one proven step at a time
    (mouse first; Esc only where two 返回 presses did not leave a page)."""

    def run_cooking(self) -> bool:
        selected = self._selected_cooking_recipes()
        if not selected:
            self.task.log_info("料理：未选择料理，跳过制作。")
            return True

        unsupported = tuple(
            recipe for recipe in selected if recipe not in COOKING_RECIPE_SPECS
        )
        if unsupported:
            self.task.log_warning(f"料理：配置包含不支持的料理：{'、'.join(unsupported)}。")
            return False

        missing_templates = tuple(
            recipe
            for recipe in selected
            if not (
                COOKING_TEMPLATE_DIR / COOKING_RECIPE_SPECS[recipe].file_name
            ).is_file()
        )
        if missing_templates:
            self.task.log_warning(
                "料理：缺少配方模板，暂不执行本轮："
                f"{'、'.join(missing_templates)}。"
            )
            return False

        # Buying now comes first (user, 2026-09-28: today's ingredients are
        # cooked the same day), and it leaves the shop open.
        if getattr(self, "_buy_completed_in_current_shop", False):
            left = self.navigator.leave_shop_to_merchant()
            self._buy_completed_in_current_shop = False
            if not left.success:
                self.task.log_warning(f"料理：{left.message}")
                return False

        pending = selected

        self._cooking_opened = False
        if not getattr(self, "_group_switched", False):
            self._group_before_cooking = None
        # else: an earlier try switched the player's group and could not put
        # it back off the field; this one does (每日跑商 does a failed 料理
        # again from home, which found cooking already shown and left the
        # player on the cooking group).
        flow_success = False
        unavailable: list[str] = []
        absent: list[str] = []
        cooked: list[str] = []
        stopped_at = ""
        self._cooking_wait_ended = ""
        try:
            self._list_snapshot_cache = None
            if self._enter_cooking_list():
                flow_success = True
                for recipe in pending:
                    outcome = self._cook_one_recipe(recipe)
                    if outcome is CookingRecipeOutcome.COOKED:
                        cooked.append(recipe)
                        self._status("料理进度", f"已完成：{'、'.join(cooked)}")
                        if self._cook_remaining_batches(recipe):
                            continue
                        self.task.log_warning(f"料理：{recipe} 接着再做时没完成，停止后续料理。")
                        flow_success = False
                        stopped_at = recipe
                        break
                    if outcome is CookingRecipeOutcome.UNAVAILABLE:
                        unavailable.append(recipe)
                        continue
                    if outcome is CookingRecipeOutcome.ABSENT:
                        absent.append(recipe)
                        continue
                    self.task.log_warning(f"料理：{recipe} 未完成，停止后续料理。")
                    flow_success = False
                    stopped_at = recipe
                    break
        finally:
            exited = True
            if self._cooking_opened:
                exited = self._leave_cooking_to_q_sp6()
                flow_success = flow_success and exited
            self._restore_skill_group(stopped=_stopping(), on_field=exited)
            if unavailable:
                self.task.log_info(
                    "料理：材料不足（图标变灰或按钮不可用），这次跳过："
                    f"{'、'.join(unavailable)}。"
                )
            if absent:
                self.task.log_warning(
                    f"当前未识别到食谱：{'、'.join(absent)}",
                    notify=True,
                )
            if cooked:
                self.task.log_info(f"料理：本次已完成 {'、'.join(cooked)}。")
            if not flow_success:
                why = self._cooking_wait_ended
                if stopped_at and (why or absent):
                    # 「最后」 of the 问题摘要 is the last warning: a dish that is
                    # only not in the list hid why it stopped (YES-BD2 #192).
                    self.task.log_warning(
                        f"料理：停在 {stopped_at}" + (f"：{why}" if why else "，后面的料理没做") + "。"
                    )
                self._status("料理状态", "失败")
        return flow_success

    def _cook_remaining_batches(self, recipe: str) -> bool:
        """After a batch: cook the same dish again while its card stays bright.

        One batch is 10000 at most, so plenty of ingredients leave the card
        bright.  Grey (or gone from the list) ends it; False only when a
        further batch failed halfway.
        """

        for batch in range(2, COOKING_BATCH_LIMIT + 1):
            outcome = self._cook_one_recipe(recipe, again=True)
            if outcome is CookingRecipeOutcome.COOKED:
                self.task.log_info(f"料理：{recipe} 材料还够，已做第{batch}次。")
                self._status("料理进度", f"{recipe} 第{batch}次")
                continue
            return outcome is not CookingRecipeOutcome.FAILED
        self.task.log_warning(
            f"料理：{recipe} 已连续做了{COOKING_BATCH_LIMIT}次图标还是亮的，先做下一道。"
        )
        return True

    def _extra_cooking_recipes(self) -> tuple[str, ...]:
        """额外料理 the player left ticked, once the 2026-11-19 update sells them.

        Before that the old sale table still sells their ingredients (Leo
        2026-11-10 「賣的部分先維持舊的直到19號」), so they are not cooked yet.
        """

        try:
            sale_date = sale_price_calendar_date(self._current_market_time())
        except AttributeError:
            sale_date = None  # no run clock (a bare helper): today's date
        if table_for(sale_date) != NEXT_TABLE:
            return ()
        # The setting's default ticks them all (a dish added later is ticked on
        # load, MapTradeTask._tick_new_extra_dishes); a config without it cooks none.
        return _ticked_in_click_order(
            self.task.config.get(EXTRA_COOKING_KEY) or (), EXTRA_COOKING_RECIPES
        )

    def _selected_cooking_recipes(self) -> tuple[str, ...]:
        # Each group is cooked in the order the player ticked its dishes (a
        # player 2026-12-01 「按照自己点的顺序」, Leo 「按照分類 一樣最上面那塊先
        # 只是可以在分類中微調」): the groups keep their order (regular dishes,
        # 5 星料理, 街头烤鸡肉串 last, then 额外料理), only the dishes inside
        # one move.  The page saves a ticked dish at the end of its list; the
        # default lists and every list saved before are in the old order.
        optional = _ticked_in_click_order(
            self.task.config.get("5星料理", []), OPTIONAL_COOKING_RECIPES
        )
        # Each regular dish can be unticked (review 2026-09-27: players keep
        # different ingredients); 街头烤鸡肉串 stays last.
        raw_main = self.task.config.get("料理清单", list(MAIN_COOKING_RECIPES))
        main = _ticked_in_click_order(raw_main, DEFAULT_COOKING_RECIPES)
        chosen = _ticked_in_click_order(raw_main, MAIN_COOKING_RECIPES)
        final = (FINAL_COOKING_RECIPE,) if FINAL_COOKING_RECIPE in chosen else ()
        # 额外料理 have the lowest priority: after everything else.
        return (*main, *optional, *final, *self._extra_cooking_recipes())

    def _enter_cooking_list(self) -> bool:
        arrived = self.navigator.go_to_trade_merchant()
        if not arrived.success:
            self.task.log_warning(f"料理：{arrived.message}")
            return False
        if not self.navigator.wait_for_q_sp6_sandbox(COOKING_EXIT_TIMEOUT):
            self.task.log_warning("料理：未确认站在商人旁的箱庭。")
            return False
        if not self._open_cooking_skill():
            self._say_cooking_skill_missing()
            return False
        self._cooking_opened = True
        listed = self._wait_for_cooking_list(COOKING_RECLICK_AFTER)
        if listed is None:
            if self._reclick_cooking_skill():
                self._status("料理状态", "料理列表未出现，技能图标仍在，已补点一次")
            listed = self._wait_for_cooking_list(COOKING_PAGE_TIMEOUT - COOKING_RECLICK_AFTER)
        if listed is None:
            self.task.log_warning("料理：点击制作料理技能后未确认一页式料理列表。")
            return False
        self._status("料理状态", "料理列表已确认")
        return True

    def _open_cooking_skill(self) -> bool:
        """Click the cooking skill, switching skill groups until it shows."""

        self._cooking_groups = {}
        if self.vision.click_stable_template(
            COOKING_ICON.template,
            timeout=COOKING_ICON_QUICK_TIMEOUT,
            after_sleep=0.0,
        ):
            return True
        if not getattr(self, "_group_switched", False):
            # The player's own group (Leo keeps 跑图 on group 2): put back
            # after cooking, never left on the cooking group (4K 2026-10-10).
            self._group_before_cooking = self._read_skill_group()
        for index, point in enumerate(COOKING_SKILL_GROUP_POINTS, start=1):
            self._status("料理状态", f"切换技能组{index}")
            self._group_switched = True
            self.task.operate_click(*point, after_sleep=0.0)
            self.task.sleep(COOKING_SKILL_GROUP_SWITCH_SETTLE_SECONDS)
            if self.vision.click_stable_template(
                COOKING_ICON.template,
                timeout=COOKING_ICON_QUICK_TIMEOUT,
                after_sleep=0.0,
            ):
                return True
            self._cooking_groups[index] = self._group_holds(index)
        return False

    def _group_holds(self, group: int) -> tuple[str, ...] | None:
        """What slots 1-5 of ``group`` hold, None when another group is still
        on screen (a swallowed press) or not all are told for sure (only asked on the merchant's field, after the cooking icon was
        not found)."""
        capture = getattr(self.vision, "capture", None)
        if not callable(capture):
            return None
        try:
            frame = capture()
            if selected_skill_group(frame) != group:
                return None
            return skill_layout.group_holds(ActionIconDetector(self.vision), frame)
        except Exception:  # a frame it cannot read says nothing
            reraise_if_stopping()
            return None

    def _say_cooking_skill_missing(self) -> None:
        """No 制作料理 in any group: the player's bar, in their words.

        YES-BD2 #168 (Leo 2026-12-21 「要讓用戶看摘要知道問題在哪裡」): the
        player read 「三个技能组中都未稳定识别到制作料理技能」 and could not
        tell it was their own empty bar.  The tool's line stays for the
        author; the 【需要你处理】 line says what to do.

        YES-BD2 #204: groups 2 and 3 were empty and group 1 held 制作装备, 探查,
        吸收 and 炼金术, all made out; the player was still told to send a
        report if the skill was there, and sent one.  Every slot told for sure
        and none of them 料理 is the player's part, said as such."""
        self.task.log_warning("料理：三个技能组中都未稳定识别到制作料理技能。")
        held = getattr(self, "_cooking_groups", {})
        proven = len(held) == len(COOKING_SKILL_GROUP_POINTS) and all(
            names is not None and "料理" not in names for names in held.values()
        )
        if proven:
            # Home and back shows the same bar: no redo.
            what = (
                f"技能栏三组里都没有「制作料理」（{skill_layout.groups_text(held)}）"
                if any(held.values())
                else "右下角技能栏三组都是空的（1~5 格都是「+」），没有「制作料理」可以点"
            )
            player_fix.say(
                self.task,
                what,
                "请在游戏里把「制作料理」放到技能栏（哪一组都可以），再跑一次",
                no_redo=True,
            )
            return
        player_fix.say(
            self.task,
            "技能栏三组里都没找到「制作料理」",
            "请把「制作料理」放到技能栏（哪一组都可以）；已经放了还这样，请用「一键回报」发给作者",
        )

    def _read_skill_group(self) -> int | None:
        """The selected group on the field; an unclear read (a toast over the
        buttons) is looked at again for a few seconds."""
        capture = getattr(self.vision, "capture", None)
        if not callable(capture):
            return None
        return read_skill_group_waiting(capture, self.task.sleep)

    def _restore_skill_group(self, *, stopped: bool = False, on_field: bool = True) -> None:
        """Back to the group the player had before cooking switched it."""

        if not getattr(self, "_group_switched", False):
            return
        before = getattr(self, "_group_before_cooking", None)
        if not on_field:
            # The group buttons' places are pressed only on the field: off
            # it they may land on whatever page is still open.  Still
            # switched: a 料理 done again puts it back.
            self.task.log_warning(
                "料理：没确认回到箱庭，技能组没有切回"
                + (f"（原本是第{before}组）" if before is not None else "")
                + "，请检查技能栏。"
            )
            return
        self._group_switched = False
        if stopped:
            # Stop (or the player's own mouse) means no more presses.
            if before is not None:
                self.task.log_warning(
                    f"料理：停止时技能组可能还在料理那一组，原本是第{before}组，请切回去。"
                )
            return
        if before is None:
            self.task.log_warning("料理：切换技能组前没认出原本是第几组，没有切回，请检查技能栏。")
            return
        now = self._read_skill_group()
        if now == before:
            self.task.log_info(f"料理：技能组已是原本的第{before}组。")
            return
        point = COOKING_SKILL_GROUP_POINTS[before - 1]
        self.task.operate_click(*point, after_sleep=0.0)  # 不用确认：下面读技能组确认
        self.task.sleep(COOKING_SKILL_GROUP_SWITCH_SETTLE_SECONDS)
        after = self._read_skill_group()
        if after is not None and after != before:
            # Read clearly as another group: the press was swallowed (or
            # landed on a toast).  The group button is harmless: once more.
            self.task.operate_click(*point, after_sleep=0.0)  # 不用确认：下面读技能组确认
            self.task.sleep(COOKING_SKILL_GROUP_SWITCH_SETTLE_SECONDS)
            after = self._read_skill_group()
        if after == before:
            self.task.log_info(f"料理：离开料理，技能组从第{now or '?'}组切回原本的第{before}组。")
        else:
            self.task.log_warning(
                f"料理：想把技能组切回原本的第{before}组，但现在认到的是"
                f"{f'第{after}组' if after else '认不出'}，请检查技能栏。"
            )

    def _reclick_cooking_skill(self) -> bool:
        """Press the cooking skill again only while it is still stably shown."""

        # click_stable_template agrees over several frames before it clicks;
        # once the list covers the field the icon is gone and nothing is pressed.
        return bool(
            self.vision.click_stable_template(
                COOKING_ICON.template,
                timeout=0.5,
                after_sleep=0.0,
            )
        )

    def _recipe_card_still_listed(self, spec: TemplateSpec) -> tuple[object, MatchResult] | None:
        """The recipe card on 2 list reads in a row (its press was swallowed)."""

        found = None
        for look in range(COOKING_RECLICK_HITS):
            if look:
                self.task.sleep(COOKING_POLL_INTERVAL)
            snapshot = self._cooking_list_snapshot()
            if snapshot is None:
                return None
            match = self.vision.match(snapshot.frame, spec)
            if not self.vision.passes(match, spec):
                return None
            found = (snapshot.frame, match)
        return found

    def _cook_one_recipe(
        self,
        recipe: str,
        *,
        again: bool = False,
    ) -> CookingRecipeOutcome:
        # Skipping a grey or absent recipe changes nothing on screen, so the
        # same list frame serves the next recipe: re-reading it for each one
        # matched all 15 recipe templates every time (~4 s per recipe at 4K,
        # live 2026-09-27).  Any click clears the cached frame.
        list_snapshot = getattr(self, "_list_snapshot_cache", None)
        self._list_snapshot_cache = None
        if list_snapshot is None:
            list_snapshot = self._wait_for_cooking_list(2.0)
        if list_snapshot is None:
            self.task.log_warning(f"料理：选择 {recipe} 前料理列表未确认。")
            return CookingRecipeOutcome.FAILED

        spec = COOKING_IDENTITY_SPECS[recipe]
        recipe_match = self.vision.match(list_snapshot.frame, spec)
        if not self.vision.passes(recipe_match, spec):
            # 维护者口径：保持原门禁不放宽，未识别到即跳过并制作下一个，
            # 不降低阈值、不做复扫，结束时的警报统一说明（BUG-20260913-04）。
            self.task.log_info(
                f"料理：一页料理列表中未识别到 {recipe}，跳过并继续后续料理。"
            )
            self._list_snapshot_cache = list_snapshot
            return CookingRecipeOutcome.ABSENT
        enabled = self._cooking_card_enabled(list_snapshot.frame, recipe_match)
        settled = getattr(self, "_settled_list_frame", None) is list_snapshot.frame
        for _look in range(0 if settled else COOKING_CARD_RELOOKS):
            if enabled:
                break
            # Grey or unclear may be a card still fading in (identity passes
            # on a dark card): look again on fresh frames before skipping
            # the dish or failing every later one.
            self.task.sleep(0.5)
            frame = self.vision.capture()
            fresh = self.vision.match(frame, spec)
            if not self.vision.passes(fresh, spec):
                continue
            list_snapshot = CookingListSnapshot(frame, fresh)
            recipe_match = fresh
            enabled = self._cooking_card_enabled(frame, fresh)
            # A frame taken after these waits is past any fade: later dishes
            # judged on the same cached list need no more looks.
            self._settled_list_frame = frame
        if enabled is None:
            # 亮度状态不明确仍是识别失败：退出前保存实际识别原帧供报告取证。
            self._record_recipe_list_evidence(
                list_snapshot.frame,
                recipe,
                spec,
                recipe_match,
            )
            self.task.log_warning(f"料理：{recipe} 图标亮度状态不明确。")
            return CookingRecipeOutcome.FAILED
        if not enabled:
            if again:
                self.task.log_info(f"料理：{recipe} 材料用完了（图标变灰），做下一道。")
            else:
                self.task.log_info(f"料理：{recipe} 列表图标变灰，跳过。")
            self._list_snapshot_cache = list_snapshot
            return CookingRecipeOutcome.UNAVAILABLE
        self._status(
            f"料理-{recipe}点击中心",
            (
                f"center={recipe_match.center}, match={recipe_match.score:.3f}, "
                f"pixel={recipe_match.pixel_score:.3f}"
            ),
        )
        self.vision.click_client(recipe_match.center, list_snapshot.frame.shape, after_sleep=0.0)

        detail = self._wait_for_cooking_detail(recipe, COOKING_RECLICK_AFTER)
        if detail is None:
            still = self._recipe_card_still_listed(spec)
            if still is not None:
                self._status("料理状态", f"{recipe} 详情未出现，列表仍在，补点一次")
                self.vision.click_client(still[1].center, still[0].shape, after_sleep=0.0)
            detail = self._wait_for_cooking_detail(
                recipe, COOKING_PAGE_TIMEOUT - COOKING_RECLICK_AFTER
            )
        if detail is None:
            self.task.log_warning(f"料理：点击 {recipe} 后未确认对应详情页。")
            self._recover_cooking_list()
            return CookingRecipeOutcome.FAILED
        if not detail.enabled:
            self.task.log_info(f"料理：{recipe} 当前材料不足或制作按钮不可用。")
            if not self._return_from_detail_to_list(recipe):
                return CookingRecipeOutcome.FAILED
            return CookingRecipeOutcome.UNAVAILABLE

        ready = self._select_max_cooking_quantity(recipe)
        if ready is None:
            self.task.log_warning(f"料理：{recipe} 读不到 MAX，按固定位置后也没回到可制作的详情页，停止制作。")
            self._recover_cooking_list()
            return CookingRecipeOutcome.FAILED
        self._status(
            f"料理-{recipe}开始点击中心",
            (
                f"center={ready.start_match.center}, "
                f"match={ready.start_match.score:.3f}, "
                f"pixel={ready.start_match.pixel_score:.3f}"
            ),
        )
        # The bar of the batch before stays a few seconds after it, also
        # over the next batch's 制作中 (2K 2026-11-19: 「水果冰沙×10000」 of
        # batch 1 was taken for batch 2, 返回 pressed while it cooked).
        earlier_bar = self._cooking_result_bar(ready.frame, recipe, f"料理-{recipe}开始前结果条")
        self.vision.click_client(
            ready.start_match.center,
            ready.frame.shape,
            after_sleep=0.0,
        )
        if not self._wait_for_cooking_started(recipe, COOKING_START_TIMEOUT):
            self.task.log_warning(f"料理：{recipe} 点击后未确认制作按钮变灰。")
            self._recover_cooking_list()
            return CookingRecipeOutcome.FAILED
        if self._wait_for_cooking_result(
            recipe, COOKING_COMPLETION_TIMEOUT, earlier_bar=earlier_bar
        ) is None:
            self.task.log_warning(f"料理：{recipe} 制作超时，未确认结果条。")
            self._recover_cooking_list()
            return CookingRecipeOutcome.FAILED
        trade_detail.note_dish(self, recipe, getattr(self, "_last_cooking_result_text", ""))
        if not self._return_from_detail_to_list(recipe):
            self.task.log_warning(f"料理：{recipe} 结果已确认，但未恢复料理列表。")
            return CookingRecipeOutcome.FAILED
        return CookingRecipeOutcome.COOKED

    def _wait_for_cooking_list(self, timeout: float) -> CookingListSnapshot | None:
        started = monotonic()
        end_at = started + max(0.0, timeout)
        while True:
            # The card that matched last time first; all fifteen only after a
            # moment.  A read while the cards were still fading in scanned all
            # fifteen and cost 3.5 s per dish (live 2K 2026-10-01).
            quick = monotonic() - started < COOKING_LIST_QUICK_SECONDS
            snapshot = self._cooking_list_snapshot(quick=quick)
            if snapshot is not None:
                return snapshot
            if monotonic() >= end_at:
                return None
            self.task.sleep(COOKING_POLL_INTERVAL)

    def _cooking_list_snapshot(self, frame=None, *, quick: bool = False) -> CookingListSnapshot | None:
        frame = self.vision.capture() if frame is None else frame
        # The cheap header read first, then stop at the first recipe card
        # that matches: matching all 15 recipes on every read froze each dish
        # 6-9 s at 2K (live 2026-09-29).  Only the frame is used afterwards.
        header = self.vision.ocr_text(
            frame,
            "料理列表标题",
            relative_roi=COOKING_HEADER_ROI,
            target_height=ocr_size.READ_HEIGHT,
        )
        if not is_cooking_title(self.vision.simplify(header)):  # 有备案：等列表的循环里下一轮再看
            return None
        specs = list(COOKING_IDENTITY_SPECS.values())
        last = getattr(self, "_last_list_spec", None)
        if last in specs:
            specs.remove(last)
            specs.insert(0, last)
            if quick:
                specs = [last]
        for spec in specs:
            if not (COOKING_TEMPLATE_DIR / spec.file_name).is_file():
                continue
            result = self.vision.match(frame, spec)
            if self.vision.passes(result, spec):
                self._last_list_spec = spec
                return CookingListSnapshot(frame, result)
        return None

    def _record_recipe_list_evidence(
        self,
        frame,
        recipe: str,
        spec: TemplateSpec,
        recipe_match: MatchResult,
    ) -> None:
        """退出料理页之前保存身份识别失败原帧，报告按 *_failed 收录。"""
        try:
            evidence = self.task.save_frame(f"cooking_{recipe}_failed", frame)
        except Exception as exc:
            self.task.log_warning(f"料理：{recipe} 识别证据帧保存失败：{exc}")
            return
        zncc = getattr(recipe_match, "zncc_score", -1.0)
        self.task.log_warning(
            f"料理：{recipe} 识别证据已保存 {evidence.name}；"
            f"模板={spec.file_name}，"
            f"阈值={spec.threshold:.2f}，"
            f"match={recipe_match.score:.4f}，"
            f"pixel={recipe_match.pixel_score:.4f}，"
            f"zncc={zncc:.4f}。"
        )

    @staticmethod
    def _cooking_card_enabled(frame, match: MatchResult) -> bool | None:
        x, y = match.position
        width, height = match.size
        gray = to_gray(frame)
        if width <= 0 or height <= 0 or x < 0 or y < 0:
            return None
        card = gray[y:y + height, x:x + width]
        if card.shape != (height, width):
            return None
        # The beige card background is shared across dishes, including dark
        # food icons.  Sample its left strip, outside the food and star art.
        strip = card[height // 4:3 * height // 4, :max(1, width // 12)]
        brightness = float(strip.mean())
        if brightness <= 85:
            return False
        if brightness >= 115:
            return True
        return None

    def _wait_for_cooking_detail(
        self,
        recipe: str,
        timeout: float,
    ) -> CookingDetailSnapshot | None:
        end_at = monotonic() + max(0.0, timeout)
        while True:
            snapshot = self._cooking_detail_snapshot(recipe)
            if snapshot is not None:
                return snapshot
            if monotonic() >= end_at:
                return None
            self.task.sleep(COOKING_POLL_INTERVAL)

    def _select_max_cooking_quantity(self, recipe: str) -> CookingDetailSnapshot | None:
        for attempt in range(1, COOKING_QUANTITY_ATTEMPTS + 1):
            if self._click_quantity_choice(recipe, COOKING_MAX_CHOICE):  # 不用确认：循环里没按到 MAX 再按，最后按固定位置
                ready = self._wait_for_cooking_detail(recipe, COOKING_QUANTITY_VERIFY_SECONDS)
                if ready is not None and ready.enabled:
                    return ready
            self.task.log_info(
                f"料理：{recipe} 第 {attempt}/{COOKING_QUANTITY_ATTEMPTS} 次"
                "未按到 MAX 按钮。"
            )
            # The quantity buttons may not have drawn yet: retries back to back
            # spent all three attempts within OCR time.
            self.task.sleep(0.5)
        # Last resort: MAX is harmless, so press where it always sits.
        detail = self._cooking_detail_snapshot(recipe)
        if detail is None or not detail.enabled:
            return None
        self._status(f"料理-{recipe}数量点击中心", f"MAX 固定位置 {COOKING_MAX_FIXED_POINT}")
        self.task.log_info(f"料理：{recipe} 读不到 MAX，改按固定位置。")
        self.vision.click_reference(*COOKING_MAX_FIXED_POINT, after_sleep=0.0)  # 不用确认：已是 MAX 时画面不变，下一步读详情页
        self.task.sleep(COOKING_QUANTITY_CLICK_SETTLE_SECONDS)
        ready = self._wait_for_cooking_detail(recipe, COOKING_QUANTITY_VERIFY_SECONDS)
        if ready is not None and ready.enabled:
            return ready
        return None

    def _cooking_detail_snapshot(
        self,
        recipe: str,
        frame=None,
    ) -> CookingDetailSnapshot | None:
        frame = self.vision.capture() if frame is None else frame
        start = self.vision.match(frame, COOKING_DETAIL_TEMPLATE)
        if not self.vision.passes(start, COOKING_DETAIL_TEMPLATE):
            return None
        header = self.vision.ocr_text(
            frame,
            "料理详情标题",
            relative_roi=COOKING_HEADER_ROI,
            target_height=ocr_size.READ_HEIGHT,
        )
        if not is_cooking_title(self.vision.simplify(header)):  # 有备案：等详情的循环里下一轮再看
            return None
        name = self.vision.ocr_text(
            frame,
            f"料理详情-{recipe}",
            relative_roi=COOKING_DETAIL_NAME_ROI,
            target_height=ocr_size.READ_HEIGHT,
        )
        if (
            _character_coverage(recipe, self.vision.simplify(name))
            < COOKING_TEXT_CHARACTER_COVERAGE
        ):
            return None
        bright_ratio = self.vision.bright_neutral_ratio(
            frame,
            COOKING_START_BRIGHT_ROI,
        )
        enabled = (
            start.pixel_score >= COOKING_START_ENABLED_PIXEL_SCORE
            and bright_ratio >= COOKING_START_ENABLED_BRIGHT_RATIO
        )
        self._status(
            f"料理-{recipe}制作按钮",
            (
                f"{'可用' if enabled else '不可用'}; match={start.score:.3f}; "
                f"pixel={start.pixel_score:.3f}; bright={bright_ratio:.3f}"
            ),
        )
        return CookingDetailSnapshot(frame, start, enabled, bright_ratio)

    def _generic_cooking_detail_snapshot(self, frame=None) -> CookingDetailSnapshot | None:
        frame = self.vision.capture() if frame is None else frame
        start = self.vision.match(frame, COOKING_DETAIL_TEMPLATE)
        if not self.vision.passes(start, COOKING_DETAIL_TEMPLATE):
            return None
        header = self.vision.ocr_text(
            frame,
            "料理详情恢复标题",
            relative_roi=COOKING_HEADER_ROI,
            target_height=ocr_size.READ_HEIGHT,
        )
        if not is_cooking_title(self.vision.simplify(header)):  # 有备案：没认到就回主页整步再做一次
            return None
        bright_ratio = self.vision.bright_neutral_ratio(frame, COOKING_START_BRIGHT_ROI)
        return CookingDetailSnapshot(
            frame,
            start,
            (
                start.pixel_score >= COOKING_START_ENABLED_PIXEL_SCORE
                and bright_ratio >= COOKING_START_ENABLED_BRIGHT_RATIO
            ),
            bright_ratio,
        )

    def _click_quantity_choice(self, recipe: str, choice: str) -> bool:
        detail = self._cooking_detail_snapshot(recipe)
        if detail is None or not detail.enabled:
            return False
        wanted = normalize_text(choice)
        boxes = self.vision.ocr_boxes(
            detail.frame,
            f"料理-{recipe}数量选项",
            relative_roi=COOKING_QUANTITY_CHOICES_ROI,
            target_height=ocr_size.READ_HEIGHT,
        )
        for box in boxes:
            text = normalize_text(self.vision.simplify(str(getattr(box, "name", ""))))
            if text != wanted:
                continue
            attrs = tuple(getattr(box, key, None) for key in ("x", "y", "width", "height"))
            if any(value is None for value in attrs):
                continue
            x, y, width, height = (float(value) for value in attrs)
            center = (round(x + width / 2), round(y + height / 2))
            self._status(f"料理-{recipe}数量点击中心", f"{choice}: center={center}")
            self.vision.click_client(center, detail.frame.shape, after_sleep=0.0)
            self.task.sleep(COOKING_QUANTITY_CLICK_SETTLE_SECONDS)
            return True
        return False

    def _wait_for_cooking_started(self, recipe: str, timeout: float) -> bool:
        started = monotonic()
        end_at = started + max(0.0, timeout)
        bright_hits = 0
        reclicked = False
        while True:
            detail = self._cooking_detail_snapshot(recipe)
            if detail is not None and detail.bright_ratio < COOKING_START_ENABLED_BRIGHT_RATIO:
                self._status("料理状态", f"{recipe} 制作按钮已变灰")
                return True
            if monotonic() >= end_at:
                return False
            # A swallowed 开始 press leaves the button bright; press it
            # once more only then (a started cook greys it, so never twice).
            bright_hits = bright_hits + 1 if detail is not None and detail.enabled else 0
            if (
                not reclicked
                and bright_hits >= COOKING_RECLICK_HITS
                and monotonic() - started >= COOKING_RECLICK_AFTER
            ):
                reclicked = True
                bright_hits = 0
                self._status("料理状态", f"{recipe} 制作按钮仍亮，补点一次开始")
                self.vision.click_client(
                    detail.start_match.center, detail.frame.shape, after_sleep=0.0
                )
            self.task.sleep(COOKING_POLL_INTERVAL)

    def _cooking_result_bar(self, frame, recipe: str, name: str) -> str:
        """The result bar's text when it names ``recipe`` with a count, else ""."""
        text = self.vision.ocr_text(
            frame,
            name,
            relative_roi=COOKING_RESULT_ROI,
            target_height=ocr_size.READ_HEIGHT,
        )
        # What OCR read, kept for the warning when nothing matched: since
        # #582 the warning said only 「OCR=-」 (player v0.4.3 2026-11-19).
        self._last_result_bar_raw = str(text or "").strip()
        simplified = self.vision.simplify(text)
        if (
            _has_positive_quantity(simplified)
            and _character_coverage(recipe, simplified) >= COOKING_TEXT_CHARACTER_COVERAGE
        ):
            return text
        return ""

    def _cooking_progress(self, frame, recipe: str) -> str:
        """「製作中.. N%」 as read (normalized), "" when it does not show."""
        text = normalize_text(
            self.vision.simplify(
                self.vision.ocr_text(
                    frame,
                    f"料理-{recipe}制作中",
                    relative_roi=COOKING_PROGRESS_ROI,
                    target_height=ocr_size.READ_HEIGHT,
                )
            )
        )
        return text if COOKING_IN_PROGRESS_PATTERN.search(text) else ""

    def _cooking_in_progress(self, frame, recipe: str) -> bool:
        """「製作中.. N%」 shows: this batch is still cooking."""
        return bool(self._cooking_progress(frame, recipe))

    def _wait_for_cooking_result(self, recipe: str, timeout: float, *, earlier_bar: str = ""):
        """The result bar of the batch just started, with its detail page.

        Two checks, either one keeps waiting (2K 2026-11-19, two 10000
        batches): the bar is the one already on screen before 开始 (same
        count, not gone since, at most COOKING_EARLIER_BAR_HOLD_SECONDS), or
        「製作中」 still shows.  返回 does nothing while a batch cooks.

        ``timeout`` is for a screen without 「制作中.. N%」.  With one, the
        batch is waited for while its percent climbs (_CookingProgress).
        """
        started = monotonic()
        end_at = started + max(0.0, timeout)
        last_text = ""
        still = StillTimer()
        earlier_count = trade_detail.result_quantity(earlier_bar, recipe) if earlier_bar else None
        noted = set()
        progress = _CookingProgress(started)
        # ``timeout`` 0 is a single look, also at a batch that still cooks.
        batch_max = COOKING_BATCH_MAX_SECONDS if timeout > 0 else 0.0
        raw_bar = ""
        while True:
            frame = self.vision.capture()
            now = monotonic()
            stuck = still.still_for(frame, now) >= STUCK_SECONDS
            if progress.due(now) or ((stuck or now >= end_at) and not progress.showing):
                # A big batch cooks longer than STUCK_SECONDS and only the
                # small 「製作中.. N%」 changes: the picture looks still
                # (player v0.4.3 1080p 2026-11-19: 巧克力面包 given up after
                # 10 s, 返回 then ignored because it still cooked).
                was_showing = progress.showing
                progress.note(self._cooking_progress(frame, recipe), now)
                if progress.showing and "progress" not in noted:
                    noted.add("progress")
                    self._status("料理状态", f"{recipe} 还在制作中（{progress.text}），继续等")
                if was_showing and not progress.showing:
                    # Done cooking (or one unread look): time for its bar.
                    still.reset()
                    stuck = False
                    end_at = max(end_at, now + CHANGED_LOAD_SECONDS)
            halted = progress.showing and not progress.cooking(now)
            if progress.showing:
                stuck = False
                over = halted or now - started >= batch_max
            else:
                over = stuck or now >= end_at
            text = self._cooking_result_bar(frame, recipe, f"料理-{recipe}结果")
            raw_bar = getattr(self, "_last_result_bar_raw", "") or raw_bar
            last_text = text or last_text
            if not text or monotonic() - started >= COOKING_EARLIER_BAR_HOLD_SECONDS:
                earlier_count = None  # the earlier bar is gone: the next one is new
            if not text:
                pass  # no bar yet
            elif (
                earlier_count is not None
                and trade_detail.result_quantity(text, recipe) == earlier_count
            ):
                if "earlier" not in noted:
                    noted.add("earlier")
                    self._status("料理状态", f"{recipe} 结果条还是上一批的（{text}），等这一批做完")
            elif self._cooking_in_progress(frame, recipe):
                if "cooking" not in noted:
                    noted.add("cooking")
                    self._status("料理状态", f"{recipe} 还在制作中，结果条（{text}）不是这一批的")
            elif self._cooking_detail_snapshot(recipe, frame) is not None:
                self._status("料理状态", f"{recipe} 结果已确认：{text}")
                self._last_cooking_result_text = text
                return frame
            if over:
                self._cooking_wait_ended = self._cooking_wait_reason(progress, halted, stuck)
                self.task.log_warning(
                    f"料理：{recipe} 未识别到含料理名和数量的结果条，OCR={last_text or raw_bar or '-'}"
                    + ("（只看到上一批的结果条）" if "earlier" in noted else "")
                    + ("（还显示制作中）" if "cooking" in noted else "")
                    + (f"（最后看到{progress.text}）" if progress.text else "")
                    + (f"（画面 {STUCK_SECONDS:.0f} 秒没动）" if stuck else "")
                    + (f"（进度 {LOADING_MAX_SECONDS:.0f} 秒没动）" if halted else "")
                    + "。"
                )
                return None
            self.task.sleep(COOKING_POLL_INTERVAL)

    @staticmethod
    def _cooking_wait_reason(progress: _CookingProgress, halted: bool, stuck: bool) -> str:
        """Why the wait for a batch ended, in the player's words."""
        if halted:
            return f"{progress.text}停了 {LOADING_MAX_SECONDS:.0f} 秒没动，可能是网络卡住"
        if progress.showing:
            return f"等了 {COOKING_BATCH_MAX_SECONDS / 60:.0f} 分钟还没做完（{progress.text}）"
        if stuck:
            return f"按了制作后画面 {STUCK_SECONDS:.0f} 秒没动，没看到做好的提示"
        return "一直没看到做好的提示"

    def _return_from_detail_to_list(self, recipe: str) -> bool:
        detail = self._wait_for_cooking_detail(recipe, 2.0)
        if detail is None:
            return False
        return self._back_from_detail(detail.frame, context=f"{recipe}详情")

    def _recover_cooking_list(self) -> bool:
        if self._wait_for_cooking_list(1.0) is not None:
            return True
        detail = self._generic_cooking_detail_snapshot()
        if detail is None:
            return False
        return self._back_from_detail(detail.frame, context="料理详情恢复")

    def _back_from_detail(self, frame, *, context: str) -> bool:
        """返回 from a detail page until the list shows, pressed again once.

        YES-BD2 #13 (v0.1.21, 1080p, 2026-10-11): after 香草牛排 was cooked
        the detail page stayed up through the whole wait after one 返回
        (frames), and the same press on the way out worked.
        """
        end_at = monotonic() + COOKING_PAGE_TIMEOUT
        self._click_cooking_back(frame, context=context)  # 不用确认：详情页还在再按返回，再 Esc
        if self._wait_for_cooking_list(COOKING_RECLICK_AFTER) is not None:
            return True
        still = self._detail_still_shown()
        if still is not None:
            self.task.log_info(f"料理：{context}按返回后详情页还在，再按一次返回。")
            self._click_cooking_back(still, context=f"{context}补按")  # 不用确认：这就是补按
        remaining = max(COOKING_RECLICK_AFTER, end_at - monotonic())
        if self._wait_for_cooking_list(remaining) is not None:
            return True
        if self._escape_cooking_page(self._detail_still_shown, f"{context}按返回后详情页还在"):
            return self._wait_for_cooking_list(COOKING_RECLICK_AFTER) is not None
        return False

    def _escape_cooking_page(self, still_shown, seen: str) -> bool:
        """Esc once while the page still shows after its 返回 presses.

        Step 4 of docs/dev-notes/bug-prevention.md (Leo 「關不掉 就按ESC做
        備案」): Esc steps back one page wherever 返回 is, also when the 返回
        template did not match and the fixed point missed.  Only while the
        page is read on two frames: Esc on the field opens the game's quit
        dialog.
        """
        tap_escape = getattr(self.task, "tap_escape", None)
        if not callable(tap_escape) or still_shown() is None:
            return False
        self.task.log_info(f"料理：{seen}，改按 Esc。")
        return bool(tap_escape(after_sleep=0.5))

    def _back_on_field(self, seconds: float) -> bool:
        """The field next to the merchant within ``seconds`` (single probes, no warning).

        While the cooking list still reads (its header), the field is not
        probed: the page check there took ~5 s a look at 2K (Leo's run
        2026-12-04, 08:38:05-08:38:10), so the field was seen late."""
        end_at = monotonic() + seconds
        while True:
            if self._cooking_list_snapshot(quick=True) is None and self.navigator.wait_for_q_sp6_sandbox(0.0):
                return True
            if monotonic() >= end_at:
                return False
            self.task.sleep(COOKING_POLL_INTERVAL)

    def _list_still_shown(self):
        """The frame when the cooking list is read on 2 frames, else None."""
        frame = None
        for look in range(COOKING_RECLICK_HITS):
            if look:
                self.task.sleep(COOKING_POLL_INTERVAL)
            snapshot = self._cooking_list_snapshot()
            if snapshot is None:
                return None
            frame = snapshot.frame
        return frame

    def _detail_still_shown(self):
        """The frame when a cooking detail page is read on 2 frames, else None."""
        frame = None
        for look in range(COOKING_RECLICK_HITS):
            if look:
                self.task.sleep(COOKING_POLL_INTERVAL)
            detail = self._generic_cooking_detail_snapshot()
            if detail is None:
                return None
            frame = detail.frame
        return frame

    def _click_cooking_back(self, frame, *, context: str) -> None:
        back = self.vision.match(frame, COOKING_BACK_TEMPLATE)
        if self.vision.passes(back, COOKING_BACK_TEMPLATE):
            self._status(
                "料理返回按钮",
                (
                    f"{context}: center={back.center}, match={back.score:.3f}, "
                    f"pixel={back.pixel_score:.3f}, zncc={back.zncc_score:.3f}"
                ),
            )
            self.vision.click_client(back.center, frame.shape, after_sleep=0.0)
            return
        self._status("料理返回按钮", f"{context}: 模板未通过，使用已标定相对点")
        self.task.operate_click(*COOKING_BACK_POINT, after_sleep=0.0)

    def _leave_cooking_to_q_sp6(self) -> bool:
        # The cooking list first (a header read): there 返回 goes at once.
        # The field check first cost ~5 s on the list itself (Leo's 2K run
        # 2026-12-04: 08:37:58 → 08:38:04 before 返回 was pressed).
        list_snapshot = self._cooking_list_snapshot(quick=True)
        if list_snapshot is None:
            if self.navigator.wait_for_q_sp6_sandbox(0.0):
                self._cooking_opened = False
                return True
            if not self._recover_cooking_list():
                self.task.log_warning("料理：未确认详情页或列表页，未执行盲目返回点击。")
                return False
            list_snapshot = self._wait_for_cooking_list(1.0)
            if list_snapshot is None:
                return False
        self._click_cooking_back(list_snapshot.frame, context="料理列表")  # 不用确认：列表还在再按返回，再 Esc
        # A swallowed 返回 leaves the list up for the whole wait, as on the
        # detail page (YES-BD2 #13); press it once more while the list shows
        # (player v0.2.11 2026-10-24: 「退出后未确认回到商人旁的箱庭」).
        if not self._back_on_field(COOKING_RECLICK_AFTER):
            still = self._list_still_shown()
            if still is not None:
                self.task.log_info("料理：按返回后料理列表还在，再按一次返回。")
                self._click_cooking_back(still, context="料理列表补按")  # 不用确认：这就是补按
        if not self.navigator.wait_for_q_sp6_sandbox(COOKING_EXIT_TIMEOUT) and not (
            self._escape_cooking_page(self._list_still_shown, "按返回后料理列表还在")
            and self.navigator.wait_for_q_sp6_sandbox(COOKING_EXIT_TIMEOUT)
        ):
            self.task.log_warning("料理：退出后未确认回到商人旁的箱庭。")
            return False
        self._cooking_opened = False
        self._status("料理状态", "已退出到商人旁")
        return True
