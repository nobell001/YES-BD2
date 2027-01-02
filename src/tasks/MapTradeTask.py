from __future__ import annotations

import json
from pathlib import Path

from ok import Config
from ok.task.exceptions import FinishedException, TaskDisabledException
from ok.util.file import get_relative_path
from qfluentwidgets import FluentIcon

from src.compat.safe_json import write_text_atomic
from src.tasks import problem_report, run_report
from src.tasks.BaseBD2Task import BaseBD2Task, stuck_reason
from src.tasks.map_trade import trade_detail
from src.tasks.map_trade.asset_keep import (
    CONTRACT_KEEP_KEY,
    SELL_CONTRACTS_KEY,
    SELL_SLIMES_KEY,
    SLIME_KEEP_KEYS,
)
from src.tasks.map_trade.models import (
    EXTRA_COOKING_FIRST_SIX,
    EXTRA_COOKING_KEY,
    EXTRA_COOKING_RECIPES,
    OPTIONAL_COOKING_RECIPES,
)
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.phase_ledger import ONLY_INCOMPLETE_KEY, PhaseDeferred, PhaseLedger
from src.tasks.map_trade.progress import ProgressStore
from src.tasks.map_trade.sale_days import (
    OLD_TABLE,
    SALE_TABLE_KEY,
    bundled_sale_days,
    carry_checklists_over,
    day_items,
    describe_entry,
    every_sale_day,
    sale_day_key,
    table_for,
)
from src.tasks.map_trade.trade_place import DEFAULT_TRADE_PLACE, TRADE_PLACE_KEY, TRADE_PLACES
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_constants import split_items
from src.tasks.map_trade.trader_cooking import MAIN_COOKING_RECIPES
from src.tasks.map_trade.vision import Vision
from src.utils.frozen_screen import ConnectionLost, FrozenScreen, FrozenWatch
from src.utils.wait_limits import LOADING_MAX_SECONDS

LEGACY_VISION_THRESHOLD_KEY = "跑图跑商识图阈值"
LEGACY_OCR_THRESHOLD_KEY = "跑图跑商 OCR 阈值"
TRADE_VISION_THRESHOLD_KEY = "跑商识图阈值"
TRADE_OCR_THRESHOLD_KEY = "跑商 OCR 阈值"
MAP_VISION_THRESHOLD_KEY = "跑图识图阈值"
MAP_OCR_THRESHOLD_KEY = "跑图 OCR 阈值"
# How much of a failed phase's reason the 状态 line carries; the 问题摘要
# keeps the whole of it.
STATUS_WHY_CHARS = 120

def _config_path(name: str) -> Path:
    return Path(get_relative_path(Config.config_folder, f"{name}.json"))


