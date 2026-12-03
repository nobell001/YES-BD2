"""Collect the restaurant regulars' sacred stones (领常客圣石).

Since the game update of 2026-12-03 the 主页 每日结算 page carries a
格鲁菲餐厅 row (熟客) with its own 结算 button: one press there collects what
the regulars brought, without walking into the restaurant (the old way went
经营管理 popup → 立刻前往 → 格鲁菲餐厅 → 常客, and the popup is gone).
See src/tasks/daily_settle.
"""

from __future__ import annotations

from qfluentwidgets import FluentIcon

from src.tasks import daily_settle
from src.tasks.RewardClaimTasks import _ClaimTaskBase


class RestaurantStoneTask(daily_settle.DailySettleMixin, _ClaimTaskBase):
    claim_log_name = "restaurant"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "领取常客圣石"
        self.description = "每日结算 → 「格鲁菲餐厅」那一行按「结算」，领取常客带来的圣石。"
        self.icon = FluentIcon.SHOPPING_CART

    def run_claim(self) -> bool:
        if not self._wait_for_home_confirmation("常客圣石入口前主页确认"):
            return self._claim_fail("确认主页")
        results = self._settle_rows((daily_settle.REGULARS,))
        if not results:
            return self._claim_fail("打开每日结算")
        result = results.get(daily_settle.REGULARS.label)
        self.info_set("常客圣石结果", daily_settle.RESULT_WORDS.get(result, "-"))
        if result == daily_settle.ROW_FAILED:
            return self._claim_fail("领取常客圣石")
        if result == daily_settle.ROW_MISSING:
            self._note_why("每日结算页面上没找到「格鲁菲餐厅」这一行")
            return self._claim_fail("领取常客圣石")
        if results.get(daily_settle.HOME_KEY) == daily_settle.ROW_FAILED:
            return self._claim_fail("每日结算返回主页")
        return True
