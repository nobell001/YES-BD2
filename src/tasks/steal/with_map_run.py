"""跑图时顺便偷窃 (Leo 2026-12-06 「跑圖結合偷竊」「也可以讓用戶選擇單獨偷竊」).

With the switch on, 每周跑图 steals a card's NPCs while its route is in the
card's town (Leo 「你還要考量到結合跑圖的路線」): before leaving the town for
the next map, or at the end when the route ends there, so there is no extra
trip to the town.  The steal routes are ≡ trips (or the town circle), which
start from anywhere.  Within a card the NPC by the circle is stolen last
(targets.py), so the walk on to the next map starts near it.  After the map
run the NPCs of the cards it did not enter today are visited (catch-up).
每周偷窃 stays as its own item; inside 一键日常 it is not run on top when the
map run steals.

A steal that goes wrong never stops the map run: it is logged and the run
goes on (stopping the task and the player taking over still stop it).
"""

from __future__ import annotations

from ok.task.exceptions import FinishedException, TaskDisabledException

from src.tasks import problem_report
from src.tasks.steal import week_record
from src.tasks.steal.runner import LOG, StealResult, StealRunner
from src.tasks.steal.targets import known_targets
from src.utils.frozen_screen import FrozenScreen, RunOver, watch_over_again

STEAL_IN_MAP_RUN_KEY = "跑图时顺便偷窃"
STEAL_IN_MAP_RUN_DESCRIPTION = (
    "跑图到每章的城镇时顺便偷这章名单上的 NPC（每周一次，每次花 4～5 个结晶），"
    "跑完再去没顺路的章节补偷；开了以后一键日常里排在跑图后面的「偷窃」只补跑图没偷到的。"
)
# 一键日常 tells its 偷窃 item that 每周跑图 will steal (batch overlay).
MAP_RUN_STEALS_KEY = "_跑图会顺便偷窃"
# The 偷窃 item then steals only what the map run has not (Leo 2026-12-07
# 「早就跑過圖了 要補偷竊…不要卡灰技能去跑圖報錯」: 每周跑图 already done this
# week is skipped by the batch before it runs, so its steals never happen).
SKIP_NOTE = "跑图时已经顺便偷完，这里不另外跑"
CATCH_UP_NOTE = "跑图没偷到的，这里补偷"
CARD_IDS = frozenset(target.card_id for target in known_targets())


def left_this_week(now=None) -> list:
    """The known NPCs the game has not shown done this week (week record)."""
    done = week_record.done_names(now)
    return [target for target in known_targets() if target.name not in done]


def wanted(config) -> bool:
    return bool((config or {}).get(STEAL_IN_MAP_RUN_KEY, False))


class StealAlongMapRun:
    """One per map run: ``in_town`` on each card's town visit, ``catch_up`` at the end."""

    def __init__(self, task, vision, navigator, runner: StealRunner | None = None) -> None:
        self.task = task
        self.runner = runner or StealRunner(task, vision, navigator)

    def in_town(self, card_id: str) -> None:
        if card_id not in CARD_IDS:
            return
        try:
            self.runner.steal_card(card_id)
        except (TaskDisabledException, FinishedException):
            raise  # stopped, or the player took over (PlayerSteppedIn)
        except RunOver:
            raise  # the whole run is over (its time, the connection)
        except FrozenScreen as exc:
            from src.tasks.BaseBD2Task import stuck_reason

            why = stuck_reason(self.task, exc)
            self.task.log_warning(f"{LOG}：{card_id} 顺便偷窃时{why}，跳过，继续跑图。")
            problem_report.keep_skip_frame(f"{card_id} 顺便偷窃时{why}", own=True)
            watch_over_again(self.task)
        except Exception as exc:  # noqa: BLE001 - the map run goes on
            self.task.log_warning(f"{LOG}：{card_id} 顺便偷窃出错，跳过，继续跑图：{exc!r}")
            problem_report.keep_skip_frame(f"{card_id} 顺便偷窃出错", own=True)

    def catch_up(self) -> StealResult:
        return self.runner.catch_up()
