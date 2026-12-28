"""每周偷窃 (Leo 2026-11-24): steal gold from the story NPCs once a week.

Each character with the steal talent can steal from each NPC on the list
once a game week (the card then shows the days left), for 4 of the third
currency and a fixed amount of gold.  The run visits the NPCs the tool can
reach (src/tasks/steal/targets.py), and on each one presses every steal card
that has no time on it.  Runs in 一键日常 as a 周常 and so also in 桌面分身.
"""

from __future__ import annotations

from qfluentwidgets import FluentIcon

from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision
from src.tasks.MapTradeTask import (
    MAP_OCR_THRESHOLD_KEY,
    MAP_VISION_THRESHOLD_KEY,
    MapAutomationTaskBase,
)
from src.tasks.steal import with_map_run
from src.tasks.steal.runner import StealRunner
from src.utils.wait_limits import LOADING_MAX_SECONDS


class StealTask(MapAutomationTaskBase):
    recover_home_on_failure = True
    start_from_home = True
    frozen_retry = True
    # Each NPC is looked at once per run and skipped with its reason; the
    # whole run again would only walk the same way.
    failure_retry = False
    # It walks the same story maps as 每周跑图 (狩猎场 included), so a monster
    # met on the way is run from the same way (YES-BD2 #169, v0.5.66
    # 2026-12-21: walking from 第2章's 狩猎场 to its circle met one; the run
    # could not leave the battle and every later chapter failed 「当前页面
    # 没有已确认的安全返回路径」.  Leo 2026-12-22 picked 「偷竊也自己逃跑」).
    # Running away is Esc -> 逃跑: no fight, no 白饭.
    FIELD_BATTLE_ESCAPE = True

    vision_threshold_key = MAP_VISION_THRESHOLD_KEY
    ocr_threshold_key = MAP_OCR_THRESHOLD_KEY
    task_log_name = "偷窃"
    diagnostic_prefix = "steal"
    status_keys = [
        "状态",
        "当前阶段",
        "导航状态",
        "导航菜单",
        "偷窃次数",
        "偷到金币",
        "完成",
        "失败",
        "跳过",
        "Log",
        "Warning",
        "Error",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "每周偷窃"
        self.description = (
            "进剧情卡带找名单上的 NPC，按 F 后用每个会偷窃的角色各偷一次金币"
            "（每次花 4～5 个结晶，每周一次）。"
        )
        self.icon = FluentIcon.SHOPPING_CART
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = True
        self.default_config.update(
            {
                MAP_VISION_THRESHOLD_KEY: 0.72,
                MAP_OCR_THRESHOLD_KEY: 0.20,
                "加载页面等待秒数": LOADING_MAX_SECONDS,
            }
        )
        self.config_description.update(
            {
                MAP_VISION_THRESHOLD_KEY: "卡带与导航模板的最低匹配可信度。",
                MAP_OCR_THRESHOLD_KEY: "NPC 名字和偷窃卡识别的最低可信度。",
                "加载页面等待秒数": "进入卡带或传送后画面卡住多久算失败；自动移动中的时间不算。",
            }
        )
        self.config_type.update(
            {
                MAP_VISION_THRESHOLD_KEY: {"min": 0.50, "max": 0.95, "step": 0.01},
                MAP_OCR_THRESHOLD_KEY: {"min": 0.05, "max": 0.95, "step": 0.01},
                "加载页面等待秒数": {"min": 10.0, "max": 120.0, "step": 1.0},
            }
        )

    def run(self):
        along = bool(self.config.get(with_map_run.MAP_RUN_STEALS_KEY, False))
        if along and not with_map_run.left_this_week():
            # 一键日常 with 每周跑图's 跑图时顺便偷窃 on, and the map run has
            # stolen from everyone this week: nothing to walk to.
            self.done_already(with_map_run.SKIP_NOTE)
            self.log_info(f"偷窃：{with_map_run.SKIP_NOTE}。")
            return True
        vision = Vision(self)
        navigator = Navigator(self, vision)
        runner = StealRunner(self, vision, navigator)
        if along:
            # The map run did not get to some (每周跑图 done earlier this
            # week and skipped by the batch, a card it stopped on): only those.
            self.log_info(f"偷窃：{with_map_run.CATCH_UP_NOTE}。")
            return self._run_phases(navigator, (("偷窃", None, runner.catch_up),))
        return self._run_phases(navigator, (("偷窃", None, runner.run),))