def _read_config(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _trade_section_migration_values(legacy: dict) -> dict[str, bool]:
    """Map the previous trade switches to the three top-level sections."""

    migrated: dict[str, bool] = {}
    trade_enabled = bool(legacy.get("执行跑商", True))
    if "买" not in legacy and ({"执行跑商", "低价进货"} & legacy.keys()):
        migrated["买"] = trade_enabled and bool(legacy.get("低价进货", True))
    if "卖" not in legacy and ({"执行跑商", "最高价出售"} & legacy.keys()):
        migrated["卖"] = trade_enabled and bool(legacy.get("最高价出售", True))
    return migrated


# Hidden setting (ok-script hides "_" keys): the 额外料理 the saved ticks were
# chosen from, so a dish added later starts ticked like the first ones did.
EXTRA_COOKING_OPTIONS_KEY = "_额外料理选项"
# 收藏清单 got striped 「有剩可取消」 cells and a video link (2026-11-19): players
# who had the tool before are walked to it once after the update (Leo
# 2026-11-19 「更新後提醒用戶去打開新的收藏清單」; src/ui/shell/new_setting_notice.py).
FAVORITES_NOTICE_KEY = "_收藏清单更新提示"


def _tick_new_extra_dishes(legacy: dict, config) -> None:
    """Tick the 额外料理 added since the player's settings were saved.

    The setting stores the TICKED dishes, so 三文鱼芥末寿司 (Leo's sheet of
    2026-11-19) would read as switched off for everyone who saved the first
    six and never be cooked.  Once per added dish: a dish the player
    unticked stays unticked, and a dish unticked after this stays so.
    """

    known = legacy.get(EXTRA_COOKING_OPTIONS_KEY)
    if not isinstance(known, list):
        known = list(EXTRA_COOKING_FIRST_SIX) if EXTRA_COOKING_KEY in legacy else None
    saved = legacy.get(EXTRA_COOKING_KEY)
    if known is not None and isinstance(saved, (list, str)):
        raw = saved if isinstance(saved, str) else tuple(saved)
        # The saved order is the order the player ticked them = the cooking
        # order (2026-12-01): kept, the newly added dishes go at the end.
        ticked = [dish for dish in split_items(raw) if dish in EXTRA_COOKING_RECIPES]
        ticked += [dish for dish in EXTRA_COOKING_RECIPES if dish not in known]
        config[EXTRA_COOKING_KEY] = list(dict.fromkeys(ticked))
    config[EXTRA_COOKING_OPTIONS_KEY] = list(EXTRA_COOKING_RECIPES)


def _migrate_collection_config(legacy: dict) -> None:
    """Seed the new weekly card from the previous combined task config once."""

    target = _config_path("MapCollectionTask")
    if target.exists() or not legacy:
        return

    key_map = {
        "识别成功后等待秒数": "识别成功后等待秒数",
        LEGACY_VISION_THRESHOLD_KEY: MAP_VISION_THRESHOLD_KEY,
        LEGACY_OCR_THRESHOLD_KEY: MAP_OCR_THRESHOLD_KEY,
        "加载页面等待秒数": "加载页面等待秒数",
        "卡带单步重试次数": "卡带单步重试次数",
    }
    migrated = {
        new_key: legacy[old_key]
        for old_key, new_key in key_map.items()
        if old_key in legacy
    }
    if not migrated:
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(target, json.dumps(migrated, ensure_ascii=False, indent=4))


class MapAutomationTaskBase(BaseBD2Task):
    """Shared mouse-only plumbing for the daily trade and weekly map cards."""

    vision_threshold_key = LEGACY_VISION_THRESHOLD_KEY
    ocr_threshold_key = LEGACY_OCR_THRESHOLD_KEY
    task_log_name = "跑图跑商"
    diagnostic_prefix = "map_trade"

    def validate_config(self, key, value):
        if key not in {self.vision_threshold_key, self.ocr_threshold_key}:
            return None
        try:
            if not 0.0 < float(value) <= 1.0:
                return "阈值必须大于 0 且不超过 1。"
        except (TypeError, ValueError):
            return "阈值必须是数字。"
        return None

    # A phase that only makes sense after another one worked (料理 cooks what
    # 买 bought today): it is not run when that one failed.
    phase_needs: dict[str, str] = {}

    def _run_phases(self, navigator, phases, after_home=None) -> bool:
        completed: list[str] = []
        failed: list[str] = []
        skipped: list[str] = []
        # Skipped for a reason the player fixes in the game (on the report).
        held: list[str] = []
        # Home was not reached after a failed phase: nothing more is tried.
        stranded = False
        # Why the first failed phase failed, for the 状态 line.
        first_why = ""
        self.info_set("状态", f"{self.task_log_name}启动。")
        try:
            for index, (name, config_key, action) in enumerate(phases):
                if config_key is None:
                    enabled = True  # no switch: the phase always runs
                elif isinstance(config_key, (tuple, list, set)):
                    enabled = any(bool(self.config.get(key, True)) for key in config_key)
                else:
                    enabled = bool(self.config.get(config_key, True))
                if not enabled:
                    skipped.append(name)
                    continue
                needed = self.phase_needs.get(name)
                if needed in failed:
                    skipped.append(name)
                    self.log_info(f"{self.task_log_name}：{needed}没有成功，这次不做{name}。")
                    continue
                self.info_set("当前阶段", name)
                self.log_info(f"{self.task_log_name}：开始{name}。")
                try:
                    result = action()
                    success = bool(getattr(result, "success", result))
                    message = str(getattr(result, "message", ""))
                    if message:
                        self.log_info(f"{name}：{message}")
                    if success and getattr(result, "skipped", False):
                        # Nothing done, for a reason the player fixes in the
                        # game (no favourites to buy, 砍价 to star up): 跳过,
                        # with the reason on the report (Leo 2026-10-28).
                        skipped.append(name)
                        held.append(name)
                        run_report.add_skip_note(f"{name}跳过：{message}", getattr(result, "screen", None))
                    else:
                        (completed if success else failed).append(name)
                    if not success:
                        if message and not first_why:
                            first_why = message if len(phases) == 1 else f"{name}：{message}"
                        self._note_phase_problem("fail", f"{name}：{message}" if message else name)
                        self._save_diagnostic(f"{self.diagnostic_prefix}_{name}_failed")
                except (TaskDisabledException, FinishedException):
                    raise
                except ConnectionLost:
                    raise  # the other phases meet the same notice
                except FrozenScreen as exc:
                    # The stuck guard fired inside a phase.  Caught as a plain
                    # error it gave the 问题摘要 「买：」 with no reason, and the
                    # fired watch failed every later phase (a player's 1080p
                    # run, 2026-10-16).  Say why, start the watch over, go on.
                    why = stuck_reason(self, exc)
                    if getattr(self, "_frozen_watch", None) is not None:
                        self._frozen_watch = FrozenWatch()
                    failed.append(name)
                    first_why = first_why or f"{name}：{why}"
                    self._note_phase_problem("fail", f"{name}：{why}")
                    self.log_warning(f"{name}：{why}。")
                    self._save_diagnostic(f"{self.diagnostic_prefix}_{name}_frozen")
                except Exception as exc:
                    failed.append(name)
                    # No code text on the 状态 line; the 问题摘要 keeps it.
                    first_why = first_why or f"{name}出了程序错误（详情见问题摘要）"
                    self._note_phase_problem("error", f"{name}：{exc}")
                    self.log_error(f"{self.task_log_name}子流程失败：{name}。", exc)
                    self._save_diagnostic(f"{self.diagnostic_prefix}_{name}_error")
                if name not in failed or index + 1 == len(phases):
                    continue
                # Audit #14: a failed 买 or 料理 also stopped the day's 卖.
                # From the home screen the later phases still run; they stop
                # only when home is not reached.
                if not self._return_home_after_phases(navigator):
                    stranded = True
                    self.log_warning(
                        f"{self.task_log_name}：{name}失败后回不到主页，停止后续阶段。"
                    )
                    break
                if after_home is not None:
                    after_home()
                self.log_warning(f"{self.task_log_name}：{name}失败，已回到主页，继续后续阶段。")
        finally:
            if stranded or not self._return_home_after_phases(navigator):
                failed.append("返回章节主页")

        self.info_set("完成", "、".join(completed) or "-")
        self.info_set("失败", "、".join(failed) or "-")
        self.info_set("跳过", "、".join(skipped) or "-")
        if failed:
            # With the reason: 「跑图部分流程未完成。」 alone was all a player
            # saw (Leo 2026-11-20 「傳送門沒開 要說」); the run log row and a
            # batch's summary show this line.
            if not first_why and "返回章节主页" in failed:
                first_why = "做完后回不到章节主页"
            why = " ".join(first_why.split()).rstrip("。.；;")
            if len(why) > STATUS_WHY_CHARS:
                why = why[: STATUS_WHY_CHARS - 1] + "…"
            self.info_set(
                "状态",
                f"{self.task_log_name}部分流程未完成：{why}。"
                if why
                else f"{self.task_log_name}部分流程未完成。",
            )
            return False
        if held:
            # Not 「所有已开启流程完成」: something the player turned on was not
            # done (Leo 2026-10-28 「買跳過」 is told, not hidden).
            self.info_set("状态", f"{self.task_log_name}完成，{'、'.join(held)}跳过。")
            self.log_completion(
                f"{self.task_log_name}：{'、'.join(held)}跳过（原因见报告），其他已开启流程完成。"
            )
            return True
        self.info_set("状态", f"{self.task_log_name}完成。")
        self.log_completion(f"{self.task_log_name}：所有已开启流程完成。")
        return True

    def _return_home_after_phases(self, navigator) -> bool:
        """Home by the navigator, else by the generic back arrows and dialogs."""
        self.info_set("当前阶段", "返回章节主页")
        try:
            returned = navigator.return_home()
        except (TaskDisabledException, FinishedException, ConnectionLost):
            raise
        except FrozenScreen as exc:
            # The stuck guard, not a program error: say why in player words
            # (a player's v0.2.27 run logged it as 「返回章节主页异常。
            # Traceback」), and start the watch over, or the fired watch failed
            # the screenshot and the phase run again from home at once.
            why = stuck_reason(self, exc)
            self.log_warning(f"{self.task_log_name}：返回章节主页时{why}，改用通用返回。")
            self._save_diagnostic(f"{self.diagnostic_prefix}_return_home_frozen")
            if getattr(self, "_frozen_watch", None) is not None:
                self._frozen_watch = FrozenWatch()
            return self._recover_home_after_trade()
        except Exception as exc:
            self.log_error(f"{self.task_log_name}：返回章节主页异常。", exc)
            self._save_diagnostic(f"{self.diagnostic_prefix}_return_home_error")
            return self._recover_home_after_trade()
        if returned.success:
            return True
        self.log_warning(returned.message)
        self._save_diagnostic(f"{self.diagnostic_prefix}_return_home_error")
        from src.tasks.recovery import note_navigator_changed_nothing

        # Its presses changed nothing here: the generic way home goes on
        # with H and Esc instead of the same presses (player v0.4.6
        # 2026-11-20, 41 minutes on the 出售 page).
        note_navigator_changed_nothing(self, navigator)
        return self._recover_home_after_trade()

    def _note_phase_problem(self, how: str, note: str) -> None:
        """Keep the 问题摘要 moment before going home: the step, the reason
        and the screen where it failed.  Noted later, the summary said
        「停在 返回章节主页」 with the home screen (YES-BD2 issue #5)."""
        problem_report.note_problem(self, how, note)

    def _recover_home_after_trade(self) -> bool:
        """Never leave the game off home: fall back to back arrows and dialogs.

        The trade navigator only clicks on screens it recognises (live
        2026-09-27 it left the merchant menu open and stopped).
        """

        from src.tasks.recovery import recover_to_home

        if recover_to_home(self):
            self.log_info(f"{self.task_log_name}：已用通用返回回到主页。")
            return True
        return False

    def _save_diagnostic(self, name: str) -> None:
        try:
            self.save_frame(name, self.diagnostic_frame())
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_warning(f"诊断截图保存失败：{exc}")

class MapTradeTask(MapAutomationTaskBase):
    """Daily merchant task, separated from weekly map collection."""
    recover_home_on_failure = True
    # Leo 2026-11-05 「精煉 製作 爛裝跑商 救贖之塔 這些你就重作沒關係 資源量微乎其微」:
    # a failed or frozen run goes home and runs once more, like the others.
    frozen_retry = True
    # Started on another page (live 4K 2026-10-11, the Loyal Maid event page):
    # the trade navigator knows only its own screens, pressed nothing, and
    # 买 and 料理 were lost.  The generic way home runs first (Leo: 可以改).
    start_from_home = True

    vision_threshold_key = TRADE_VISION_THRESHOLD_KEY
    ocr_threshold_key = TRADE_OCR_THRESHOLD_KEY
    task_log_name = "跑商"
    diagnostic_prefix = "map_trade"
    # 料理 runs even when 买 failed: the bag still holds earlier ingredients,
    # and skipping it let 卖 sell them uncooked (player, 2026-10-19).  Dishes
    # without enough ingredients are grey and skipped anyway.
    status_keys = [
        "状态",
        "当前阶段",
        "导航状态",
        "主页小屋按钮",
        "主页亮度",
        "主页抽抽乐 OCR",
        "剧情角标",
        "Q_sp6商店点击",
        "Q_sp6商人前确认",
        "料理状态",
        "料理进度",
        "商品卡带页",
        "商品卡带页确认",
        "收藏重建进度",
        "购买库存日期",
        "价表来源",
        "出售价表日期",
        "完成",
        "失败",
        "跳过",
        "Log",
        "Warning",
        "Error",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "每日跑商"
        self.description = "每日按配置依次执行购买、制作料理和出售。"
        self.icon = FluentIcon.SHOPPING_CART
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = True

        self.default_config.update(
            {
                "制作料理": True,
                "料理清单": list(MAIN_COOKING_RECIPES),
                "5星料理": [],
                # Cooked last, from the game's 2026-11-19 update on.
                EXTRA_COOKING_KEY: list(EXTRA_COOKING_RECIPES),
                EXTRA_COOKING_OPTIONS_KEY: list(EXTRA_COOKING_RECIPES),
                FAVORITES_NOTICE_KEY: False,
                # 收藏重建周期 and 出售保险 were removed from the settings (Leo,
                # 2026-10-05: 「用處不大」); a saved value is dropped on load and
                # the trader falls back to never rebuilding / selling MAX.
                # Where to meet the merchant (Leo 2026-11-18): 广场 or 第一章;
                # the other place is the way out when the picked one fails.
                TRADE_PLACE_KEY: DEFAULT_TRADE_PLACE,
                "买": True,
                "卖": True,
                # 史莱姆 are an account asset: off, and no keep amount, until
                # the player says so (Leo 2026-11-10 「預設讓玩家自己填
                # 就算打開介面 沒有填就當不賣」).
                SELL_SLIMES_KEY: False,
                **{key: "" for key in SLIME_KEEP_KEYS},
                # 招募契约书 the same: off, and no number.
                SELL_CONTRACTS_KEY: False,
                CONTRACT_KEEP_KEY: "",
                TRADE_VISION_THRESHOLD_KEY: 0.72,
                TRADE_OCR_THRESHOLD_KEY: 0.20,
                "加载页面等待秒数": LOADING_MAX_SECONDS,
            }
        )
        self.config_description.update(
            {
                "制作料理": "购买后按优先级制作料理，全部选择 MAX；灰色料理跳过。",
                "料理清单": "要制作的料理（全部选择 MAX）；取消勾选的不做。街头烤鸡肉串总在最后。",
                "5星料理": "额外制作的白框五道料理，默认不选；街头烤鸡肉串始终最后制作。",
                EXTRA_COOKING_KEY: "2026-11-19 改版后开始出售的料理，排在最后制作；取消勾选的不做。",
                "买": (
                    "按每日08:00库存批次到跑商地点选的商人处砍价（梦幻广场的洛兹或第一章的无聊收集狂大叔，"
                    "选的地方进不去时改去另一处），"
                    "然后直接按「一键购买全部收藏」，买游戏里已收藏的商品。"
                ),
                "卖": (
                    "按每日23:00刷新后的日期，出售出售日历里当天已勾选的商品"
                    "（见下方每日出售清单）。"
                ),
                SELL_CONTRACTS_KEY: (
                    "每月1号（↑120%）在剧情游戏卡1卖掉多出来的招募契约书；默认不卖。"
                ),
                CONTRACT_KEEP_KEY: (
                    "至少要留到能招募几个5星角色（10本低一级可合成1本高一级，1本顶级招募1个5星）。"
                    "先留顶级，再留高级，最后留普通；加起来不够就一本都不卖。空着=不卖，填0=全卖。"
                ),
                SELL_SLIMES_KEY: (
                    "每月10号史莱姆涨到120%时，卖掉多出来的史莱姆。"
                    "只卖填了保留数量的颜色；没填的不卖。"
                ),
                **{
                    key: "这种史莱姆要留多少只；卖完剩下的数量会在这个数的-5%到+10%之间。不填就不卖。"
                    for key in SLIME_KEEP_KEYS
                },
                TRADE_VISION_THRESHOLD_KEY: "商店、导航与料理模板的最低匹配可信度。",
                TRADE_OCR_THRESHOLD_KEY: "商店文字和按钮识别的最低可信度。",
                "加载页面等待秒数": "进入卡带或传送后等待加载完成的最长秒数。",
            }
        )
        # One checklist per date of the bundled price table, all ticked by
        # default; unticked items are not sold that day (user, 2026-09-26).
        # Two tables are bundled (the game's 2026-11-19 update): the one that
        # sells now gives the options; a date only the other one has still
        # gets its setting, so its saved ticks are not dropped as unknown.
        self._sale_day_keys = []
        today = bundled_sale_days()
        # Unreadable right now: no checklist at all (load_config keeps the
        # saved ones), never an empty one that would read as "sell nothing".
        sale_days = every_sale_day() if today else []
        for day in sale_days:
            entries = today.get(day, ())
            key = sale_day_key(day)
            self._sale_day_keys.append(key)
            self.default_config[key] = day_items(entries)
            self.config_description[key] = (
                "、".join(describe_entry(entry) for entry in entries)
                + "。取消勾选的物品当天不卖。"
            )
        self.default_config[SALE_TABLE_KEY] = table_for()
        self.config_type.update(
            {
                "制作料理": {"sub_configs": {True: ["料理清单", "5星料理", EXTRA_COOKING_KEY]}},
                TRADE_PLACE_KEY: {"type": "drop_down", "options": list(TRADE_PLACES)},
                EXTRA_COOKING_KEY: {
                    "type": "multi_selection",
                    "options": list(EXTRA_COOKING_RECIPES),
                },
                "料理清单": {"type": "multi_selection", "options": list(MAIN_COOKING_RECIPES)},
                "5星料理": {
                    "type": "multi_selection",
                    "options": list(OPTIONAL_COOKING_RECIPES),
                },
                "卖": {
                    "sub_configs": {
                        True: [*self._sale_day_keys, SELL_CONTRACTS_KEY, SELL_SLIMES_KEY]
                    }
                },
                SELL_CONTRACTS_KEY: {"sub_configs": {True: [CONTRACT_KEEP_KEY]}},
                SELL_SLIMES_KEY: {"sub_configs": {True: list(SLIME_KEEP_KEYS)}},
                **{
                    sale_day_key(day): {
                        "type": "multi_selection",
                        "options": day_items(today.get(day, ())),
                    }
                    for day in sale_days
                },
                TRADE_VISION_THRESHOLD_KEY: {"min": 0.50, "max": 0.95, "step": 0.01},
                TRADE_OCR_THRESHOLD_KEY: {"min": 0.05, "max": 0.95, "step": 0.01},
                "加载页面等待秒数": {"min": 10.0, "max": 120.0, "step": 1.0},
            }
        )
    def load_config(self):
        legacy = _read_config(_config_path(self.__class__.__name__))
        if not self._sale_day_keys:
            # The price table could not be read this time: keep the saved 不卖
            # choices, which ok-script would drop as unknown keys.
            for day in range(1, 32):
                key = sale_day_key(day)
                if isinstance(legacy.get(key), list):
                    self.default_config[key] = legacy[key]
        section_values = _trade_section_migration_values(legacy)
        _migrate_collection_config(legacy)
        super().load_config()
        if legacy and SALE_TABLE_KEY not in legacy:
            # Saved before there were two tables: its ticks fit the old one.
            self.config[SALE_TABLE_KEY] = OLD_TABLE
        carry_checklists_over(self.config)
        _tick_new_extra_dishes(legacy, self.config)
        if legacy and FAVORITES_NOTICE_KEY not in legacy:
            self.config[FAVORITES_NOTICE_KEY] = True
        for key, value in section_values.items():
            self.config[key] = value
        key_map = {
            LEGACY_VISION_THRESHOLD_KEY: TRADE_VISION_THRESHOLD_KEY,
            LEGACY_OCR_THRESHOLD_KEY: TRADE_OCR_THRESHOLD_KEY,
        }
        for old_key, new_key in key_map.items():
            if new_key not in legacy and old_key in legacy:
                self.config[new_key] = legacy[old_key]

    def _once_more_from_home(self, navigator, trader, name, run, again):
        """Run a phase; a failed one goes home and runs once more.

        Leo 2026-10-28 「失敗都要有補救機制」: whatever screen the failure left,
        home leads back to the phase's start, and the phase is done again from
        there.  Only once: a second failure is reported as it is.
        """
        try:
            result = run()
        except ConnectionLost:
            raise
        except FrozenScreen as exc:
            # str(exc): the exception itself is always true, so an empty
            # one logged 「买：。」 (player v0.2.13 2026-10-25).
            why = stuck_reason(self, exc)
            self.log_warning(f"{name}：{why}。")
            if getattr(self, "_frozen_watch", None) is not None:
                self._frozen_watch = FrozenWatch()
            result = False
        if bool(getattr(result, "success", result)):
            return result
        no_redo = str(getattr(self, "_no_redo_why", "") or "")
        if no_redo:
            # Home and back meets the same window in the way (player v0.3.20
            # 2026-11-17: 卖 failed, went home, failed the same, round and round).
            self.log_warning(f"{name}：没有成功（{no_redo}），回主页重来也一样，不再重来。")
            return result
        self.log_info(f"{name}：没有成功，回主页{again}。")
        if self._return_home_after_phases(navigator):
            trader.left_shop()
            result = run()
        return result

    def run(self):
        self._no_redo_why = ""
        vision = Vision(self)
        navigator = Navigator(self, vision)
        progress = ProgressStore()
        progress.load()
        trader = Trader(self, vision, navigator, progress)
        # A retry (or a second run) only redoes what has not succeeded in its
        # period: cooking/buying twice would spend the day's currency again.
        ledger = PhaseLedger()
        skip_done = bool(self.config.get(ONLY_INCOMPLETE_KEY, False))
        # Buy first so today's ingredients are cooked today (user, 2026-09-28).
        bought = {"ok": True}

        def buy():
            # Make sure the day's stock is bought (Leo 2026-10-19 「確保買到」).
            # A purchase that went through shows 售罄 and is not bought again.
            bought["ok"] = False
            result = self._once_more_from_home(navigator, trader, "买", trader.run_buy, "再买一次")
            # A skipped 买 bought nothing either: the run after the player
            # set favourites cooks the new stock too.
            bought["ok"] = bool(getattr(result, "success", result)) and not getattr(
                result, "skipped", False
            )
            bought["skipped"] = bool(getattr(result, "skipped", False))
            return result

        def cook():
            # Dishes already cooked have no ingredients left and are skipped.
            result = self._once_more_from_home(
                navigator, trader, "制作料理", trader.run_cooking, "再做一次"
            )
            # 买 failed: cook what the bag holds before 卖, but do not record
            # 料理 as done, so the retry that buys also cooks the new stock.
            if bought["ok"] or not bool(getattr(result, "success", result)):
                return result
            why = "买这次跳过了" if bought.get("skipped") else "买没有成功"
            return PhaseDeferred(f"{why}，先用现有材料做了料理；补买后会再做一次。")

        def sell():
            # The 价目表 shows only what is still in the bag at 120%.
            return self._once_more_from_home(navigator, trader, "卖", trader.run_sell, "再卖一次")

        steps = (
            ("买", buy),
            ("制作料理", cook),
            ("卖", sell),
        )
        phases = tuple(
            (name, name, ledger.once(name, action, skip_done=skip_done)) for name, action in steps
        )
        try:
            return self._run_phases(navigator, phases, after_home=trader.left_shop)
        finally:
            trade_detail.publish(self, getattr(trader, "trade_detail", None))
