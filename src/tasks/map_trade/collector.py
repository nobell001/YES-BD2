from __future__ import annotations

import re
from collections import deque
from copy import deepcopy
from dataclasses import replace

from ok.task.exceptions import FinishedException, TaskDisabledException

from src.tasks.map_trade import account_check
from src.tasks.map_trade.action_icons import ActionIconDetector
from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector_constants import (
    ABSORB_ACTION,
    ABSORB_FULL_ACTIONS,
    AFTER_SUPPRESS_ACTIONS,
    BATTLE_ACTIONS,
    SKILL_FAILURE_EVIDENCE_LIMIT,
    SKILL_FAILURE_TEXT_LIMIT,
    UNSUPPORTED_COLLECTION_CARD_NUMBERS,
    SUPPRESS_ACTION,
    SearchCountdownSession,
    SkillExecutionResult,
)
from src.tasks.map_trade.collector_skills import SkillExecutionMixin
from src.tasks.map_trade.models import (
    COLLECTABLE_CARDS,
    LAST_MAP_THEN_TOWN_CARD_IDS,
    TOWN_THEN_LAST_CARD_IDS,
    CollectionActionState,
    CollectionMapRole,
    CollectionResult,
)
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    CARD_MENU_HOME_FAILED_PREFIX,
    QUICK_SWITCH_OPEN_FAILED_MESSAGE,
)
from src.tasks.map_trade.navigator_sandbox import CIRCLES_NOT_OPEN, STORY_NOT_CLEARED
from src.utils import player_fix
from src.utils.frozen_screen import FrozenScreen, RunOver, watch_over_again
from src.tasks.map_trade.progress import ProgressStore
from src.tasks.map_trade.skill_group_keeper import SkillGroupKeeper, stopping
from src.tasks.map_trade.skill_layout import NoCollectionSkills, SkillLayoutWrong
from src.tasks.map_trade.vision import Vision
from src.utils.plain_text import DIAGNOSTIC_PREFIX
from src.utils.press_confirm import SLOW_PC_GRACE_SECONDS, wait_for

# "卡带单步重试次数"未配置时的默认值。
CARD_RETRY_DEFAULT = 2
# This many different cards skipped one after another with no map done in
# between: whatever stops them (the screen covered, the game changed) most
# likely stops the next ones too.  Every later card is still tried (Leo
# 2026-10-12 「應該就繼續下張卡帶或圖 不應該整個停」), but only once: the
# second try straight after a failed card is left out until a map is done
# again (player v0.3.9 2026-11-10: chapters 8-19 failed one by one, each
# tried twice, and the run was still going after an hour).
CARDS_FAILED_IN_A_ROW_NO_RETRY = 3
# A map whose press was cut by a field battle is done again after running
# away, this many times at most, 压制 first to clear the monsters.
BATTLE_REDOS_MAX = 2
# Leo 2026-10-22 「逃跑完 就優先按壓制 再按其他的」; since 2026-12-05 every
# battle area goes 压制 first (BATTLE_ACTIONS), after a run-away too.
AFTER_ESCAPE_ACTIONS = BATTLE_ACTIONS


def chapter_filter(text) -> set[int | str] | None:
    """"8-13" / "6" / "1,3,5" -> chapter numbers, "R1" / "R1-R7" -> character
    cards, "E2" / "E1-E7" -> event cards ("R1" / "E2" etc., see
    CardSpec.filter_key); empty or 全部 -> None (all)."""
    raw = str(text or "").replace("，", ",").replace("、", ",")
    raw = raw.replace("～", "-").replace("~", "-").strip()
    if not raw or raw in {"全部", "all"}:
        return None
    wanted: set[int | str] = set()
    for part in raw.split(","):
        part = part.strip().upper()
        prefix = part[0] if part[:1] in ("R", "E") else ""
        body = part.replace(prefix, "") if prefix else part
        if "-" in body:
            low, high = (value.strip() for value in body.split("-", 1))
            if low.isdigit() and high.isdigit():
                numbers = range(int(low), int(high) + 1)
                wanted.update(f"{prefix}{n}" if prefix else n for n in numbers)
        elif body.isdigit():
            wanted.add(f"{prefix}{body}" if prefix else int(body))
    return wanted or None


class Collector(SkillExecutionMixin):
    def __init__(
        self,
        task,
        vision: Vision,
        navigator: Navigator,
        progress: ProgressStore,
    ) -> None:
        self.task = task
        self.vision = vision
        self.navigator = navigator
        self.progress = progress
        self.action_icons = ActionIconDetector(vision)
        # Keep only a small in-memory replay tail.  It is emitted when a
        # recognition failure reaches the caller; normal successful runs do
        # not write images or grow an on-disk directory indefinitely.
        self._skill_failure_evidence: deque[dict[str, object]] = deque(
            maxlen=SKILL_FAILURE_EVIDENCE_LIMIT
        )
        self._last_skill_observations: dict[str, dict[str, object]] = {}
        self._last_skill_geometry: dict[str, object] = {}
        self._group_one_recovery_attempted = False
        # The last card entered this run: the group kept for the next card is
        # put back there when the run ends off the field.
        self._last_field_card_id = None
        self._last_count_window_stable = False
        # The player's skill group, put back after the group search switched it.
        self.skill_group_keeper = SkillGroupKeeper(task, vision, "地图采集")
        # 跑图时顺便偷窃 (src/tasks/steal/with_map_run.py): called with the
        # card id once a card's route is in its town (Leo 2026-12-06 「你還要
        # 考量到結合跑圖的路線」): leaving the town for the next map, or at the
        # end when the route ends there.  No extra trip to the town.
        self.steal_in_town = None

    def run(self) -> CollectionResult:
        # A Collector instance can be reused by the task scheduler.  Recovery
        # is bounded once per formal run, while direct helper calls retain the
        # latch until the next run invocation.
        self._group_one_recovery_attempted = False
        self._skipped_cards: list = []
        # card_id -> where and why a skill could not be confirmed (Leo
        # 2026-10-12: skip the card, but the report must say where).
        self._skill_skips: dict[str, str] = {}
        self._unconfirmed_cards: set[str] = set()
        self._suppress_locked_told: set[str] = set()
        # card_id -> why a card was skipped (player report 2026-10-17: the
        # summary said only 「这次跳过」 and the stage left over from before).
        self._skip_reasons: dict[str, str] = {}
        # Cards skipped since a map was last done (CARDS_FAILED_IN_A_ROW_NO_RETRY).
        self._failed_in_a_row: list[str] = []
        # Cards whose same map failed again after the 艾琳 restart: no retry.
        self._no_retry_cards: set[str] = set()
        self._done_at_last_skip: int | None = None
        # The skill bar is read once a run (a player may have moved skills).
        self._skill_layout_checked = False
        # Skills whose slot was judged (only those a menu asks for: no 压制
        # in a village, where it is dark; player 2026-12-05).
        self._skill_layout_judged: set[str] = set()
        # Skills looked for in the other skill groups this run, and those
        # found in none (collector_skills._seek_in_other_groups).
        self._skills_sought_in_groups: set[str] = set()
        self._skills_in_no_group: set[str] = set()
        self._present_in_group: set[str] = set()
        # Cards on which all three groups held no collection skill for sure.
        self._cards_without_skills: set[str] = set()
        self._card_now = None
        try:
            return self._with_skipped_cards(self._run_collection())
        except SkillLayoutWrong as exc:
            self.task.log_warning(f"地图采集：{exc}")
            # Nothing to collect with: from 主页 it would end the same.
            no_redo = getattr(self.task, "no_redo", None)
            if isinstance(exc, NoCollectionSkills) and callable(no_redo):
                no_redo(player_fix.strip(str(exc)))
            return CollectionResult(False, message=str(exc))
        except RuntimeError as exc:
            self.task.log_error("地图采集流程异常", exc)
            return CollectionResult(
                False,
                message=f"地图采集流程异常：{exc}",
            )
        finally:
            stopped = stopping()
            if not stopped:
                self._restore_on_last_field()
            self._restore_skill_group(stopped=stopped, final=True)

    def _run_collection(self) -> CollectionResult:
        state = self.progress.load()
        # Only the game's count says the day is used up (a player 2026-10-20:
        # 18/21 absorbs, the tool said used up and 开始跑图 did nothing).
        self.progress.forget_unproven_depletion()
        if self.progress.game_used_up("吸收"):
            return CollectionResult(True, depleted=True, message="今日采集技能额度已用尽")
        # GitHub issue #4: records that call cards finished while the game
        # shows them untouched belong to another account; stop, press nothing.
        if account_check.records_from_other_account(
            self.navigator, state, chapter_filter(self.task.config.get("跑图章节", ""))
        ):
            account_check.raise_flag(state.weekly_key)
            self.task.log_warning(f"地图采集：{account_check.MESSAGE}")
            return CollectionResult(False, message=account_check.MESSAGE)
        if state.weekly_collection_complete:
            return CollectionResult(
                True,
                message="本周已支持剧情卡带均已采集并完成视觉复核",
            )

        self._unfinished_cards: list[str] = []
        self._badges_unfinished: set[str] = set()
        self._badge_only: list[str] = []
        self._card_now = None
        self._maps_done_now = self._cards_done_now = 0
        cards = self._cards_with_one_retry()
        while True:
            try:
                return self._collect_cards(cards)
            except RunOver:
                raise  # the whole run is over (its time, the connection)
            except FrozenScreen as exc:
                if self._card_now is None:
                    raise
                from src.tasks.BaseBD2Task import stuck_reason

                stopped = self._skip_stuck_card(stuck_reason(self.task, exc))
                if stopped is not None:
                    return stopped

    def _skip_stuck_card(self, why: str) -> CollectionResult | None:
        """A screen that stood still costs the card it was on, not the run
        (YES-BD2 #180: 角色卡3 loaded for 84 s, the 45 s limit ended 每周跑图
        with no card run, and the game was fine 40 s later).  From 主页 the
        card gets its one retry, then the next cards.  None = go on."""
        watch_over_again(self.task)
        return self._skip_card(self._card_now, why, self._maps_done_now)

    def _collect_cards(self, cards) -> CollectionResult:
        """``cards`` one by one; called again with the rest of them after a
        card whose screen stood still (_skip_stuck_card)."""
        completed_this_run = self._maps_done_now
        cards_this_run = self._cards_done_now
        # 0 = no limit beyond the daily skill counts (at most 7 cards a day).
        card_limit = max(0, int(self.task.config.get("本次最多卡带数", 0)))
        card_retries = max(
            1, int(self.task.config.get("卡带单步重试次数", CARD_RETRY_DEFAULT))
        )
        allowed = chapter_filter(self.task.config.get("跑图章节", ""))
        for card in cards:
            self._card_now = card
            if allowed is not None and card.filter_key not in allowed:
                continue
            if card.number in UNSUPPORTED_COLLECTION_CARD_NUMBERS:
                self._status("跳过", f"{card.card_id}：{card.label}等待专用流程")
                self.task.log_warning(
                    f"地图采集：{card.label}需要专用流程，本轮跳过且不写任何采集进度。"
                )
                continue

            state = self.progress.state
            completed = state.completed_targets(card.card_id)
            # Done only by its badges, read on an earlier game day: read them
            # once more (players 2026-11-16 / 11-23: a Monday-morning read of
            # last week's badges kept every card skipped all week).
            look_again = self.progress.badge_read_to_redo(card.card_id)
            if look_again:
                completed = set()
                if self._badge_card_from_other_account(card):
                    account_check.raise_flag(state.weekly_key)
                    self.task.log_warning(f"地图采集：{account_check.MESSAGE}")
                    return CollectionResult(False, message=account_check.MESSAGE)
            if len(completed) >= len(card.targets):
                # Three maps done this week = the card is done; its badges are
                # not read (Leo 2026-10-21 「假設我第五章 安全區 戰鬥1 戰鬥2 都
                # 進行過了 那麼這張就不再跑」, 「第六章確認跑過一遍就算完成」:
                # a player's 跑图 kept walking cards it had finished).
                if not state.card_verified(card.card_id):
                    self.progress.mark_card_verified(card.card_id)
                continue

            if card_limit and cards_this_run >= card_limit:
                return CollectionResult(
                    True,
                    completed_submaps=completed_this_run,
                    message=f"已完成本次设置的{card_limit}张卡带",
                )

            if not self._can_finish_card_today(card, completed):
                self.progress.mark_depleted_today()
                return CollectionResult(
                    True,
                    depleted=True,
                    completed_submaps=completed_this_run,
                    message="今日剩余吸取/召集/压制次数不足以安全完成下一张卡带",
                )

            # What _skip_card needs to tell whether a later card follows.
            self._follow_args = (cards_this_run, card_limit, allowed)
            selected = None
            story_played = False
            self.navigator.opening_story_skipped = False
            for _attempt in range(card_retries):
                selected = self.navigator.select_collection_card(
                    card.card_id,
                    enter_visually_complete=False,
                )
                story_played = getattr(self.navigator, "opening_story_skipped", False) is True
                if selected.success or story_played:
                    break
            if story_played:
                # Leo 2026-12-24 「會跳過 但直接跳過跑圖:並提醒玩家」 (YES-BD2
                # #177): the card's opening story played, so the player has
                # not cleared it.  The story is skipped, the card is not run.
                self.progress.note_story_unfinished(card.card_id)
                stopped = self._skip_card(card, STORY_ONLY_STARTED, completed_this_run)
                if stopped is not None:
                    return stopped
                continue
            if selected is None or not selected.success:
                stopped = self._skip_card(
                    card,
                    self._card_entry_failure_reason(selected),
                    completed_this_run,
                )
                if stopped is not None:
                    return stopped
                continue
            if selected.outcome == CollectionCardSelectionOutcome.ENTERED:
                self._last_field_card_id = card.card_id
            if selected.outcome == CollectionCardSelectionOutcome.VISUALLY_COMPLETE:
                if look_again:
                    self._status(
                        "卡带完成度",
                        f"{card.card_id}隔天再看图示仍是完成，记为本周完成",
                    )
                    self.progress.keep_badge_card(card.card_id)
                    continue
                self._status(
                    "卡带完成度",
                    f"{card.card_id}进入前图示显示吸取与压制均已完成，先记为完成，"
                    "之后的游戏日会再看一次图示",
                )
                self.progress.mark_card_complete_from_badge(card.card_id, look_again=True)
                self._badge_only.append(card.card_id)
                continue
            self._stage(f"{card.label}：已进卡带，看人在哪张图")
            if look_again:
                # The badges no longer say done: the earlier read was last
                # week's picture.  Forget it and collect the card now.
                self.task.log_warning(
                    f"地图采集：{card.label}之前看图示记成完成，今天图示显示还没完成，现在跑。"
                )
                self.progress.reset_card(card.card_id)

            # Route (user 2026-09-28): on the last map (e.g. chapter 6's 第5层)
            # go backwards (第5层 -> walk 第6层 -> 第1层); anywhere else start
            # from the town (第1层 -> 第6层 -> walk 第5层).  If a move fails,
            # the safe restart: hunting ground -> the town -> start over.
            here = self.navigator.current_collection_target(card)
            keys = [target.key for target in card.targets]
            # The whole route every time, whatever this PC recorded: a map
            # done already shows grey icons and is passed through (Leo
            # 2026-10-20 「以遊戲為準 不要讓工具紀錄的狀況影響跑圖」; ch14 went
            # town -> 中央回廊 by the teleport map because 左侧回廊 was
            # recorded, and 中央回廊 has no circle).
            order = list(card.targets)
            if here == keys[-1]:
                if card.card_id in LAST_MAP_THEN_TOWN_CARD_IDS:
                    # Last map first, then the town and the rest forward.
                    order = order[-1:] + order[:-1]
                else:
                    order.reverse()
            self._status(
                "采集进度",
                f"{card.card_id} 当前={here or '未知'}；顺序="
                + "→".join(target.title for target in order),
            )
            current = next((target for target in card.targets if target.key == here), None)
            if here not in (keys[0], keys[-1]):
                # Leo 2026-09-29: only two routes exist (town -> ... -> last,
                # or last -> ... -> town).  Anywhere else: hunting ground ->
                # the town, then the forward route.
                self._status("采集进度", f"{card.card_id} 不在起点或终点，经狩猎场或艾琳回主城")
                self._stage(f"{card.label}：人不在第一张或最后一张图，先回主城")
                reset = self.navigator.prepare_collection_main_area(
                    card.card_id, via_hunting_ground=True
                )
                if not reset.success:
                    stopped = self._skip_card(
                        card, f"回主城失败（{reset.message}）", completed_this_run
                    )
                    if stopped is not None:
                        return stopped
                    continue
                current = card.targets[0]
            observed_depleted = False
            restarted = False
            restart_failed_at = None
            self.navigator.covered_circle_menu_route = False
            search_confirmed = False
            before_search: list[str] = []
            # Maps finished in this pass: a restart walks through them again
            # without pressing anything there.
            done_here: set[str] = set()
            battled_here: dict[str, int] = {}
            fled_before_step = 0
            steal_pending = self.steal_in_town is not None
            index = 0
            while index < len(order):
                target = order[index]
                if steal_pending and self._leaving_town(card, current, target):
                    steal_pending = self._steal_in_town(card)
                role = CollectionMapRole(target.key)
                if current is None or current.key != target.key:
                    self._stage(f"{card.label}：前往{target.title}")
                arrived = self._go_to_collection_target(card, current, target)
                if (
                    arrived is not None
                    and getattr(arrived, "fled_battle", False)
                    and fled_before_step < BATTLE_REDOS_MAX
                ):
                    # A monster met before leaving this map (player summary
                    # v0.3.20 2026-11-17, 第14章): run from, then clear the
                    # map it stands on, 压制 first (Leo 2026-11-18 「撞怪後
                    # 逃跑 然後清怪」), then go on as planned.
                    fled_before_step += 1
                    here_key = self.navigator.current_collection_target(card)
                    here = next((t for t in card.targets if t.key == here_key), None)
                    if here is not None and CollectionMapRole(here.key) is not CollectionMapRole.MAIN_AREA:
                        battled_here[here.key] = battled_here.get(here.key, 0) + 1
                        done_here.discard(here.key)
                        current = here
                        order.insert(index, here)
                        self._status("采集进度", f"{card.card_id} 撞到怪逃跑后先清怪：{here.title}")
                    elif here is not None:
                        current = here
                    continue
                if arrived is not None and not arrived.success:
                    if CIRCLES_NOT_OPEN in str(arrived.message):
                        # The target's teleport page was read and shows no
                        # usable circle: going back by 艾琳 reads the same page
                        # again (player via Leo 2026-12-05 「一直艾琳→传送阵」),
                        # and so would the card's retry at the end.
                        self.__dict__.setdefault("_no_retry_cards", set()).add(card.card_id)
                        stopped = self._skip_card(
                            card,
                            f"前往{target.title}失败（{arrived.message}）",
                            completed_this_run,
                        )
                        if stopped is not None:
                            return stopped
                        break
                    if restarted:
                        if target.key == restart_failed_at:
                            # The same map failed again after going back by
                            # 艾琳: the card's retry would meet it a third
                            # time (Leo 2026-11-11 「傳艾琳後 又認不出就不要輪迴」;
                            # 第16章 went round for ~4 min).
                            self.__dict__.setdefault("_no_retry_cards", set()).add(card.card_id)
                        stopped = self._skip_card(
                            card,
                            f"前往{target.title}失败（{arrived.message}）",
                            completed_this_run,
                        )
                        if stopped is not None:
                            return stopped
                        break
                    restarted = True
                    restart_failed_at = target.key
                    self._stage(f"{card.label}：前往{target.title}没成功，回主城重来")
                    self._status(
                        "采集进度",
                        f"前往{target.title}失败（{arrived.message}），经狩猎场或艾琳回主城重来",
                    )
                    reset = self.navigator.prepare_collection_main_area(
                        card.card_id, via_hunting_ground=True
                    )
                    if not reset.success:
                        stopped = self._skip_card(
                            card, f"回主城失败（{reset.message}）", completed_this_run
                        )
                        if stopped is not None:
                            return stopped
                        break
                    current = card.targets[0]
                    order = list(card.targets)
                    if card.card_id in TOWN_THEN_LAST_CARD_IDS and len(order) > 2:
                        # Leo 2026-11-11 (第16章), only on this pass after 艾琳:
                        # an area map that still shows no circle is left by
                        # ≡ 旅馆 and the inn's own circle, then 「從戰鬥二倒回來
                        # 比較順」: town -> last -> back -> town.
                        order = [order[0], *reversed(order[1:]), order[0]]
                        self.navigator.covered_circle_menu_route = True
                    index = 0
                    continue
                current = target
                if target.key in done_here:
                    index += 1
                    continue
                self._stage(f"{card.label}：在{target.title}按技能")
                used_up = self._absorb_used_up(card_id=card.card_id, map_role=role)
                if used_up is not None:
                    return self._skill_failure(card.card_id, role.label, used_up, completed_this_run)
                suppressed = None
                absorb_full = self._absorb_count_full()
                if role is not CollectionMapRole.MAIN_AREA and not absorb_full:
                    # Leo 2026-12-05 「壓制要是最先的 可以減少遇到怪的機率」:
                    # 压制 before 探查/吸收/召集 on every battle area.
                    suppressed = self._suppress_first(card.card_id, role)
                    if not suppressed.completed:
                        left = self._leave_battle(card, role)
                        if left == "left" and battled_here.get(target.key, 0) < BATTLE_REDOS_MAX:
                            battled_here[target.key] = battled_here.get(target.key, 0) + 1
                            continue
                        if left not in ("left", "none"):
                            stopped = self._skip_card(
                                card, f"{role.label}压制时撞到怪进了战斗，{left}", completed_this_run
                            )
                            if stopped is not None:
                                return stopped
                            break
                        if suppressed.depleted:
                            return self._skill_failure(
                                card.card_id, role.label, suppressed, completed_this_run
                            )
                        if left == "left":
                            # Ran away twice already: the map is reported and
                            # the route goes on, as after the other presses.
                            self._note_map_problem(card, role.label, suppressed)
                            index += 1
                            continue
                        # 压制 not proven: 探查/吸收/召集 still go by their own
                        # icons (Leo 2026-10-15 「就算沒資源能吸收 也要按壓制」,
                        # the same the other way round); the map is reported.
                searched = self._ensure_search(map_role=role)
                if isinstance(searched, SearchCountdownSession):
                    search_confirmed = True
                elif not search_confirmed and not isinstance(searched, SkillExecutionResult):
                    # Collected before this card's 探查 was seen to start:
                    # its hidden items may not have been shown.
                    before_search.append(target.key)
                if isinstance(searched, SkillExecutionResult):
                    if not searched.depleted:
                        # A monster touched the character while 探查 was
                        # pressed (YES-BD2 #61): run away and do the map
                        # again, as after the other presses.
                        left = self._leave_battle(card, role)
                        if left == "left" and battled_here.get(target.key, 0) < BATTLE_REDOS_MAX:
                            battled_here[target.key] = battled_here.get(target.key, 0) + 1
                            continue
                        if left not in ("left", "none"):
                            stopped = self._skip_card(
                                card, f"{role.label}探查时撞到怪进了战斗，{left}", completed_this_run
                            )
                            if stopped is not None:
                                return stopped
                            break
                    stopped = self._skip_after_skill_failure(
                        card, f"{role.label}探查", searched, completed_this_run
                    )
                    if stopped is not None:
                        return stopped
                    break
                self._status("采集进度", f"{card.card_id} {role.label}：{target.title}")
                # 压制 went first (above); a run-away's redo starts with it too
                # (Leo 2026-10-22 「逃跑完 就優先按壓制 再按其他的」).
                if role is CollectionMapRole.MAIN_AREA:
                    actions = (ABSORB_ACTION,)
                elif absorb_full:
                    actions = ABSORB_FULL_ACTIONS
                else:
                    actions = AFTER_SUPPRESS_ACTIONS
                result = self._use_actions(actions, card_id=card.card_id, map_role=role)
                if result.completed and suppressed is not None:
                    if not suppressed.completed:
                        # 吸收/召集 done, 压制 not proven: not recorded done.
                        self._note_map_problem(card, role.label, suppressed)
                        index += 1
                        continue
                    # One map's presses, as when they went in one batch.
                    result = replace(
                        result,
                        depleted=result.depleted or suppressed.depleted,
                        pending_actions=suppressed.pending_actions + result.pending_actions,
                    )
                if not result.completed:
                    # A monster touched the character (live 2K 2026-10-22,
                    # 第14章 战斗区域2): run away and do this map again (Leo
                    # 「逃跑完一樣繼續該圖的跑圖流程」), twice at most.
                    left = self._leave_battle(card, role)
                    if left == "left" and battled_here.get(target.key, 0) < BATTLE_REDOS_MAX:
                        battled_here[target.key] = battled_here.get(target.key, 0) + 1
                        continue
                    if left not in ("left", "none"):
                        stopped = self._skip_card(card, f"{role.label}撞到怪进了战斗，{left}", completed_this_run)
                        if stopped is not None:
                            return stopped
                        break
                if not result.completed:
                    if result.depleted:
                        return self._skill_failure(
                            card.card_id, role.label, result, completed_this_run
                        )
                    # One map's press that cannot be confirmed no longer
                    # drops the rest of the card: it is reported and the
                    # route goes on to the next map (Leo 2026-10-20 「沒記錄到
                    # 那也是要跑下一章吧」).  The card's badges decide at its end.
                    self._note_map_problem(card, role.label, result)
                    index += 1
                    continue
                done_here.add(target.key)
                if target.key in completed:
                    # Recorded before, passed through again on the route.
                    index += 1
                    continue
                committed = self.progress.mark_target(card.card_id, target.key)
                if not committed:
                    return CollectionResult(
                        True,
                        depleted=True,
                        completed_submaps=completed_this_run,
                        message=(
                            f"{card.card_id}{role.label}提交失败：今日技能额度已用尽，剩余地图留待次日"
                        ),
                    )
                completed.add(target.key)
                completed_this_run += 1
                self._maps_done_now = completed_this_run
                observed_depleted = observed_depleted or result.depleted
                if observed_depleted and any(key not in completed for key in keys):
                    self.progress.mark_depleted_today()
                    return CollectionResult(
                        True,
                        depleted=True,
                        completed_submaps=completed_this_run,
                        message=(
                            f"{card.card_id}{role.label}已完成，"
                            "但实机技能次数已到上限，剩余地图留待次日"
                        ),
                    )
                index += 1
            if card in self._skipped_cards:
                continue
            if steal_pending and current is not None and current.key == keys[0]:
                # The route ended in the town (last map -> ... -> town).
                steal_pending = self._steal_in_town(card)

            # Still on the card's last map: the skill bar is on screen.  The
            # player's group goes back after the last card only (Leo
            # 2026-10-13 「跑圖有時候跑完還會切我的工具列」: it flipped back
            # and forth on every card).
            if observed_depleted or not self._another_card_follows(
                card, cards_this_run, card_limit, allowed
            ):
                self._restore_skill_group()
            # Straight to the card's own tab (Leo 2026-10-01: character cards went to
            # the story tab first and back).
            reopened = self.navigator.open_story_quick_switcher_from_sandbox(
                category=card.category
            )
            if not reopened.success:
                # Not the whole run (player v0.2.31 2026-11-05, 噩梦之冬: a
                # patrol caught the character after the last map and every
                # later card was dropped): home, then the next card; the card
                # itself is run once more and judged by its badges then.
                stopped = self._skip_card(
                    card,
                    f"跑完后打不开快速切换页（{reopened.message}）",
                    completed_this_run,
                )
                if stopped is not None:
                    return stopped
                continue
            maps_done = len(completed) >= len(card.targets)
            verified = self._card_done_check(card, completed)
            if card.card_id in self._skill_skips:
                if verified.success or maps_done:
                    # The card is done: the unconfirmed press took.
                    self._skill_skips.pop(card.card_id)
                    self._unconfirmed_cards.discard(card.card_id)
                elif card not in self._skipped_cards:
                    self._skipped_cards.append(card)
            if not maps_done and self._badges_cut_off(verified):
                cards_this_run += 1
                self._cards_done_now = cards_this_run
                continue
            cards_this_run += 1
            self._cards_done_now = cards_this_run
            if maps_done:
                # Every map done = the card is done, whatever its badges read
                # (Leo 2026-10-21, see the check before the card).
                if not verified.success:
                    self.task.log_warning(
                        f"地图采集：{card.label}三张地图都跑过，记为本周完成"
                        f"（卡带图标读成未完成：{verified.message or '-'}）。"
                    )
                self.progress.mark_card_verified(card.card_id)
            elif not verified.success:
                # Leo 2026-10-05: one card left unfinished stopped the whole
                # run.  The card is collected again on the next run; go on.
                # Leo 2026-10-06: maps that were done stay recorded; only the
                # ones collected before this card's 探查 started are redone.
                redo = [key for key in before_search if key in completed]
                self.task.log_warning(
                    f"地图采集：{card.card_id}三张地图都做了，但卡带图标仍未完成"
                    f"（{verified.message or '-'}），"
                    + (
                        f"探查前就吸收的{'、'.join(redo)}之后重做，先跑下一张。"
                        if redo
                        else "其余地图保留记录，先跑下一张。"
                    )
                )
                if redo:
                    self.progress.reset_card(card.card_id, redo)
                else:
                    self.progress.keep_unverified_card(card.card_id)
                if card.card_id not in self._unfinished_cards:
                    self._unfinished_cards.append(card.card_id)
                self._badges_unfinished.add(card.card_id)
            elif len(completed) < len(card.targets):
                # The game's badges show it done, a map's press only went
                # unconfirmed here: the game decides.
                self.progress.mark_card_complete_from_badge(card.card_id)
            else:
                self.progress.mark_card_verified(card.card_id)

            if observed_depleted and not self.progress.state.depleted_today:
                self.progress.mark_depleted_today()

            state = self.progress.state
            effective = self.progress.effective_daily_counts()
            pending = self.progress.pending_count()
            self._status(
                "每日技能进度",
                (
                    f"吸取 {effective['吸收']}/{self.progress.limit_of('吸收')}"
                    f"（本地{state.daily_absorbs}）；"
                    f"召集 {effective['召集']}/{self.progress.limit_of('召集')}"
                    f"（本地{state.daily_summons}）；"
                    f"压制 {effective['压制']}/{self.progress.limit_of('压制')}"
                    f"（本地{state.daily_suppressions}）"
                    + (f"；待对账{pending}条" if pending else "")
                ),
            )
            if state.depleted_today:
                return CollectionResult(
                    True,
                    depleted=True,
                    completed_submaps=completed_this_run,
                    message=(
                        # Named: next to a skipped card's reason, 「当前卡带」 read as
                        # that card being done (player report 2026-10-29, 第16章).
                        f"{card.label}已完成并通过复核；游戏显示今天的技能次数已用完"
                        if observed_depleted
                        else self._used_up_today()
                    )
                    + (
                        f"；另有{self.progress.pending_count()}条动作次数待后续明亮帧对账"
                        if self.progress.pending_count()
                        else ""
                    ),
                )

        pending = self.progress.pending_count()
        skipped = "、".join(str(n) for n in sorted(UNSUPPORTED_COLLECTION_CARD_NUMBERS))
        return CollectionResult(
            True,
            completed_submaps=completed_this_run,
            message=(
                "本周已支持的可采集卡带已经处理完毕"
                + (
                    f"；{'、'.join(self._unfinished_cards)}图标仍未完成，之后重新采集"
                    if self._unfinished_cards
                    else ""
                )
                + (f"；第{skipped}章等待专用流程" if skipped else "")
                + (f"；末图有{pending}条动作次数待后续明亮帧对账" if pending else "")
                + self._badge_only_note()
            ),
        )

    def _badge_card_from_other_account(self, card) -> bool:
        """A card read done from its badges after the week's first day now
        shows both badges open: one account's card never opens again within
        the week, so the records are another account's (GitHub issue #4; a
        review of #619: with every recorded card read from badges, the
        account check had nothing left to compare).  Read before entering,
        no skill pressed.  A Monday read opening later is the game's late
        reset (players 2026-11-16 / 11-23) and is collected as usual."""
        if not self.progress.badge_read_after_first_day(card.card_id):
            return False
        for _read in range(account_check.READS_PER_CARD):
            seen = account_check.untouched(
                self.navigator.inspect_collection_card_completion(card.card_id)
            )
            if seen is not True:
                return False
        return True

    def _badge_only_note(self) -> str:
        """Cards taken as done from their badges alone this run, said so the
        player knows they are looked at again (players 2026-11-16 / 11-23)."""
        cards = getattr(self, "_badge_only", [])
        if not cards:
            return ""
        return (
            f"；{len(cards)}张卡带游戏图示显示本周已完成，没有进去跑，"
            "之后的游戏日会再看一次图示，还没完成就会跑"
        )

    def _used_up_today(self) -> str:
        """Which skills the game showed used up today, in player words (it
        said 「已完成今日7张卡带，达到每日21次吸取上限」 whatever the limit or
        the cards done were)."""
        used = [name for name in ("吸收", "召集", "压制") if self.progress.game_used_up(name)]
        if not used:
            return "今天的技能次数已用完，剩下的地图明天再跑"
        return f"今天的{'、'.join(used)}次数游戏已显示用完，剩下的地图明天再跑"

    def _card_done_check(self, card, completed) -> CollectionCardSelectionResult:
        """The game's badges for the card (第6章 by its own badge rule)."""
        return self.navigator.inspect_collection_card_completion(card.card_id)

    def _badges_cut_off(self, verified) -> bool:
        """The card's badge row is cut off at the quick bar's edge.

        Live 2K 2026-09-29: 第11章 sat at the bar's right edge and the wheel
        did not move it; its three maps were proven one by one (count +1 and
        greyed icon), and the collection page showed it complete.  The visual
        double-check is skipped with a warning instead of failing the run;
        it is retried on the next run.
        """
        completion = getattr(verified, "completion", None)
        if verified.success or completion is None or completion.complete_region:
            return False
        self.task.log_warning(
            "地图采集：卡带在快速栏边缘，完成度图标被切到，无法视觉复核；"
            "三张地图已逐一确认，继续下一张（下次运行再复核）。"
        )
        return True

    def _another_card_follows(self, card, cards_this_run, card_limit, allowed) -> bool:
        """A later card will be entered this run, so the collection skill
        group can stay selected for it.  Leans to False: then the group goes
        back now, as before."""
        if card_limit and cards_this_run + 1 >= card_limit:
            return False
        if self.progress.state.depleted_today:
            return False
        cards = list(COLLECTABLE_CARDS)
        if card not in cards:
            return False
        for other in cards[cards.index(card) + 1 :]:
            if allowed is not None and other.filter_key not in allowed:
                continue
            if other.number in UNSUPPORTED_COLLECTION_CARD_NUMBERS:
                continue
            completed = self.progress.state.completed_targets(other.card_id)
            if len(completed) >= len(other.targets):
                continue
            return bool(self._can_finish_card_today(other, completed))
        return False

    def _restore_on_last_field(self) -> None:
        """The group was kept for a next card that was then not entered
        (skipped, already complete, failed to open): enter the last card
        again and put the player's group back there (Leo's rule: the tool
        never leaves the skill group changed)."""
        keeper = getattr(self, "skill_group_keeper", None)
        card_id = getattr(self, "_last_field_card_id", None)
        if keeper is None or not keeper.switched or card_id is None:
            return
        try:
            if keeper.read() is not None:
                return  # still on a field: the normal restore does it
            self.task.log_info(
                f"地图采集：结束时不在地图上，回到{card_id}把技能组切回原本那组。"
            )
            entered = self.navigator.select_collection_card(
                card_id, enter_visually_complete=True
            )
            if entered.outcome == CollectionCardSelectionOutcome.ENTERED and wait_for(
                keeper.read, SLOW_PC_GRACE_SECONDS, sleep=self.task.sleep, poll=0.5
            ):
                keeper.restore()
                if not keeper.switched:
                    self.navigator.return_home()
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.task.log_warning(f"地图采集：回地图切回技能组失败：{exc}")

    def _restore_skill_group(self, **kwargs) -> None:
        keeper = getattr(self, "skill_group_keeper", None)
        if keeper is not None:
            keeper.restore(**kwargs)

    def _cards_with_one_retry(self):
        """Every card in order; a card left unfinished by this run (a map
        not confirmed, a failed move, badges still open) is run once more
        straight away, judged again by the game's screen (Leo 2026-10-20
        「一個卡帶就三張地圖而以 不要讓工具判斷錯誤導致沒有完成」).  A card
        that cannot be entered at all is not retried."""
        retried: set[str] = set()
        for card in COLLECTABLE_CARDS:
            yield card
            if card.card_id in retried or not self._card_left_unfinished(card):
                continue
            in_a_row = len(getattr(self, "_failed_in_a_row", ()))
            if in_a_row >= CARDS_FAILED_IN_A_ROW_NO_RETRY and card.card_id in self._failed_in_a_row:
                self._status(
                    "采集进度", f"已经连续{in_a_row}张卡带没跑成，{card.card_id}不再马上重跑，先试下一张"
                )
                self.task.log_warning(
                    f"地图采集：已经连续{in_a_row}张卡带没跑成，{card.label}不再马上重跑，先试下一张。"
                )
                continue
            retried.add(card.card_id)
            self._status("采集进度", f"{card.card_id}没有完成，照游戏画面再跑一次")
            self.task.log_warning(f"地图采集：{card.label}没有完成，再跑一次。")
            self._forget_card_problems(card)
            yield card

    @staticmethod
    def _card_entry_failure_reason(selected) -> str:
        """Why a card was not entered, in the player's words.

        「进不去」 means the card itself (not owned, chapter not open): it is
        not counted as a failure and not run again.  When the card menu never
        opened, the tool's way in failed (a popup over the recent cartridge,
        live 4K 2026-12-05): said as it is, counted, and the card is run again
        at the end like any other failure."""
        message = selected.message if selected is not None else "-"
        if message == QUICK_SWITCH_OPEN_FAILED_MESSAGE:
            return "打不开卡带选择页（从主页点最近卡带后没看到快速切换），这次没进这张卡带"
        if message.startswith(CARD_MENU_HOME_FAILED_PREFIX):
            return f"{message}，这次没进这张卡带"
        return f"进不去（{message}），可能还没有这张卡带或章节还没开"

    def _card_left_unfinished(self, card) -> bool:
        if card.card_id in getattr(self, "_badges_unfinished", set()):
            return True
        if card not in self._skipped_cards:
            return False
        if STORY_NOT_CLEARED in self._skip_reasons.get(card.card_id, ""):
            # The ≡ menu had no 艾琳: a retry reads the same menu (Leo
            # 2026-12-11 「沒有讀到艾琳就提示用戶要通關」).
            self._status("采集进度", f"{card.card_id} ≡菜单里没有艾琳，不再重跑")
            self.task.log_warning(f"地图采集：{card.label}{STORY_NOT_CLEARED}，不再重跑，先跑下一张。")
            return False
        if STORY_ONLY_STARTED in self._skip_reasons.get(card.card_id, ""):
            # Not cleared by the player: a retry meets the same (YES-BD2
            # #177: 角色卡1 was run twice).
            self._status("采集进度", f"{card.card_id} 剧情还没通关，不再重跑")
            self.task.log_warning(f"地图采集：{card.label}{STORY_ONLY_STARTED}，不再重跑，先跑下一张。")
            return False
        if card.card_id in getattr(self, "_no_retry_cards", ()):
            if CIRCLES_NOT_OPEN in self._skip_reasons.get(card.card_id, ""):
                why = "传送页上没有可用的传送阵"
            else:
                why = "回艾琳重来后同一张图还是失败"
            self._status("采集进度", f"{card.card_id} {why}，不再重跑")
            self.task.log_warning(f"地图采集：{card.label}{why}，不再重跑，先跑下一张。")
            return False
        reason = self._skip_reasons.get(card.card_id, "")
        return not reason.startswith("进不去")

    def _forget_card_problems(self, card) -> None:
        """The retry's own outcome is what the report tells."""
        from src.tasks import problem_report

        problem_report.forget_skip()
        problem_report.forget_skip_frames(card.label)
        self._skipped_cards = [item for item in self._skipped_cards if item.card_id != card.card_id]
        self._skill_skips.pop(card.card_id, None)
        self._skip_reasons.pop(card.card_id, None)
        self._unconfirmed_cards.discard(card.card_id)
        self._badges_unfinished.discard(card.card_id)
        if card.card_id in self._unfinished_cards:
            self._unfinished_cards.remove(card.card_id)

    def _go_to_collection_target(self, card, current, target):
        """None when already there, else the navigation result."""
        if current is not None and current.key == target.key:
            return None
        if current is None:
            arrived = self.navigator.prepare_collection_main_area(card.card_id)
            if not arrived.success or target.key == card.targets[0].key:
                return arrived
            current = card.targets[0]
        return self.navigator.advance_collection_map(card.card_id, current, target)

    def _can_finish_card_today(self, card, completed: set[str]) -> bool:
        remaining = [target for target in card.targets if target.key not in completed]
        return self.progress.can_plan_collection(remaining)

    def _skip_card(self, card, reason: str, completed_this_run: int) -> CollectionResult | None:
        """Decision 6 of the 2026-10-10 plan (its default, not yet answered
        by Leo): a card that cannot be entered or travelled no longer stops
        every later card.  It is skipped from the home screen, nothing is
        recorded for it and it stays in 跑图章节.
        None = go on; a result = stop, home was not reached."""
        reason = self._connection_lost() or reason
        self._skipped_cards.append(card)
        self._skip_reasons.setdefault(card.card_id, reason)
        self.task.log_warning(f"地图采集：{card.label}{reason}，先跳过，继续下一张。")
        self._skip_noted = (card, reason)
        self._note_skip_screen()
        # A skipped card keeps the collection group too when a later card
        # follows (Leo 2026-10-15 「一張卡帶跑完都會把技能欄切成錯的 下張圖又
        # 切回來」: 2K, Q_cp7 skipped → group 3, Q_ep1 → group 2 again).  If
        # none is entered after all, the run's end puts it back.
        follow = getattr(self, "_follow_args", None)
        if follow is None or not self._another_card_follows(card, *follow):
            self._restore_skill_group()
        self._note_failed_in_a_row(card, reason, completed_this_run)
        home, why = self._home_after_skip()
        if home:
            return None
        if self._recover_home_after_skip(card, why):
            return None
        return CollectionResult(
            False,
            completed_submaps=completed_this_run,
            message=f"{card.label}跳过后回不到主页（{why}），停止跑图",
        )

    def _home_after_skip(self) -> tuple[bool, str]:
        """(home reached, why not).  A screen that stood still under the
        map's own way home (a box it does not know) is a failed way home, not
        the end of the run: the general way home gets its turn and the next
        cards go on.  YES-BD2 #177: the stuck guard fired here, every card
        after 角色卡3 was lost, and that general way closed the box in 7 s."""
        try:
            returned = self.navigator.return_home()
        except RunOver:
            raise  # the whole run is over (its time, the connection): no way home here
        except FrozenScreen as exc:
            from src.tasks.BaseBD2Task import stuck_reason

            why = stuck_reason(self.task, exc)
            watch_over_again(self.task)
            return False, why
        return bool(returned.success), str(returned.message)

    def _note_failed_in_a_row(self, card, reason: str, completed_this_run: int) -> int:
        """How many different cards have now been skipped with no map done
        since the first of them.  A card that cannot be entered (not owned,
        chapter not open) is the account, not a fault: not counted."""
        if reason.startswith("进不去") or STORY_ONLY_STARTED in reason:
            return len(getattr(self, "_failed_in_a_row", ()))
        failed = getattr(self, "_failed_in_a_row", None)
        if failed is None or getattr(self, "_done_at_last_skip", None) != completed_this_run:
            failed = []
        if card.card_id not in failed:
            failed.append(card.card_id)
        self._failed_in_a_row = failed
        self._done_at_last_skip = completed_this_run
        return len(failed)

    def _note_skip_screen(self) -> None:
        """The 问题摘要 shows where the first skipped card stopped, not the
        run's last screen (player 2026-10-23: 第11章 under 第14章's frame).
        A card skipped for its teleport page showing no usable circle shows
        that page as it was, not the field after it closed (2026-12-05)."""
        card, reason = getattr(self, "_skip_noted", (None, ""))
        kept = getattr(self.navigator, "no_circle_frame", None)
        if kept is not None:
            self.navigator.no_circle_frame = None
        page = (
            kept[1]
            if kept is not None
            and card is not None
            and kept[0] == card.card_id
            and CIRCLES_NOT_OPEN in str(reason)
            else None
        )
        capture = getattr(self.task, "capture_frame", None)
        if capture is None and page is None:
            return
        try:
            from src.tasks import problem_report

            problem_report.note_skip(
                self.task,
                page if page is not None else capture(),
                note=f"{card.label}{reason}" if card is not None else "",
            )
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # a lost picture must never stop the run
            self.task.log_info(f"地图采集：跳过时的画面没留下（{exc}）。")

    def _recover_home_after_skip(self, card, why: str) -> bool:
        """The general way home (back arrow, H, and Esc one step at a time)
        when the map pages' own way found no safe path (YES-BD2 #24: a map
        page left open stopped the whole run; Leo 2026-10-13 「能不能直接esc
        然后换下一张卡带」).  True = home, the next card goes on."""
        if not hasattr(self.task, "capture_frame"):
            return False
        from src.tasks.recovery import recover_to_home

        self.task.log_warning(
            f"地图采集：{card.label}跳过后没认出回主页的路（{why}），改用通用退出再回主页。"
        )
        try:
            return bool(recover_to_home(self.task))
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.task.log_warning(f"地图采集：通用退出失败：{exc}")
            return False

    def _connection_lost(self) -> str:
        """The game's connection dropped under this step: that is the reason,
        not the page or the skill the step was looking for (YES-BD2 #219)."""
        vision = getattr(getattr(self, "navigator", None), "vision", None)
        capture = getattr(vision, "capture", None)
        if capture is None:
            return ""
        from src.tasks.recovery import connection_lost

        return connection_lost(vision, capture())

    def _skip_after_skill_failure(
        self,
        card,
        stage: str,
        result: SkillExecutionResult,
        completed_this_run: int,
    ) -> CollectionResult | None:
        """Leo 2026-10-12: a skill that cannot be confirmed on one map skips
        that card and the run goes on; the report names the card, the map and
        why.  Used-up skills still end the day's run.  None = go on."""
        if result.depleted:
            return self._skill_failure(card.card_id, stage, result, completed_this_run)
        self._record_skill_failure(card.card_id, stage, result)
        if (
            SKILL_BAR_NOT_SEEN in str(result.message)
            and card.card_id in self.progress.state.story_unfinished
        ):
            # Its opening story played on an earlier run (it plays only
            # once): not a skill that failed, the bar is not there yet.
            return self._skip_card(card, STORY_ONLY_STARTED, completed_this_run)
        problem = f"{stage}技能操作失败" + (f"：{result.message}" if result.message else "")
        problem = self._connection_lost() or problem
        self._skill_skips.setdefault(card.card_id, problem)
        if self._press_probably_taken(result):
            self._unconfirmed_cards.add(card.card_id)
        return self._skip_card(card, problem, completed_this_run)

    def _leave_battle(self, card, role) -> str:
        """A field battle on screen after a press: see BaseBD2Task.leave_field_battle."""
        leave = getattr(self.task, "leave_field_battle", None)
        if not callable(leave):
            return "none"
        left = leave(f"地图采集：{card.label}{role.label}")
        if left == "left":
            self._status("采集进度", f"{card.card_id} {role.label}：离开战斗，重做这张图")
        return left

    def _absorb_count_full(self) -> bool:
        """吸收's count on this map read full (steadily) by _absorb_used_up."""
        count = getattr(self, "_map_absorb_count", None)
        return count is not None and count[0] >= count[1]

    def _note_map_problem(self, card, stage: str, result: SkillExecutionResult) -> None:
        """A map whose press could not be confirmed: kept for the report,
        the card's route goes on."""
        self._record_skill_failure(card.card_id, stage, result)
        problem = f"{stage}技能操作失败" + (f"：{result.message}" if result.message else "")
        if card.card_id in self._skill_skips:
            self._skill_skips[card.card_id] += f"；{problem}"
        else:
            self._skill_skips[card.card_id] = problem
        if self._press_probably_taken(result):
            self._unconfirmed_cards.add(card.card_id)
        self.task.log_warning(f"地图采集：{card.label}{problem}，继续下一张图。")

    @staticmethod
    def _press_probably_taken(result: SkillExecutionResult) -> bool:
        """The icon went grey after the press, only its count or toast could
        not be read: most likely done, just not proven (live 4K 2026-10-14,
        压制 11/75 read as 11775).  Leo: 「確定沒做」 and 「沒法確認」 are told
        apart, and the second does not fail the whole run."""
        return "icon=available->used" in str(result.message or "")

    def _with_skipped_cards(self, result: CollectionResult) -> CollectionResult:
        """A skipped card is not done, so the run is never reported as complete."""
        if not self._skipped_cards:
            return result
        cards = list({card.card_id: card for card in self._skipped_cards}.values())
        unconfirmed = getattr(self, "_unconfirmed_cards", set())
        notes = []
        for card in cards:
            if card.card_id not in self._skill_skips:
                continue
            problem = self._skill_skips[card.card_id]
            if card.card_id in unconfirmed:
                problem = problem.replace("技能操作失败", "技能可能已按上但没能确认")
            notes.append(f"{card.label}{problem}，其余地图照跑，没完成的下次运行再补")
        missing = [card for card in cards if card.card_id not in self._skill_skips]
        reasons = getattr(self, "_skip_reasons", {})
        # Circles not yet opened in the player's game lead the note, so the
        # 状态 line, the 问题摘要 and a batch row (cut short) all start with
        # it (Leo 2026-11-20 「傳送門沒開 要說」: a player saw only 「跑图部分流程
        # 未完成」 and found the cause himself).
        not_open = [
            card for card in missing if CIRCLES_NOT_OPEN in str(reasons.get(card.card_id, ""))
        ]
        if not_open:
            notes.insert(0, _circles_not_open_note(not_open, reasons))
            missing = [card for card in missing if card not in not_open]
        # The same for a ≡ menu without 艾琳 (Leo 2026-12-11): the story
        # not cleared is the player's to fix, so it is said first.
        not_cleared = [
            card for card in missing if STORY_NOT_CLEARED in str(reasons.get(card.card_id, ""))
        ]
        if not_cleared:
            notes.insert(0, _story_not_cleared_note(not_cleared, reasons))
            missing = [card for card in missing if card not in not_cleared]
        # And a cartridge still in its opening story (YES-BD2 #177).
        only_started = [
            card for card in missing if STORY_ONLY_STARTED in str(reasons.get(card.card_id, ""))
        ]
        if only_started:
            notes.insert(0, _story_only_started_note(only_started))
            missing = [card for card in missing if card not in only_started]
        if missing:
            names = _card_names(missing)
            # Cards that stopped for the same reason share one entry, so a
            # long run of skips keeps every reason inside the report's line
            # (player 2026-10-19: nine chapters skipped, the reasons of
            # 第5–11章 were cut off after 第3章's).
            grouped: dict[str, list] = {}
            for card in missing:
                if reasons.get(card.card_id):
                    grouped.setdefault(reasons[card.card_id], []).append(card)
            why = "；".join(
                f"{group[0].label}{reason}"
                if len(group) == 1
                else f"{_card_names(group)}都{reason}"
                for reason, group in grouped.items()
            )
            notes.append(
                f"{names}这次跳过，没有完成"
                + (f"（原因：{why}）" if why else "")
            )
        note = "；".join(notes)
        self.task.log_warning(f"地图采集：{note}。")
        # The summary's 「停在」 is 当前阶段: without this it kept the step of
        # the card after the skip (Leo 4K 2026-10-17 「寻找快速切换按钮」).
        info_set = getattr(self.task, "info_set", None)
        if callable(info_set):
            skipped = _card_names(cards)
            # Each lead names its own cards: 「疑似这章主线剧情还没通关，第6章…
            # 角色卡7…跳过」 read as if every card had that cause, when only
            # 角色卡7 did (YES-BD2 #153, the player had cleared them all).
            lead = "".join(
                f"{word}（{_card_names(cards_with)}），"
                for word, cards_with in (
                    (STORY_ONLY_STARTED, only_started),
                    (STORY_NOT_CLEARED, not_cleared),
                    (CIRCLES_NOT_OPEN, not_open),
                )
                if cards_with
            )
            info_set("当前阶段", f"地图采集：{lead}{skipped}跳过，没有完成")
        # Only presses that surely did not happen fail the run; one that
        # most likely took (icon greyed) is reported, not failed.
        failed = any(card.card_id not in unconfirmed for card in cards)
        return replace(
            result,
            success=result.success and not failed,
            message=f"{note}；{result.message}" if result.message else note,
        )

    def _skill_failure(
        self,
        card_id: str,
        stage: str,
        result: SkillExecutionResult,
        completed_this_run: int,
    ) -> CollectionResult:
        self._record_skill_failure(card_id, stage, result)
        if result.depleted:
            self.progress.mark_depleted_today()
            return CollectionResult(
                True,
                depleted=True,
                completed_submaps=completed_this_run,
                message=result.message or f"{card_id}{stage}技能次数已用尽",
            )
        return CollectionResult(
            False,
            completed_submaps=completed_this_run,
            message=(
                f"{card_id}{stage}技能操作失败" + (f"：{result.message}" if result.message else "")
            ),
        )

    def _record_skill_failure(
        self,
        card_id: str,
        stage: str,
        result: SkillExecutionResult,
    ) -> None:
        """Retain bounded, replayable evidence for a final skill miss."""

        message = str(result.message or "")[:SKILL_FAILURE_TEXT_LIMIT]
        evidence = {
            "card": str(card_id),
            "phase": str(stage),
            "completed": bool(result.completed),
            "depleted": bool(result.depleted),
            "message": message,
            "geometry": deepcopy(self._last_skill_geometry),
            "observations": deepcopy(self._last_skill_observations),
        }
        self._skill_failure_evidence.append(evidence)
        try:
            self.task.log_info(
                f"{DIAGNOSTIC_PREFIX}地图采集：技能识别失败证据"
                f"（最近{len(self._skill_failure_evidence)}条） {evidence}"
            )
        except AttributeError:
            pass

    @property
    def skill_failure_evidence(self) -> tuple[dict[str, object], ...]:
        """Return a copy of the bounded failure replay tail for diagnostics."""

        return tuple(deepcopy(item) for item in self._skill_failure_evidence)

    def _status(self, key: str, value) -> None:
        try:
            self.task.info_set(key, value)
        except AttributeError:
            pass

    @staticmethod
    def _leaving_town(card, current, target) -> bool:
        town = card.targets[0].key
        return current is not None and current.key == town and target.key != town

    def _steal_in_town(self, card) -> bool:
        """跑图时顺便偷窃 in the card's town; False = nothing pending any more."""
        self._stage(f"{card.label}：在{card.targets[0].title}顺便偷窃")
        self.steal_in_town(card.card_id)
        self._stage(f"{card.label}：顺便偷窃结束，继续跑图")
        return False

    def _stage(self, step: str) -> None:
        """当前阶段, the step the home page and the 问题摘要 show.

        The card entry sets 「寻找快速切换按钮」 and nothing in the map run
        set it again, so a whole card (walks, teleports, skills) showed that
        step: a player's 每周跑图 at 4:41 in 雷瓦汀 camp, the character on the
        circle, read 「寻找快速切换按钮」 and was reported as stuck there
        (player via Leo 2026-12-05).  Each card and map step says itself."""
        self._status("当前阶段", f"地图采集：{step}")


# The reason of a card that played its opening story on the way in (YES-BD2
# #177): the player had never opened it.
STORY_ONLY_STARTED = "卡带剧情还没通关"
# collector_skills' message for a skill bar it could not confirm.
SKILL_BAR_NOT_SEEN = "未确认采集技能栏"

_NOT_OPEN_MAP = re.compile(re.escape(CIRCLES_NOT_OPEN) + r"：(.+?)的传送页上")


def _circles_not_open_note(cards, reasons: dict) -> str:
    """「疑似未开齐地图传送阵：第1章（卢戈森林深处）、第3章（…）的传送页上没有可用
    的传送阵…」: each card with the map whose circle is not open."""
    places = []
    for card in cards:
        found = _NOT_OPEN_MAP.search(str(reasons.get(card.card_id, "")))
        places.append(f"{card.label}（{found.group(1)}）" if found else card.label)
    return player_fix.mark(
        f"{CIRCLES_NOT_OPEN}：{'、'.join(places)}的传送页上没有可用的传送阵，"
        "请先在游戏里走到那张图开启传送阵；这些卡带这次跳过，没有完成"
    )


_DEAD_EXIT_MAP = re.compile(r"区域地图上点(.+?)出口仍?没有反应")


def _story_not_cleared_note(cards, reasons: dict) -> str:
    """「疑似这章主线剧情还没通关：第12章的≡菜单里没有艾琳…」; a card stopped
    at an exit that did not react names that map (YES-BD2 #183, 角色卡3)."""
    exits = {}
    for card in cards:
        found = _DEAD_EXIT_MAP.search(str(reasons.get(card.card_id, "")))
        if found:
            exits[card.card_id] = found.group(1)
    no_way_back = [card for card in cards if card.card_id not in exits]
    told = []
    if no_way_back:
        told.append(
            f"{_card_names(no_way_back)}的≡菜单里没有艾琳（主线通关后才会出现），"
            "人不在传送阵旁时工具没路回主城"
        )
    told.extend(
        f"{card.label}的≡菜单里没有艾琳（主线通关后才会出现），"
        f"去{exits[card.card_id]}的出口点了没反应，可能要主线走到那里才会开"
        for card in cards
        if card.card_id in exits
    )
    return player_fix.mark(
        f"{STORY_NOT_CLEARED}：{'；'.join(told)}，请先在游戏里通关这章主线；"
        "这些卡带这次跳过，没有完成"
    )


def _story_only_started_note(cards) -> str:
    """「卡带剧情还没通关：角色卡1、角色卡2还在开头的剧情，这次没有跑图…」."""
    return player_fix.mark(
        f"{STORY_ONLY_STARTED}：{_card_names(cards)}还在开头的剧情，这次没有跑图；"
        "请先在游戏里通关剧情，并手动开启所有传送阵，再来跑图"
    )


def _card_names(cards) -> str:
    """「第3章、第5章至第11章」: chapters in a row are named as a range."""
    names: list[str] = []
    run: list = []

    def flush() -> None:
        if len(run) > 2:
            names.append(f"{run[0].label}至{run[-1].label}")
        else:
            names.extend(card.label for card in run)
        run.clear()

    for card in cards:
        if (
            run
            and card.category == run[-1].category
            and card.number == run[-1].number + 1
        ):
            run.append(card)
            continue
        flush()
        run.append(card)
    flush()
    return "、".join(names)
