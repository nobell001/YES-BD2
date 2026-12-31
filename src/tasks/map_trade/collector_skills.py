from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from ok.task.exceptions import FinishedException, TaskDisabledException

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks.map_trade.action_icons import (
    ABSORB_ICON,
    SEARCH_ICON,
    ActionIconDetection,
    ActionIconSpec,
    ActionIconState,
    selected_skill_group,
)
from src.tasks.map_trade.collector_constants import (
    ABSORB_ACTION,
    BATTLE_ACTIONS,
    SUMMON_ACTION,
    SUPPRESS_ACTION,
    ACTION_AFTER_CLICK_SECONDS,
    ACTION_FAILURE_FEEDBACK,
    ACTION_FAILURE_MARKERS,
    ACTION_FEEDBACK_CHARACTER_RATIO,
    ACTION_FEEDBACK_SUCCESS_DELAY_SECONDS,
    ACTION_FEEDBACK_TIMEOUT,
    ACTION_ICON_DETECTION_INTERVAL,
    ACTION_USED_RECHECK_SECONDS,
    ACTION_USED_RECHECKS,
    OTHER_SKILL_TOAST_RATIO,
    DIM_WAIT_VALID_SECONDS,
    ACTION_ICON_DETECTION_SAMPLES,
    ACTION_OCR_WINDOW_INTERVAL,
    ACTION_OCR_WINDOW_SAMPLES,
    ACTION_SUCCESS_FEEDBACK,
    SEARCH_ACTION,
    SEARCH_COUNTDOWN_INTERVAL,
    SEARCH_MISSED_FEEDBACK_COUNTDOWN_SECONDS,
    SEARCH_COUNTDOWN_PATTERN,
    SEARCH_COUNTDOWN_RELATIVE_ROI,
    SEARCH_COUNTDOWN_TIMEOUT,
    SKILL_FAILURE_TEXT_LIMIT,
    SKILL_GROUP_RELATIVE_POINTS,
    SKILL_GROUP_SWITCH_SETTLE_SECONDS,
    SKILL_OCR_UPSCALE,
    SearchCountdownSession,
    SkillAction,
    SkillExecutionResult,
    SkillFeedbackObservation,
    action_feedback_relative_roi,
)
from src.tasks.map_trade.models import (
    DAILY_ABSORB_LIMIT,
    DAILY_SUMMON_LIMIT,
    DAILY_SUPPRESS_LIMIT,
    SNOW_CARD_IDS,
    CollectionMapRole,
    MatchResult,
)
from src.tasks import run_report
from src.tasks.map_trade import monster_badge, other_skills, skill_bar_empty, skill_layout
from src.utils import ocr_count, player_fix
from src.utils.stop_exc import reraise_if_stopping
from src.utils.plain_text import DIAGNOSTIC_PREFIX
from src.utils import ocr_size
from src.utils.press_confirm import wait_for
from src.utils.wait_limits import STUCK_SECONDS

# Used to split a count read without its slash ("7180" -> 7/80) until the
# HUD has shown today's limit (see ``_known_limit``).
SKILL_DAILY_LIMITS = {
    "吸收": DAILY_ABSORB_LIMIT,
    "召集": DAILY_SUMMON_LIMIT,
    "压制": DAILY_SUPPRESS_LIMIT,
}


# Pause between back-to-back skill presses (Leo 2026-09-29: 0.5 s; 10-09
# 0.8 s after a player's 「召集点的太快了经常点不上」 on a slower PC; 10-11
# 1.2 s 「現在跑圖間隔是0.8秒 可以先改成1.2秒」 after a player's 吸收 was only
# pressed at the end).
PIPELINE_CLICK_INTERVAL = 1.2
# Leo 2026-10-14: the player sets it (「這個數字要讓用戶可以編輯 (0.5~2秒)」).
SKILL_INTERVAL_KEY = "技能间隔秒数"
SKILL_INTERVAL_DEFAULT = PIPELINE_CLICK_INTERVAL
SKILL_INTERVAL_RANGE = (0.5, 2.0)
PIPELINE_RECHECK_SECONDS = 0.6
# Looks at a just-pressed icon that did not read at all, ~2 s in total: the
# press's own effect can cover the skill bar for a moment (Leo 2026-10-20,
# ch11 战斗区域1: 吸收 read "absent" right after the press, grey on the
# frames after).
POST_PRESS_ICON_RECHECKS = 3
# A press the game did not take (a player 2026-10-09: 「召集点的太快了经常点
# 不上失败」) is pressed once more after a pause, and then taken as done
# (Leo: 「补按后 你就不要管了」).
PRESS_AGAIN_PAUSE_SECONDS = 1.5
# Map visits on which the game refused a skill pressed on the same steady
# full count (no +1, no success toast) before the day counts as used up
# (_note_full_refusal; player 2026-12-15, 第13章 on snow).
FULL_REFUSAL_MAPS = 2
# The game keeps a skill's words on screen for about 4.5 s.  Read after the next
# press, they are still the last skill's (YES-BD2 #201: 压制's, 1.7 s later).
TOAST_STAYS_SECONDS = 6.0
# Cards on which all three skill groups held no collection skill for sure
# before the run stops (YES-BD2 #200); one card alone goes on to the next.
CARDS_WITHOUT_SKILLS_STOP = 2
# The game added a pause after each skill (YES-BD2 #23: presses too close
# together dropped 召集, so 压制 went first and 召集 came after).  Before the
# next skill is pressed, the last one has to read grey (the game took it) and
# the next one bright again; a still-bright skill is pressed once more right
# there, so the order holds (since 2026-12-05 压制 goes first, alone, before
# 探查; 吸收 then 召集 after it).  Each look is capped.
PRESS_TAKEN_WAIT_SECONDS = 3.0
PRESS_TAKEN_POLL_SECONDS = 0.2
# Slot count readers by icon name (the 压制 icon is named 制服).
# Icon name -> skill name (the 压制 icon is named 制服).
ICON_SKILL = {
    SEARCH_ICON.name: "探查",
    ABSORB_ICON.name: "吸收",
    "召集": "召集",
    "制服": "压制",
}
COUNT_ACTIONS_BY_ICON = {
    ABSORB_ACTION.icon.name: ABSORB_ACTION,
    SUMMON_ACTION.icon.name: SUMMON_ACTION,
    SUPPRESS_ACTION.icon.name: SUPPRESS_ACTION,
}
ACTIONS_BY_ICON = {SEARCH_ACTION.icon.name: SEARCH_ACTION, **COUNT_ACTIONS_BY_ICON}
# The skills with a 「used/limit」 under their icon.
COUNT_LIMITED = frozenset(action.name for action in COUNT_ACTIONS_BY_ICON.values())


# Action records that already count as done on their map.
LOCAL_DONE_STATES = frozenset({"local_done", "pending", "settled", "preexisting_used"})



# Fixed slots (Leo's layout, which the usage page asks players to copy): the
# button face is about 10 px (1080p) above its count, about 70 px across.
SLOT_ICON_ABOVE_COUNT = 10 / 1080
# Pause before looking for a late 探查 countdown and pressing it once more.
SEARCH_RETRY_PAUSE_SECONDS = 1.0
# Digits over a still-bright 探查 glyph must tick down within this pause.
SEARCH_TICK_CONFIRM_SECONDS = 1.2
SEARCH_TICK_MAX_DROP = 3
# 「77」 reads as nothing at 2x on every frame of that second, at 3x it is
# read (4K clone 2026-12-26: 探查 with 77 s left was taken as not running).
SEARCH_COUNTDOWN_SECOND_SCALE = 3.0
# Looks at the free slots for a running countdown, SEARCH_TICK_CONFIRM_SECONDS
# apart: one second that cannot be read is not the end of it.
SEARCH_MOVED_LOOKS = 4
# A 探查 pressed this lately may still run (it counts from 240 s): not finding
# it is no proof that the bar has none.
SEARCH_MAYBE_RUNNING_SECONDS = 300.0
# Leo 2026-11-02 「要有探查在倒數才吸收」: 吸收 is pressed only with at least
# this many seconds left on 探查's countdown (the read and the press are
# ~0.5 s apart).  Less: wait for it to end, start 探查 again, then 吸收.
ABSORB_MIN_SEARCH_SECONDS = 3
# How long a nearly finished 探查 is waited for (looks of 0.5 s).
SEARCH_END_WAIT_LOOKS = 10
SEARCH_END_WAIT_INTERVAL = 0.5
SLOT_ICON_SIZE = 70 / 1080
# The stand-in detection for a washed-out icon pressed at its fixed slot.
SLOT_REASON = "固定栏位：图标被背景干扰，以次数判断"
# A press after which the bar was gone because a field battle began: the
# collector's _leave_battle runs away and does the map again.
BATTLE_AFTER_PRESS_MESSAGE = "按下去后撞到怪进了战斗，逃跑后重做这张图"
# After running from a field battle the field comes back (a short fade);
# 压制 waits for the skill bar this long at most (the stuck limit).
SUPPRESS_AFTER_FLEE_WAIT_SECONDS = STUCK_SECONDS
SUPPRESS_AFTER_FLEE_POLL_SECONDS = 0.3


def relative_roi_center(
    relative_roi: tuple[float, float, float, float], frame_shape: tuple[int, ...]
) -> tuple[int, int]:
    """Client pixel at the middle of a (left, top, right, bottom) relative ROI."""
    height, width = frame_shape[:2]
    left, top, right, bottom = relative_roi
    return round((left + right) / 2 * width), round((top + bottom) / 2 * height)

class SkillExecutionMixin:
    @staticmethod
    def _action_detection_is_stable(
        previous: ActionIconDetection,
        current: ActionIconDetection,
    ) -> bool:
        """Require one state and physical slot identity across two frames."""

        if previous.state is not current.state:
            return False
        if previous.state not in {
            ActionIconState.AVAILABLE,
            ActionIconState.USED,
        }:
            return False
        if previous.semantic_state and current.semantic_state:
            if previous.semantic_state != current.semantic_state:
                return False
        first = previous.match
        second = current.match
        if min(*first.size, *second.size) <= 0:
            return False
        scale = max(
            0.2,
            min(
                abs(float(first.scale or 1.0)),
                abs(float(second.scale or 1.0)),
            ),
        )
        tolerance = max(2, round(6.0 * scale))
        return (
            abs(first.center[0] - second.center[0]) <= tolerance
            and abs(first.center[1] - second.center[1]) <= tolerance
            and abs(first.size[0] - second.size[0]) <= tolerance
            and abs(first.size[1] - second.size[1]) <= tolerance
        )

    @staticmethod
    def _stable_detection(
        detection: ActionIconDetection,
        sample_count: int,
    ) -> ActionIconDetection:
        reason = str(detection.reason or "")
        if "跨帧稳定" not in reason:
            reason = f"{reason}；跨帧稳定确认" if reason else "跨帧稳定确认"
        return replace(
            detection,
            reason=reason,
            stable=True,
            sample_count=max(2, int(sample_count)),
        )

    @staticmethod
    def _unstable_detection(
        detection: ActionIconDetection,
        sample_count: int,
    ) -> ActionIconDetection:
        reason = str(detection.reason or "")
        if "跨帧稳定" not in reason:
            reason = (
                f"{reason}；未达到跨帧稳定确认"
                if reason
                else "未达到跨帧稳定确认"
            )
        return replace(
            detection,
            reason=reason,
            stable=False,
            sample_count=max(1, int(sample_count)),
        )

    @staticmethod
    def _action_detection_rank(detection: ActionIconDetection) -> tuple:
        state_rank = {
            ActionIconState.AVAILABLE: 3,
            ActionIconState.USED: 2,
            ActionIconState.UNKNOWN: 1,
            ActionIconState.ABSENT: 0,
        }
        return (
            state_rank[detection.state],
            detection.match.score,
            detection.match.zncc_score,
            detection.match.pixel_score,
            detection.bright_core_ratio or -1.0,
        )

    def _detect_action_icon(
        self,
        icon: ActionIconSpec,
        *,
        require_stable: bool = False,
    ) -> tuple[object, ActionIconDetection]:
        """Capture a short window so a transient HUD frame cannot cause a miss."""

        stable_required = require_stable
        best_frame = None
        best_detection = None
        previous_detection = None
        observed_samples = 0
        for attempt in range(ACTION_ICON_DETECTION_SAMPLES):
            frame = self.vision.capture()
            detection = self._detect(frame, icon)
            observed_samples += 1
            if (
                best_detection is None
                or self._action_detection_rank(detection)
                > self._action_detection_rank(best_detection)
            ):
                best_frame = frame
                best_detection = detection
            if stable_required:
                if (
                    detection.stable
                    and detection.sample_count >= 2
                    and detection.state
                    in {ActionIconState.AVAILABLE, ActionIconState.USED}
                ):
                    return frame, detection
                if (
                    previous_detection is not None
                    and self._action_detection_is_stable(previous_detection, detection)
                ):
                    return frame, self._stable_detection(
                        detection,
                        max(
                            2,
                            previous_detection.sample_count,
                            detection.sample_count,
                        ),
                    )
                if detection.state in {
                    ActionIconState.AVAILABLE,
                    ActionIconState.USED,
                }:
                    previous_detection = detection
                else:
                    previous_detection = None
                if attempt + 1 < ACTION_ICON_DETECTION_SAMPLES:
                    self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
                continue
            if detection.state not in {
                ActionIconState.ABSENT,
                ActionIconState.UNKNOWN,
            }:
                return frame, detection
            if attempt + 1 < ACTION_ICON_DETECTION_SAMPLES:
                self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
        if best_detection is None:
            best_detection = ActionIconDetection(
                ActionIconState.ABSENT,
                MatchResult(-1.0, (0, 0), (0, 0)),
                reason="未取得图标识别帧",
            )
        if stable_required and best_detection.state in {
            ActionIconState.AVAILABLE,
            ActionIconState.USED,
        }:
            best_detection = self._unstable_detection(
                best_detection,
                observed_samples,
            )
        return best_frame, best_detection

    def _open_skill_menu(
        self,
        expected_icons: tuple[ActionIconSpec, ...],
        *,
        allow_group_one_recovery: bool = False,
    ) -> bool:
        def inspect(frame):
            detections = tuple(self._detect(frame, icon) for icon in expected_icons)
            return detections, all(
                value.state not in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}
                for value in detections
            )

        def inspect_window():
            best_detections = None
            for attempt in range(ACTION_ICON_DETECTION_SAMPLES):
                frame = self.vision.capture()
                current, opened = inspect(frame)
                if opened:
                    return current, True
                if best_detections is None:
                    best_detections = current
                else:
                    best_detections = tuple(
                        max(
                            (previous, candidate),
                            key=self._action_detection_rank,
                        )
                        for previous, candidate in zip(
                            best_detections,
                            current,
                            strict=True,
                        )
                    )
                if attempt + 1 < ACTION_ICON_DETECTION_SAMPLES:
                    self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
            best_detections = best_detections or ()
            return best_detections, all(
                value.state not in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}
                for value in best_detections
            )

        self._menu_missing_icons = frozenset()
        if self._proven_bar_shows(expected_icons):
            return True
        detections, opened = inspect_window()
        if not opened and self._placed_away_from_home(expected_icons):
            # The places are from earlier in the run and no icon is there now:
            # the player may have put the skills in other slots meanwhile
            # (#186).  A number under the old place can be another skill's.
            if self._skills_found_elsewhere(expected_icons, moved=True):
                detections, opened = inspect_window()
        if opened or self._counts_prove_menu(expected_icons):
            self._menu_confirmed(expected_icons)
            return True
        if self._siblings_prove_menu(expected_icons, detections):
            self._menu_confirmed(expected_icons)
            return True
        if self._skills_found_elsewhere(expected_icons):
            # The skills sit in other slots of this group: look again there.
            detections, opened = inspect_window()
            if opened or self._siblings_prove_menu(expected_icons, detections):
                self._menu_confirmed(expected_icons)
                return True
        if self._icons_identified(expected_icons):
            self._menu_confirmed(expected_icons)
            return True

        states = ", ".join(
            f"{icon.name}={value.state.value}"
            for icon, value in zip(expected_icons, detections, strict=True)
        )
        if not allow_group_one_recovery:
            self.task.log_warning(f"地图采集：技能栏未确认：{states}。")
            return False

        # A partial match is not evidence that the wrong group is selected.
        # Never click a fixed group center merely because one action template
        # blinked; recovery is reserved for an all-missing menu in a confirmed
        # story-map context.
        if not all(
            value.state in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}
            for value in detections
        ):
            self.task.log_warning(
                f"地图采集：技能栏部分识别但未确认，不执行技能组1回退：{states}。"
            )
            return False

        # The collection skills may sit in any group (the user keeps cooking
        # in group 1 and 探查/吸收/召集/压制 in group 2, 2026-09-28): try the
        # groups in turn and stay on the one that shows them.
        # The group buttons are pressed only where they are seen: inside a
        # shop (clone 10-11, Q_ep2 雷瓦汀据点) or under a dialogue the whole
        # bar is gone and the three presses landed on whatever was there.
        frame = self.vision.capture()
        current = selected_skill_group(frame)
        if current is None:
            self.task.log_warning(
                "地图采集：画面上没有技能栏（认不出现在是第几组技能），"
                f"不切技能组：{states}。"
            )
            if self._bar_shows_empty(frame):
                # YES-BD2 #159 (海岸沙滩): slots 1-5 bare 「+」 and no group
                # pins -- this cartridge has no skills on the bar yet.
                player_fix.say(
                    self.task,
                    "右下角技能栏是空的（1~5 格都是「+」），没有采集技能可以用",
                    "请把探查、吸收、召集、压制放到技能栏同一组；这张卡带的剧情还没通关、"
                    "还没有这些技能的话，请先通关",
                )
            return False
        keeper = getattr(self, "skill_group_keeper", None)
        if keeper is not None:
            keeper.before_switch()
        # The group that showed them last time first, the one on screen
        # (which just showed none) last: no flip through group 1 on every
        # card (Leo 2026-10-13 「切我的工具列」).
        found = getattr(self, "_collection_skill_group", None)
        groups = sorted(SKILL_GROUP_RELATIVE_POINTS)
        order = [group for group in groups if group == found and group != current]
        order += [group for group in groups if group not in (found, current)]
        order += [group for group in groups if group == current]
        held: dict[int, tuple[str, ...] | None] = {}
        for group in order:
            self._status("技能组切换", f"采集技能未显示，切换到技能组{group}")
            self.task.operate_click(
                *SKILL_GROUP_RELATIVE_POINTS[group], after_sleep=SKILL_GROUP_SWITCH_SETTLE_SECONDS
            )
            detections, opened = inspect_window()
            if not opened and self._skills_found_elsewhere(expected_icons):
                # In this group, in other slots than their usual ones.
                detections, opened = inspect_window()
            if (
                opened
                or self._proven_bar_shows(expected_icons)
                or self._counts_prove_menu(expected_icons)
                or self._siblings_prove_menu(expected_icons, detections)
                or self._icons_identified(expected_icons)
            ):
                self._collection_skill_group = group
                self._present_in_group = set()
                self._menu_confirmed(expected_icons)
                return True
            held[group] = self._no_collection_skill_here()
        states = ", ".join(
            f"{icon.name}={value.state.value}"
            for icon, value in zip(expected_icons, detections, strict=True)
        )
        self.task.log_warning(f"地图采集：三个技能组都没有找到采集技能：{states}。")
        # YES-BD2 #168 (Leo 2026-12-21 「要讓用戶看摘要知道問題在哪裡」):
        # the line above is for the author; the player reads what to do.
        names = "、".join(f"「{icon.name}」" for icon in expected_icons)
        proven = all(names is not None for names in held.values())
        if proven:
            self._stop_if_no_skills_again(held)
        if proven and not any(held.values()):
            player_fix.say(
                self.task,
                "右下角技能栏三组都是空的（1~5 格都是「+」），没有采集技能可以用",
                "请把探查、吸收、召集、压制放到技能栏同一组，再跑一次",
            )
        elif proven:
            player_fix.say(
                self.task,
                f"技能栏三组里都没有采集技能（{skill_layout.groups_text(held)}）",
                "请把探查、吸收、召集、压制放到技能栏同一组，再跑一次",
            )
        else:
            player_fix.say(
                self.task,
                f"技能栏三组里都没找到{names}",
                f"请把{names}和其他采集技能放到技能栏同一组；已经放了还这样，"
                "请用「一键回报」发给作者",
            )
        return False

    def _no_collection_skill_here(self) -> tuple[str, ...] | None:
        """The other skills of the group on screen when it holds no collection
        skill for sure (empty: ()), None when that is not certain."""
        try:
            return other_skills.none_for_collecting(self.vision.capture())
        except Exception:  # a frame it cannot read says nothing
            reraise_if_stopping()
            return None

    def _stop_if_no_skills_again(self, held) -> None:
        """All three groups hold no collection skill for sure, on a second
        card too, and no menu opened in between: the run stops and says so.

        YES-BD2 #200 (v0.6.11, 2026-12-28): the bar held 制作装备, 派遣, 派遣,
        炼金术, 料理 and two empty groups; chapters 1-11 were entered one by
        one for 20 minutes, each ending the same.  Only a formal run
        (Collector.run) counts the cards."""
        cards = getattr(self, "_cards_without_skills", None)
        card = getattr(self, "_card_now", None)
        if cards is None or card is None:
            return
        cards.add(card.card_id)
        if len(cards) >= CARDS_WITHOUT_SKILLS_STOP:
            raise skill_layout.NoCollectionSkills(skill_layout.no_skills_message(held))

    def _bar_shows_empty(self, frame=None) -> bool:
        """The group on screen shows slots 1-5 as bare 「+」 (only asked
        after the collection skills were not found)."""
        try:
            return skill_bar_empty.bar_empty(self.vision.capture() if frame is None else frame)
        except Exception:  # a frame it cannot read says nothing
            reraise_if_stopping()
            return False

    def _check_skill_layout(self, expected_icons=None) -> None:
        """Once a run: the collection skills sit in their fixed slots.

        A player's bar (2026-10-26) held 召集/吸收/压制/探查 in slots 1-4:
        every card pressed slot 1 for 探查, got 召集's 「无可召集的战场怪物」
        and failed one by one.  Two frames must show the same wrong slots;
        an unclear read leaves the check for the next menu.  Only a formal
        run (Collector.run) asks for it; helpers called alone skip it.

        Only the skills this menu is about (``expected_icons``) can be found
        missing.  Player v0.5.15 (1920x1080, 简中, 2026-12-05): in a village
        压制 is dark (it cannot be used there), so it read in no slot while
        slot 4 held 召集 (any slot is fine since #708) and the 探查/吸收 menu
        stopped the run with 「这组技能栏没找到压制」.  Leo: 「村莊不應該要認
        壓制」 -- 压制 is judged only on a battle area, where its menu asks
        for it.  The places of the skills seen are taken from any menu.
        """
        if getattr(self, "_skill_layout_checked", True):
            return
        judged = getattr(self, "_skill_layout_judged", None)
        if judged is None:
            judged = self._skill_layout_judged = set()
        if expected_icons is None:  # every skill (a caller with no menu)
            wanted = {skill for _n, _s, skill, _i in skill_layout.FIXED_SLOTS}
        else:
            wanted = {ICON_SKILL[icon.name] for icon in expected_icons if icon.name in ICON_SKILL}
        if wanted <= judged:
            return
        reads = []
        for attempt in range(2):
            layout = self._read_layout(self.vision.capture())
            if not skill_layout.conclusive(layout):
                return
            reads.append(layout)
            if attempt == 0:
                self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
        moved, wrong = skill_layout.placement(reads)
        wrong = [entry for entry in wrong if entry[2] in wanted]
        # Not found, and nothing to press it for on this map: no reason to
        # turn the groups or to stop, the next map that needs it asks again.
        unneeded = {should for _n, _s, should in wrong if not self._still_to_press(should)}
        wrong = [entry for entry in wrong if entry[2] not in unneeded]
        if wrong:
            # A skill in none of slots 1-5 while its usual slot holds another
            # collection skill: not in this group.  Any slot of any one group
            # is fine (Leo 2026-12-05), so the other groups are looked at
            # first; only a skill in no group stops the run.
            missing = [
                ACTIONS_BY_ICON[icon.name]
                for icon in (SEARCH_ICON, ABSORB_ICON, SUMMON_ACTION.icon, SUPPRESS_ACTION.icon)
                if ICON_SKILL[icon.name] in {should for _n, _seen, should in wrong}
            ]
            if self._seek_in_other_groups(
                missing, (SEARCH_ICON,) + tuple(action.icon for action in BATTLE_ACTIONS)
            ):
                self._check_skill_layout(expected_icons)  # the new group's own slots
                return
            unsure = {should for _n, _s, should in wrong if not self._sure_not_on_bar(should)}
            wrong = [entry for entry in wrong if entry[2] not in unsure]
            if wrong:
                raise skill_layout.SkillLayoutWrong(skill_layout.message(wrong))
            for skill in sorted(unsure):
                self.task.log_info(f"地图采集：{self._left_out_here(skill)}。")
            unneeded |= unsure  # judged again on the next map
        for skill, slot in moved.items():
            self._place(skill, slot)
        judged.update(wanted - unneeded)
        if judged >= {skill for _n, _s, skill, _i in skill_layout.FIXED_SLOTS}:
            self._skill_layout_checked = True

    def _still_to_press(self, skill: str) -> bool:
        """False: the skills this map's presses are for were named
        (_use_actions) and ``skill`` is not one of them, or its press here is
        done already.  The bar is confirmed by all three icons either way."""
        pressing = getattr(self, "_pressing_now", None)
        if pressing is None or skill not in COUNT_LIMITED:
            return True
        names, card_id, map_role = pressing
        if skill not in names:
            return False
        record = self.progress.get_action_record(card_id, map_role, skill) or {}
        return record.get("state") not in LOCAL_DONE_STATES

    def _skills_found_elsewhere(self, expected_icons, *, moved: bool = False) -> bool:
        """The expected icons were not seen where they were looked for: two
        layout reads of slots 1-5 place each collection skill seen in one
        slot on both (any order, Leo 2026-12-05 「不用照順序排」).  True when
        one of ``expected_icons`` got a new place.

        YES-BD2 #186 (v0.6.7 简中 1080, 2026-12-26): group 2 held 飞奔 in slot
        1 and 探查/吸收/召集/压制 in slots 2-5, group 1 was on screen.  This
        look ran only on the group on screen, the groups switched to were
        looked at in the usual slots only: every card failed with 「技能栏三组
        里都没找到「吸收」」.  The player then moved the skills to their usual
        slots while the run went on, and the old places stayed: 探查 was
        pressed where 吸收 was by then.  So this runs on every group, and a
        skill back in its usual slot gets that place again.

        ``moved``: the places known are in doubt, so any collection skill
        read counts.  4K clone 2026-12-26: 召集 and 压制 were read in their new
        slots, 吸收 was not on that look, and all old places stayed."""
        wanted = {ICON_SKILL.get(icon.name) for icon in expected_icons}
        reads = self._read_slots(set(skill_layout.HOME_SLOT) if moved else wanted)
        return reads is not None and bool(self._take_places(reads) & wanted)

    def _read_layout(self, frame) -> dict[int, str | None]:
        """Slot number -> the collection skill there, by its icon; 吸收, 召集
        and 压制 whose icon is not seen, by the number under them.

        YES-BD2 #201 (v0.6.17 繁中 1080, 第13章记忆裂缝, 2026-12-28): 压制 in
        slot 3 had just been used.  Grey on snow its icon is not taken, while
        「9/70」 under it reads well.  The tool said 压制 is in no slot, turned
        all three groups and ended the run, and again 10 minutes later.  Only
        吸收, 召集 and 压制 have a used/limit under them (Leo 2026-11-09), so
        a slot with one that nobody holds is one of those not seen: the one it
        looks most like, or the only one left.  Not clear: nothing is said."""
        layout = skill_layout.read_layout(self.action_icons, frame)
        counted = [action.name for action in COUNT_ACTIONS_BY_ICON.values()]
        unseen = [skill for skill in counted if skill not in layout.values()]
        if not unseen:
            return layout
        numbered = [
            number
            for number, slot in skill_layout.ALL_SLOTS
            if layout[number] is None and self._count_at(frame, slot)
        ]
        if len(unseen) > 1:
            looks = {
                number: skill_layout.closest(self.action_icons, frame, number, unseen)
                for number in numbered
            }
            for number, skill in looks.items():
                if skill is not None and list(looks.values()).count(skill) == 1:
                    layout[number] = skill
            unseen = [skill for skill in unseen if skill not in layout.values()]
            numbered = [number for number in numbered if layout[number] is None]
        if len(unseen) == len(numbered) == 1:
            layout[numbered[0]] = unseen[0]
        return layout

    def _sure_not_on_bar(self, skill: str) -> bool:
        """Each of slots 1-5 of the group on screen holds something else for
        sure, on two looks: another collection skill, a known other skill, a
        bare 「+」, or, for 吸收, 召集 and 压制, no digit under it and not its look.

        Not seeing an icon is no proof: on snow, on sand, under an effect or
        behind the character it is missed, and four times (#201 the last) that
        ended a whole run.  Only this proof may stop one; without it the skill
        is left out on this map and the run goes on."""
        for look in range(2):
            if look:
                self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
            frame = self.vision.capture()
            layout = self._read_layout(frame)
            if skill in layout.values():
                return False
            try:
                bare = skill_bar_empty.slot_scores(frame)
            except Exception:  # a frame it cannot read says nothing
                reraise_if_stopping()
                bare = []
            for index, (number, slot) in enumerate(skill_layout.ALL_SLOTS):
                if layout[number] is not None:
                    continue
                if index < len(bare) and bare[index] >= skill_bar_empty.PLUS_SURE:
                    continue
                text = self._text_under(frame, slot)
                if text is None:  # another known skill
                    continue
                if skill in COUNT_LIMITED:
                    # Its number can be missed too: under 🚫 it is dark on dark.
                    if re.search(r"\d", text) or skill == skill_layout.closest(
                        self.action_icons, frame, number, sorted(COUNT_LIMITED), lead=0.0
                    ):
                        return False
                elif ocr_count.parse_count(text) is None:
                    return False  # 探查 has no number to tell it by
        return True

    def _left_out_here(self, skill: str) -> str:
        """The line for a skill not made out on this map, nothing proven."""
        return (
            f"这张图上没看清「{skill}」在技能栏哪一格（被亮的地面、特效或角色挡住），"
            "这张图先不按它，继续跑"
        )

    def _count_at(self, frame, slot: str) -> bool:
        """A used/limit reads in ``slot`` and no other known skill is there."""
        return ocr_count.parse_count(self._text_under(frame, slot) or "") is not None

    def _text_under(self, frame, slot: str) -> str | None:
        """What reads in the count box of ``slot``; None: another known skill
        is there."""
        found = ""
        try:
            if other_skills.other_skill_at(frame, slot) is not None:
                return None
            for look in ocr_count.LOOKS:
                # Each skill's own box, moved to this slot: they differ a little.
                for action in COUNT_ACTIONS_BY_ICON.values():
                    text = str(
                        self.vision.ocr_text(
                            frame,
                            "栏位次数",
                            relative_roi=skill_layout.count_roi_at(
                                action.fixed_count_relative_roi, action.name, slot
                            ),
                            target_height=ocr_size.READ_HEIGHT,
                            ocr_scale=look.scale,
                            bordered=look.bordered,
                        )
                    )
                    if ocr_count.parse_count(text) is not None:
                        return text
                    found = found or text
        except (AttributeError, TypeError, ValueError, IndexError):
            return found  # vision without OCR (tests, probes)
        return found

    def _read_slots(self, wanted):
        """Two layout reads of slots 1-5, None when one shows no ``wanted``
        skill."""
        reads = []
        for look in range(2):
            if look:
                self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
            layout = self._read_layout(self.vision.capture())
            if not any(skill in wanted for skill in layout.values() if skill):
                return None
            reads.append(layout)
        return reads

    def _take_places(self, reads) -> set[str]:
        """Each collection skill both reads show in one slot is there now;
        the skills whose place changed."""
        moved, _wrong = skill_layout.placement(reads)
        changed = self._drop_taken_places(reads)
        for skill, slot in moved.items():
            if self._slot_of(skill) != slot:
                self._place(skill, slot)
                changed.add(skill)
        for skill, home in skill_layout.HOME_SLOT.items():
            number = skill_layout.slot_number(skill)
            if self._slot_of(skill) not in (None, home) and all(
                layout[number] == skill for layout in reads
            ):
                self._place_home(skill)
                changed.add(skill)
        if changed and not any(SEARCH_ACTION.name in layout.values() for layout in reads):
            # Its icon is not seen: covered by its countdown, maybe elsewhere.
            slot = self._countdown_slot(reads)
            if slot is not None and slot != (
                self._slot_of(SEARCH_ACTION.name) or skill_layout.HOME_SLOT[SEARCH_ACTION.name]
            ):
                if slot == skill_layout.HOME_SLOT[SEARCH_ACTION.name]:
                    self._place_home(SEARCH_ACTION.name)
                else:
                    self._place(SEARCH_ACTION.name, slot)
                changed.add(SEARCH_ACTION.name)
        return changed

    def _icons_identified(self, expected_icons) -> bool:
        """Every expected icon is in its place on two looks, lit or grey not
        clear (skill_layout.IDENTIFIED): the group is right, each skill is
        judged by itself afterwards."""
        for look in range(2):
            if look:
                self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
            frame = self.vision.capture()
            if any(
                self._detect(frame, icon).state not in skill_layout.IDENTIFIED
                for icon in expected_icons
            ):
                return False
        self._status("技能栏确认", "图标认出来了，只是分不清亮还是灰")
        return True

    def _drop_taken_places(self, reads) -> set[str]:
        """A place learnt earlier where both reads show another skill is over;
        the skill goes back to its usual slot like one not seen yet.

        #186 live test (2026-12-26): the skills were moved while 探查 counted
        down.  Its digits cover its icon, so only the other three got their
        new places, 探查 kept the slot 吸收 is in now and was pressed there."""
        placed = getattr(self, "_placement", None) or {}
        dropped = set()
        for skill, slot in list(placed.items()):
            number = skill_layout.slot_number_of(slot)
            held = {layout[number] for layout in reads}
            if len(held) != 1 or held & {None, skill}:
                continue
            placed.pop(skill)
            (getattr(self, "_proven_points", None) or {}).pop(skill, None)
            dropped.add(skill)
            self.task.log_info(
                f"地图采集：技能栏第{number}格现在是{held.pop()}，不再当作{skill}。"
            )
        return dropped

    def _slot_shows_another(self, action: SkillAction) -> bool:
        """Another collection skill is where ``action`` would be pressed: its
        icon, or a count there while ``action`` has none.  One look at that
        slot, the whole bar takes much longer."""
        frame = self.vision.capture()
        slot = self._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
        return any(
            self.action_icons.detect(frame, skill_layout.icon_at_slot(icon, slot)).state
            in skill_layout.IDENTIFIED
            for _number, _home, skill, icon in skill_layout.FIXED_SLOTS
            if skill != action.name
        ) or self._slot_shows_count(action)

    def _slot_shows_count(self, action: SkillAction) -> bool:
        """「0/21」 under the slot of 探查, which has no count: 吸收, 召集 or
        压制 sits there, seen or not (the text stays readable on bright sand
        where the grey icon comes and goes, 4K clone 2026-12-26)."""
        if action.name in COUNT_LIMITED:
            return False
        slot = self._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
        frame = self.vision.capture()
        return self._count_at(frame, slot)

    def _look_for_search_again(self) -> None:
        """探查's slot shows another skill: read the whole bar again.  Still
        a count there afterwards: 探查 is somewhere else, its usual slot and
        its countdown are tried."""
        reads = self._read_slots(set(skill_layout.HOME_SLOT)) or []
        if reads:
            self._take_places(reads)
        if any(SEARCH_ACTION.name in layout.values() for layout in reads) or not (
            self._slot_taken_by(SEARCH_ACTION) is not None or self._slot_shows_count(SEARCH_ACTION)
        ):
            return
        (getattr(self, "_placement", None) or {}).pop(SEARCH_ACTION.name, None)
        slot = self._countdown_slot(reads)
        if slot not in (None, skill_layout.HOME_SLOT[SEARCH_ACTION.name]):
            self._place(SEARCH_ACTION.name, slot)

    def _countdown_slot(self, reads) -> str | None:
        """The one slot whose digits tick down like a running 探查, among the
        slots that show no collection skill and no known other skill."""
        free = [
            slot
            for number, slot in skill_layout.ALL_SLOTS
            if not any(layout[number] for layout in reads)
        ]

        first: dict[str, tuple[int, int]] = {}  # slot -> (look, digits)
        for look in range(SEARCH_MOVED_LOOKS):
            if look:
                self.task.sleep(SEARCH_TICK_CONFIRM_SECONDS)
            ticking = []
            try:
                frame = self.vision.capture()
                for slot in free:
                    if other_skills.other_skill_at(frame, slot) is not None:
                        continue
                    value = self._countdown_at(frame, slot)
                    if value is None:
                        continue
                    seen_at, start = first.setdefault(slot, (look, value))
                    if 0 < start - value <= SEARCH_TICK_MAX_DROP * (look - seen_at):
                        ticking.append(slot)
            except (AttributeError, TypeError, ValueError, IndexError):
                return None  # vision without OCR (tests, probes)
            if ticking:
                return ticking[0] if len(ticking) == 1 else None
            if look and not first:
                return None  # no digits on two looks
        return None

    def _placed_away_from_home(self, expected_icons) -> bool:
        return any(
            skill is not None and self._slot_of(skill) not in (None, skill_layout.HOME_SLOT[skill])
            for skill in (ICON_SKILL.get(icon.name) for icon in expected_icons)
        )

    def _place_home(self, skill: str) -> None:
        self._placement.pop(skill, None)
        (getattr(self, "_proven_points", None) or {}).pop(skill, None)
        number = skill_layout.slot_number(skill)
        self._status("技能栏位置", f"{skill}现在在第{number}格，就在那格按")
        self.task.log_info(f"地图采集：{skill}现在放在技能栏第{number}格，就在那格按。")

    def _forget_places(self) -> None:
        """The game answered a press with another skill's words: what was
        learnt about the slots is not true (any more), read them again."""
        self.task.log_info("地图采集：按到的是别的技能，重新看一次技能栏每一格放了什么。")
        self._placement = {}
        self._proven_points = {}
        self._clicked_points = {}
        self._present_in_group = set()
        if hasattr(self, "_skill_layout_judged"):  # a formal run that checked
            self._skill_layout_checked = False
            self._skill_layout_judged = set()

    # Player v0.5.5 (1920x1080, 简中, 2026-12-04): 每周跑图 stopped with
    # 「技能栏第4格是制作装备，不是压制，其他格也没找到压制」 while the player had
    # put the skills in skill group 2 (「已经放在tab2了」).  Group 1 was on
    # screen and held 吸收/召集 too, so it passed as the collection group
    # (_siblings_prove_menu) and the groups were never switched: the group
    # search ran only when the bar showed none of the skills.  Now a skill
    # proven absent from the group on screen (a blacklisted skill in its
    # slot, or neither its icon nor a number under it, and its icon in no
    # other slot 1-5) sends the tool to the other groups once a run; a group
    # is kept when two looks show the skill among the collection skills, in
    # any slot (Leo 2026-12-05 「只要技能欄這四個技能有在同一個tab裡面就好
    # 不用照順序排」, replacing 12-04's fixed order), and the player's group
    # is put back at the end (SkillGroupKeeper).

    def _menu_confirmed(self, expected_icons) -> None:
        cards = getattr(self, "_cards_without_skills", None)
        if cards:
            cards.clear()
        self._seek_skills_in_other_groups(expected_icons)
        self._check_skill_layout(expected_icons)

    def _seek_skills_in_other_groups(self, expected_icons) -> None:
        missing = getattr(self, "_menu_missing_icons", frozenset())
        actions = [
            ACTIONS_BY_ICON[icon.name]
            for icon in expected_icons
            if icon.name in missing and icon.name in ACTIONS_BY_ICON
        ]
        sought = getattr(self, "_skills_sought_in_groups", None)
        if sought is None or not actions:
            return
        # A skill once seen in this group (its icon in a slot, or a number
        # under it) is not looked at again this run: the bar's other menus
        # on this and later maps skip the check (Leo 2026-12-04 「這樣效率很差
        # 吧」).  A group switch forgets it (_use_group, the group search).
        present = getattr(self, "_present_in_group", None)
        if present is None:
            present = self._present_in_group = set()
        actions = [
            action
            for action in actions
            if action.name not in sought
            and action.name not in present
            and self._still_to_press(action.name)
        ]
        absent = []
        for action in actions:
            verdict = self._not_in_this_group(action)
            if verdict is True:
                absent.append(action)
            elif verdict is False:
                present.add(action.name)
        if absent:
            self._seek_in_other_groups(absent, expected_icons)

    def _seek_in_other_groups(self, actions, expected_icons) -> bool:
        """Once a run per skill: True when another group shows ``actions``
        among the collection skills and is now on screen."""
        sought = getattr(self, "_skills_sought_in_groups", None)
        if sought is None:  # a helper called alone, not a formal run
            return False
        actions = [action for action in actions if action.name not in sought]
        if not actions:
            return False
        sought.update(action.name for action in actions)
        names = "、".join(action.name for action in actions)
        current = selected_skill_group(self.vision.capture())
        if current is None:
            self.task.log_info(
                f"地图采集：这组技能栏没有{names}，但认不出现在是第几组，不去别组找。"
            )
            return False
        keeper = getattr(self, "skill_group_keeper", None)
        if keeper is not None:
            keeper.before_switch()
        for group in sorted(SKILL_GROUP_RELATIVE_POINTS):
            if group == current:
                continue
            self._status("技能组切换", f"第{current}组没有{names}，切到第{group}组找")
            self.task.operate_click(  # 不用确认：下面读技能组和图标确认
                *SKILL_GROUP_RELATIVE_POINTS[group], after_sleep=SKILL_GROUP_SWITCH_SETTLE_SECONDS
            )
            if selected_skill_group(self.vision.capture()) != group:
                continue
            reads = self._group_shows(actions)
            if reads is None:
                continue
            self._use_group(group, reads, expected_icons)
            self._status("技能组切换", f"{names}在第{group}组，换到第{group}组跑")
            self.task.log_info(
                f"地图采集：{names}不在第{current}组，在第{group}组，换到第{group}组跑"
                f"（跑完切回第{current}组）。"
            )
            return True
        self._status("技能组切换", f"第1～3组都没找到{names}，切回第{current}组")
        self.task.operate_click(  # 不用确认：只是切回原本那组，之后照常认图标
            *SKILL_GROUP_RELATIVE_POINTS[current], after_sleep=SKILL_GROUP_SWITCH_SETTLE_SECONDS
        )
        actions = [action for action in actions if self._sure_not_on_bar(action.name)]
        if not actions:
            self.task.log_info(f"地图采集：第1～3组都没看清{names}，也不能确定没有放，继续跑。")
            return False
        names = "、".join(action.name for action in actions)
        self.task.log_warning(
            f"地图采集：第{current}组没有{names}，其他技能组也都没有。"
        )
        player_fix.say(
            self.task,
            f"技能栏三组里都没有「{names}」，用到它的地方会跳过",
            f"想让工具用它，请把「{names}」放到技能栏，和其他采集技能同一组",
        )
        missing = getattr(self, "_skills_in_no_group", None)
        if missing is None:
            missing = self._skills_in_no_group = set()
        missing.update(action.name for action in actions)
        return False

    def _not_in_this_group(self, action: SkillAction) -> bool | None:
        """True: the group on screen clearly lacks ``action`` (its icon in
        none of slots 1-5, and a blacklisted skill in its slot or, for the
        three counted skills, no number under it).  False: it is there (its
        icon in a slot, or a number under it).  None: not clear (探查 has no
        number under it)."""
        frame = self.vision.capture()
        for _number, slot in skill_layout.ALL_SLOTS:
            spec = skill_layout.icon_at_slot(action.icon, slot)
            if self.action_icons.detect(frame, spec).state in skill_layout.IDENTIFIED:
                return False
        if action.name in COUNT_LIMITED and action.name in self._read_layout(frame).values():
            return False  # by its number, in whichever slot
        if self._slot_taken_by(action) is not None:
            return True
        if action.name == SEARCH_ACTION.name:
            return None
        return not self._slot_has_number(action)

    def _group_shows(self, actions):
        """Two layout reads of the group on screen when both show each of
        ``actions`` in some slot 1-5 among the collection skills (at least
        two seen).  Any order (Leo 2026-12-05 「只要技能欄這四個技能有在同一
        個tab裡面就好 不用照順序排」); the slots are placed afterwards
        (_check_skill_layout on the new group)."""
        reads = []
        for look in range(2):
            if look:
                self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
            layout = self._read_layout(self.vision.capture())
            if not skill_layout.conclusive(layout):
                return None
            seen = set(layout.values())
            if any(action.name not in seen for action in actions):
                return None
            reads.append(layout)
        return reads

    def _use_group(self, group: int, reads, expected_icons) -> None:
        """The run goes on in ``group``: what was learnt about the slots of
        the old group (places, proven points, bad slots) no longer holds."""
        self._collection_skill_group = group
        self._present_in_group = set()
        self._placement = {}
        self._proven_points = {}
        self._clicked_points = {}
        self._bad_slots = set()
        seen = {skill for skill in reads[-1].values() if skill}
        self._menu_missing_icons = frozenset(
            icon.name for icon in expected_icons if ICON_SKILL.get(icon.name) not in seen
        )
        self._skill_layout_checked = False  # read again on this group
        self._skill_layout_judged = set()

    def _in_no_group(self, action: SkillAction) -> bool:
        return action.name in (getattr(self, "_skills_in_no_group", None) or ())

    # Leo 2026-11-09 (option A): a collection skill found in any of slots
    # 1-5 is pressed where it is; its icon, count and countdown are read
    # there.  Only one found nowhere stops the run.

    def _place(self, skill: str, slot: str) -> None:
        placed = getattr(self, "_placement", None)
        if placed is None:
            placed = self._placement = {}
        if placed.get(skill) == slot:
            return
        placed[skill] = slot
        (getattr(self, "_proven_points", None) or {}).pop(skill, None)
        self._status(
            "技能栏位置",
            f"{skill}在第{skill_layout.slot_number_of(slot)}格，就在那格按",
        )
        self.task.log_info(
            f"地图采集：{skill}放在技能栏第{skill_layout.slot_number_of(slot)}格，"
            f"不是第{skill_layout.slot_number(skill)}格，就在那格按。"
        )

    def _slot_held_by_other(self, action: SkillAction) -> bool:
        """Another collection skill was placed in the slot ``action`` would
        be pressed at (any order, 2026-12-05): its number there is not
        ``action``'s."""
        return self._collection_skill_in(action) is not None

    def _collection_skill_in(self, action: SkillAction) -> str | None:
        """The other collection skill placed in the slot ``action`` would be
        pressed at, if any."""
        here = self._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
        for skill, slot in (getattr(self, "_placement", None) or {}).items():
            if skill != action.name and slot == here:
                return skill
        return None

    # YES-BD2 #165 (v0.5.64 简中 1080, 2026-12-21): group 1 held 召集 in slot
    # 1 and 吸收 in slot 2, no 探查.  The tool placed 召集 in slot 1 (「召集在
    # 第1格」), saw no 探查 icon, and still pressed 探查's home slot 1 blind:
    # the game answered 「无可召集的战场怪物」 on every chapter, and the other
    # groups were never looked at, because only a blacklisted (non-collection)
    # skill counted as "this slot is taken".  A collection skill placed there
    # takes the slot just the same.
    def _slot_taken_by(self, action: SkillAction) -> str | None:
        """The skill clearly in the slot ``action`` would be pressed at: a
        blacklisted one seen there, or another collection skill placed there."""
        return self._other_skill_in(action) or self._collection_skill_in(action)

    def _slot_of(self, skill: str) -> str | None:
        return (getattr(self, "_placement", None) or {}).get(skill)

    def _slot_no(self, skill: str) -> int:
        slot = self._slot_of(skill)
        return skill_layout.slot_number_of(slot) if slot else skill_layout.slot_number(skill)

    def _icon_here(self, icon: ActionIconSpec) -> ActionIconSpec:
        skill = ICON_SKILL.get(icon.name)
        slot = self._slot_of(skill) if skill else None
        if slot is None or slot == icon.slot_name:
            return icon
        return skill_layout.icon_at_slot(icon, slot)

    def _detect(self, frame, icon: ActionIconSpec):
        return self.action_icons.detect(frame, self._icon_here(icon))

    def _count_roi(self, action: SkillAction):
        home = action.fixed_count_relative_roi
        slot = self._slot_of(action.name)
        if home is None or slot is None:
            return home
        return skill_layout.count_roi_at(home, action.name, slot)

    def _countdown_roi(self):
        slot = self._slot_of(SEARCH_ACTION.name)
        if slot is None:
            return SEARCH_COUNTDOWN_RELATIVE_ROI
        return skill_layout.count_roi_at(SEARCH_COUNTDOWN_RELATIVE_ROI, SEARCH_ACTION.name, slot)

    def _find_elsewhere(self, action: SkillAction):
        """(frame, detection) of ``action``'s icon in another slot (1-5) on
        two looks in a row, now placed there; else None."""
        here = self._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
        for _number, slot in skill_layout.ALL_SLOTS:
            if slot == here:
                continue
            spec = skill_layout.icon_at_slot(action.icon, slot)
            looks = []
            for look in range(2):
                frame = self.vision.capture()
                looks.append((frame, self.action_icons.detect(frame, spec)))
                if looks[-1][1].state not in {ActionIconState.AVAILABLE, ActionIconState.USED}:
                    break
                if look == 0:
                    self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
            if len(looks) == 2 and looks[0][1].state is looks[1][1].state:
                self._place(action.name, slot)
                frame, detection = looks[1]
                return frame, replace(detection, stable=True, sample_count=2)
        return None

    def _find_by_number(self, action: SkillAction):
        """``_slot_detection`` of ``action`` in the slot its number tells
        (_read_layout, two looks), now placed there; else None."""
        if action.name not in COUNT_LIMITED:
            return None
        reads = self._read_slots({action.name})
        if reads is None or action.name not in self._take_places(reads):
            return None
        if self._slot_taken_by(action) is not None:
            return None
        return self._slot_detection(action, seen_bright=True, by_siblings=True)

    # Leo 2026-11-09 「就算前面辨識失敗 就算照常按 有成功了 後面就不用再檢查
    # 就點那個位置避免出錯」: once the game took a press of a skill this run,
    # later maps press the same point without asking the icon matcher first.
    # Guard (Leo 2026-11-09 「無論如何技能圖標下方都要有數字 沒數字 代表根本不
    # 是 吸收召集壓制這三個」): a point is pressed blind only while a number
    # shows under it (a shop, a dialogue or another skill group has none).
    # The press is still judged by the game afterwards (grey, +1, toast), and
    # a grey icon is still the game saying "used", so it is not pressed.

    def _note_pressed(self, action: SkillAction) -> None:
        """When ``action`` was pressed last (_toast_left_over)."""
        pressed = getattr(self, "_pressed_times", None)
        if pressed is None:
            pressed = self._pressed_times = {}
        pressed[action.name] = monotonic()

    def _note_click_point(self, action: SkillAction, center, frame) -> None:
        clicked = getattr(self, "_clicked_points", None)
        if clicked is None:
            clicked = self._clicked_points = {}
        try:
            height, width = frame.shape[:2]
            clicked[action.name] = (center[0] / width, center[1] / height)
        except (AttributeError, TypeError, ValueError, ZeroDivisionError):
            return

    def _prove_click_point(self, action: SkillAction) -> None:
        noted = (getattr(self, "_clicked_points", None) or {}).get(action.name)
        if noted is None:
            return
        proven = getattr(self, "_proven_points", None)
        if proven is None:
            proven = self._proven_points = {}
        proven[action.name] = noted

    def _slot_has_number(self, action: SkillAction) -> bool:
        """Some digit shows in the skill's count box (read or not as a count)."""
        if self._count_roi(action) is None:
            return False
        try:
            if self._read_count(action) is not None:
                return True
        except AttributeError:  # vision without OCR (tests, probes)
            return False
        texts = getattr(getattr(self, "_last_count_read", None), "texts", ()) or ()
        return any(re.search(r"\d", str(text)) for text in texts)

    def _left_field_after_blind_press(self, action: SkillAction) -> str:
        """A press made without its icon seen opened another page (live 4K
        2026-11-09: a potion skill in slot 4 opened 炼金术): the skill bar is
        gone on two looks.  Then Esc once, and the slot is not pressed blind
        again this run (Leo 2026-11-09 「修完 不要再有同類錯誤」): "page".

        "battle" when the bar is gone because a field battle began (player
        summary v0.4.19 2026-11-27 21:00, 第14章战斗区域2): no Esc (in a
        battle it opens the 暂停 menu, which no later look knew, and the run
        sat on it until the still-screen guard), the slot stays allowed;
        the caller hands the map to the run-away and its redo.

        "lost" when the game's connection dropped (YES-BD2 #219: its notice
        covered the bar, Esc closed it and the game restarted): no Esc, the
        slot stays allowed, ``_lost_why`` says it; the way home presses the
        notice's 确认.  "" when the bar is still there."""
        for look in range(2):
            if self._skill_bar_on_screen():
                return ""
            if look == 0:
                self.task.sleep(PIPELINE_RECHECK_SECONDS)
        battle = getattr(self.task, "field_battle_on_screen", None)
        if callable(battle) and battle():
            self.task.log_info(
                f"地图采集：按{action.name}后技能栏不见了，是撞到怪进了战斗（不是别的页面），"
                "不按 Esc，先逃跑再重做这张图。"
            )
            return "battle"
        from src.tasks.recovery import connection_lost

        self._lost_why = connection_lost(self.vision, self.vision.capture())
        if self._lost_why:
            self.task.log_warning(f"地图采集：按{action.name}后技能栏不见了：{self._lost_why}。")
            return "lost"
        bad = getattr(self, "_bad_slots", None)
        if bad is None:
            bad = self._bad_slots = set()
        bad.add(action.name)
        (getattr(self, "_proven_points", None) or {}).pop(action.name, None)
        self.task.log_warning(
            f"地图采集：按{action.name}的固定栏位后技能栏不见了（打开了别的页面），按 Esc 退回。"
        )
        tap = getattr(self.task, "tap_escape", None)
        if tap is not None:
            tap(after_sleep=1.0)
        return "page"

    def suppress_after_flee(self, label: str) -> str:
        """压制 straight after running from a field battle, before anything
        else (Leo 2026-12-01 「跑图撞完怪退出后应该直接压制，不然会一直卡在进战斗
        然后退出」; 2026-11-18 「撞怪後 逃跑 然後清怪」, 「壓制後 怪就消失了」).

        The monster run from still stands by the character.  Until now only
        the map's own redo put 压制 first, and only after its re-checks (吸收's
        count, 探查, the skill bar), while every run-away on the way (the walk
        to a circle, 回主城, the walk's wait, the way home) pressed no 压制 at
        all and walked or waited on: the same monster touched again, run
        away, touched again.  Called by every run-away of 每周跑图
        (MapCollectionTask.leave_field_battle), so no path can miss it.

        Only on the field's skill bar, never blind: the icon seen bright (or
        the point a 压制 press worked earlier this run, with a number under
        it).  A grey 压制 (already used here) or a walk going on is left
        alone.  Nothing is recorded: the map's own presses still prove and
        record 压制 (a grey one counts as done there).  "pressed", "grey",
        "walking" or "" (no bar, no icon), never an exception."""
        try:
            return self._suppress_after_flee(label)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # the run-away itself already worked
            self.task.log_info(f"{label}：逃跑后想马上按压制，但没按成（{exc}）。")
            return ""

    def _suppress_after_flee(self, label: str) -> str:
        icon = SUPPRESS_ACTION.icon
        moving = getattr(self.navigator, "_auto_moving", None)

        def field_back() -> str:
            frame = self.vision.capture()
            if callable(moving) and moving(frame):
                return "walking"
            return "bar" if self._skill_bar_on_screen() else ""

        back = wait_for(
            field_back,
            SUPPRESS_AFTER_FLEE_WAIT_SECONDS,
            sleep=self.task.sleep,
            poll=SUPPRESS_AFTER_FLEE_POLL_SECONDS,
            clock=lambda: monotonic(),
        )
        if back == "walking":
            # The game walks on by itself (a catch, or the walk resumed):
            # it carries the character away from the monster.
            self.task.log_info(f"{label}：逃跑后游戏自己在走，不按压制。")
            return "walking"
        if back is None:
            self.task.log_info(
                f"{label}：逃跑后{SUPPRESS_AFTER_FLEE_WAIT_SECONDS:.0f}秒没看到技能栏，"
                "没能马上按压制。"
            )
            return ""
        if not self._open_skill_menu(
            tuple(action.icon for action in BATTLE_ACTIONS), allow_group_one_recovery=True
        ):
            self.task.log_info(f"{label}：逃跑后没认出采集技能栏，没能马上按压制。")
            return ""
        frame, detection = self._detect_action_icon(icon, require_stable=True)
        if detection.state is ActionIconState.USED and detection.stable:
            self.task.log_info(f"{label}：逃跑后压制图标是灰的（这张图已压制过），不按。")
            return "grey"
        if not (
            detection.state is ActionIconState.AVAILABLE
            and detection.stable
            and detection.match is not None
        ):
            proven = self._proven_detection(SUPPRESS_ACTION)
            if proven is None:
                self.task.log_info(
                    f"{label}：逃跑后没认出压制图标（{detection.state.value}），没能马上按压制。"
                )
                return ""
            frame, detection = proven
        self._status("采集进度", "撞到怪逃跑后，马上按压制清怪")
        self.task.log_info(f"{label}：逃跑后马上按压制，先把怪清掉。")
        self.vision.click_client(  # 不用确认：只为清怪，这张图自己的压制之后照常按、照常核对
            detection.match.center, frame.shape, after_sleep=ACTION_AFTER_CLICK_SECONDS
        )
        self._note_pressed(SUPPRESS_ACTION)
        feedback = self._read_action_feedback(SUPPRESS_ACTION)
        if feedback.outcome == "success":
            self.task.log_info(f"{label}：压制生效（{feedback.text}）。")
        elif feedback.outcome == "failure":
            self.task.log_info(f"{label}：按了压制，游戏回「{feedback.text}」。")
        return "pressed"

    def _skill_bar_on_screen(self) -> bool:
        frame = self.vision.capture()
        if selected_skill_group(frame) is not None:
            return True
        return any(
            self._detect(frame, icon).state
            in {ActionIconState.AVAILABLE, ActionIconState.USED}
            for icon in (SEARCH_ICON, ABSORB_ICON, SUMMON_ACTION.icon, SUPPRESS_ACTION.icon)
        )

    def _other_skill_in(self, action: SkillAction) -> str | None:
        """A blacklisted (non-collection) skill clearly seen where ``action``
        is pressed (other_skills: strict, a veto only)."""
        slot = self._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
        try:
            return other_skills.other_skill_at(self.vision.capture(), slot)
        except (AttributeError, TypeError, ValueError, IndexError):
            return None

    def _stop_if_not_on_bar(self, action: SkillAction) -> None:
        """The other collection skills are on the bar but this one's slot
        shows neither its icon nor a number: looked at once more, then the
        run stops and says how to set the bar (a skill not equipped, or
        another skill in its slot)."""
        self.task.sleep(ACTION_ICON_DETECTION_INTERVAL)
        _frame, detection = self._detect_action_icon(action.icon)
        if detection.state in {ActionIconState.AVAILABLE, ActionIconState.USED}:
            return
        if self._slot_has_number(action) and self._collection_skill_in(action) is None:
            return
        other = self._slot_taken_by(action)
        if other is not None:
            raise skill_layout.SkillLayoutWrong(
                skill_layout.other_skill_message(
                    action.name,
                    other,
                    self._slot_no(action.name),
                    groups_searched=self._in_no_group(action),
                )
            )
        raise skill_layout.SkillLayoutWrong(
            skill_layout.missing_message(action.name, groups_searched=self._in_no_group(action))
        )

    def _proven_bar_shows(self, expected_icons) -> bool:
        proven = getattr(self, "_proven_points", None) or {}
        actions = [
            COUNT_ACTIONS_BY_ICON[icon.name]
            for icon in expected_icons
            if icon.name in COUNT_ACTIONS_BY_ICON
        ]
        known = [action for action in actions if action.name in proven]
        # 有备案：没数字就照常认图标（下面 inspect_window）
        if not known or not any(self._slot_has_number(action) for action in known):
            return False
        self._menu_missing_icons = frozenset(
            action.icon.name for action in actions if action.name not in proven
        )
        self._status("技能栏确认", "技能下方有数字，之前按成功过，直接按")
        self._menu_confirmed(expected_icons)
        return True

    def _proven_detection(self, action: SkillAction):
        """(frame, detection) at the point a press of ``action`` worked
        earlier this run, while a number shows under it."""
        noted = (getattr(self, "_proven_points", None) or {}).get(action.name)
        if action.name in getattr(self, "_bad_slots", ()):
            return None
        if noted is None or not self._slot_has_number(action):
            return None
        if self._slot_taken_by(action) is not None:
            return None
        frame = self.vision.capture()
        height, width = frame.shape[:2]
        x, y = round(noted[0] * width), round(noted[1] * height)
        side = max(4, round(SLOT_ICON_SIZE * height))
        self._status(f"{action.name}图标", "没认出来，下方有数字，按之前按成功的位置")
        return frame, ActionIconDetection(
            ActionIconState.AVAILABLE,
            MatchResult(0.0, (x - side // 2, y - side // 2), (side, side)),
            reason=SLOT_REASON,
            stable=True,
        )

    def _siblings_prove_menu(self, expected_icons, detections) -> bool:
        """Some of the collection icons are seen in their fixed slots: that
        is the collection group, whatever one icon reads.

        A player's 2560x1440 run (2026-11-09, Q_sp1 战斗区域1/2) logged
        「技能栏部分识别但未确认：吸收=available, 召集=available,
        制服=absent」 on every battle map: one icon the matcher did not take
        kept the two it did take unpressed, and only 探查 ran (the same
        stop on 2026-10-11 had 召集=absent).  吸收/召集/压制 exist only in
        the collection group, so two of them seen, or one seen with a count
        readable under any of the expected slots, is enough (Leo 2026-11-06
        「額外線索只幫忙，不能限制」).  Each skill is then judged by its own
        icon or count; the unseen one is pressed at its fixed slot only
        while a number shows under it (``_prepare_action``).
        """
        if len(expected_icons) < 2:
            return False
        seen = [
            icon
            for icon, value in zip(expected_icons, detections, strict=True)
            if value.state in {ActionIconState.AVAILABLE, ActionIconState.USED}
        ]
        if not seen:
            return False
        if len(seen) < 2 and not self._any_count_readable(expected_icons):
            return False
        missing = [icon for icon in expected_icons if icon not in seen]
        self._menu_missing_icons = frozenset(icon.name for icon in missing)
        self._status(
            "技能栏确认",
            "、".join(icon.name for icon in seen)
            + "在固定栏位，"
            + "、".join(icon.name for icon in missing)
            + "图标没认出来：下方有数字就按固定栏位，看游戏的反应",
        )
        return True

    def _any_count_readable(self, expected_icons: tuple[ActionIconSpec, ...]) -> bool:
        for icon in expected_icons:
            action = COUNT_ACTIONS_BY_ICON.get(icon.name)
            if action is None:
                continue
            try:
                if self._read_count(action) is not None:
                    return True
            except AttributeError:  # vision without OCR (tests, probes)
                return False
        return False

    def _counts_prove_menu(self, expected_icons: tuple[ActionIconSpec, ...]) -> bool:
        """The skill group shows when every expected slot reads "used/limit".

        On bright ground (埃克夏城 cobblestones, live 2K 2026-09-29) a greyed
        icon fails its template while its count stays readable; only the
        collection group has counts in those fixed slots.
        """
        actions = [COUNT_ACTIONS_BY_ICON.get(icon.name) for icon in expected_icons]
        if not actions or any(action is None for action in actions):
            return False
        try:
            readable = all(self._read_count(action) is not None for action in actions)
        except AttributeError:  # vision without OCR (tests, probes)
            return False
        if readable:
            self._status("技能组确认", "图标被背景干扰，以固定栏位次数确认技能栏")
            return True
        return False

    def _resume_by_count(
        self,
        action: SkillAction,
        existing: dict[str, object] | None,
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> SkillExecutionResult | None:
        """An ARMED/CLICKED action whose icon cannot be read: its count
        exactly one above the stored baseline proves it ran."""
        if existing is None or str(existing.get("state", "")) not in {"armed", "clicked"}:
            return None
        baseline = existing.get("baseline")
        if not baseline or len(baseline) != 2:
            return None
        self._last_count_window_stable = False
        now = self._read_count_window(action)
        if (
            now is None
            or not self._last_count_window_stable
            or tuple(now) != (int(baseline[0]) + 1, int(baseline[1]))
        ):
            return None
        self.progress.mark_action_local_done(
            card_id, map_role, action.name, pending=False, observed=tuple(now)
        )
        self._status(f"{action.name}状态", f"图标不可读，次数 {baseline[0]}->{now[0]} 证明已执行")
        return SkillExecutionResult(True, now[0] >= now[1])

    @staticmethod
    def _action_text_relative_roi(
        detection: ActionIconDetection,
        frame_shape: tuple[int, ...],
    ) -> tuple[float, float, float, float]:
        height, width = frame_shape[:2]
        left, top = detection.match.position
        icon_width, icon_height = detection.match.size
        return (
            max(0.0, (left - icon_width * 0.25) / max(1, width)),
            max(0.0, (top + icon_height * 0.65) / max(1, height)),
            min(1.0, (left + icon_width * 1.25) / max(1, width)),
            min(1.0, (top + icon_height * 2.15) / max(1, height)),
        )

    @staticmethod
    def _feedback_character_ratio(text: str, keyword: str) -> float:
        actual = Counter(character for character in text if character.isalnum())
        expected = Counter(character for character in keyword if character.isalnum())
        expected_count = sum(expected.values())
        if expected_count <= 0:
            return 0.0
        return sum((actual & expected).values()) / expected_count

    def _read_action_feedback(self, action: SkillAction) -> SkillFeedbackObservation:
        best = SkillFeedbackObservation("", None)
        keywords = (
            *(('success', value) for value in ACTION_SUCCESS_FEEDBACK[action.name]),
            *(('failure', value) for value in ACTION_FAILURE_FEEDBACK.get(action.name, ())),
        )
        end_at = monotonic() + ACTION_FEEDBACK_TIMEOUT
        while True:
            text = self.vision.ocr_text(
                self.vision.capture(),
                f"{action.name}执行反馈",
                relative_roi=action_feedback_relative_roi(),
                target_height=ocr_size.READ_HEIGHT,
            )
            # OCR 只输出简体中文（繁体转换已取消）；引擎可能粘连相邻文本，
            # 先归一再打分，并让显式失败关键字在平分（或更强正向词）时获胜，
            # 确保 ``没有可以吸收`` 不会被当成成功。
            try:
                normalized = self.vision.simplify(text)
            except AttributeError:
                normalized = str(text)
            failure_matches = [
                (self._feedback_character_ratio(normalized, keyword), keyword)
                for outcome, keyword in keywords
                if outcome == "failure"
            ]
            success_matches = [
                (self._feedback_character_ratio(normalized, keyword), keyword)
                for outcome, keyword in keywords
                if outcome == "success"
            ]
            best_failure = max(failure_matches, default=(0.0, ""))
            best_success = max(success_matches, default=(0.0, ""))
            # Characters are counted, not their order, so the success toast
            # plus the game's second line can hold a failure phrase's
            # characters too: 「升星天赋技能后，可获得经验值。召集带奖励的战场
            # 怪物。」 holds 8 of 「无可召集的战场怪物」's 9 (2560x1440 player
            # 2026-10-20, 召集 reported failed and the map blocked).  A failure
            # phrase wins only with its 无/没 in the text, or when no success
            # phrase is there.
            failure_said = any(marker in normalized for marker in ACTION_FAILURE_MARKERS)
            if best_failure[0] >= ACTION_FEEDBACK_CHARACTER_RATIO and (
                failure_said or best_success[0] < ACTION_FEEDBACK_CHARACTER_RATIO
            ):
                best = SkillFeedbackObservation(
                    text,
                    "failure",
                    best_failure[0],
                    best_failure[1],
                )
            elif best_success[0] > best.ratio:
                best = SkillFeedbackObservation(
                    text,
                    "success",
                    best_success[0],
                    best_success[1],
                )
            if text and not best.text:
                best = SkillFeedbackObservation(text, None)
            matched_outcome = (
                best.outcome
                if best.ratio >= ACTION_FEEDBACK_CHARACTER_RATIO
                else None
            )
            feedback_recognized = matched_outcome is not None or (
                action.name == "吸收" and bool(best.text)
            )
            if feedback_recognized:
                break
            remaining = end_at - monotonic()
            if remaining <= 0:
                break
            self.task.sleep(min(ACTION_OCR_WINDOW_INTERVAL, remaining))
        matched_outcome = (
            best.outcome
            if best.ratio >= ACTION_FEEDBACK_CHARACTER_RATIO
            else None
        )
        observation = SkillFeedbackObservation(
            best.text,
            matched_outcome,
            best.ratio,
            best.keyword,
        )
        self._status(
            f"{action.name}执行反馈",
            (
                f"outcome={observation.outcome or 'unknown'}; "
                f"ratio={observation.ratio:.3f}; "
                f"text={observation.text or '-'}"
            ),
        )
        return observation

    def _wait_after_feedback_match(
        self,
        action: SkillAction,
        feedback: SkillFeedbackObservation,
    ) -> None:
        if feedback.outcome is None and not (
            action.name == "吸收" and feedback.text
        ):
            return
        self._status(
            f"{action.name}下一步点击",
            f"反馈已识别，等待{ACTION_FEEDBACK_SUCCESS_DELAY_SECONDS:.1f}秒",
        )
        self.task.sleep(ACTION_FEEDBACK_SUCCESS_DELAY_SECONDS)

    def _read_count_window(
        self,
        action: SkillAction,
        detection: ActionIconDetection | None = None,
        *,
        allow_single: bool = False,
        expect: tuple[int, int] | None = None,
    ) -> tuple[int, int] | None:
        samples: list[tuple[int, int]] = []
        self._last_count_samples: tuple[tuple[int, int], ...] = ()
        for attempt in range(ACTION_OCR_WINDOW_SAMPLES):
            count = self._read_count(action, detection)
            if count is not None:
                if not samples and expect is not None and tuple(count) == tuple(expect):
                    # The caller already holds other proof; a first read that
                    # is exactly what it expects needs no second one.
                    self._last_count_window_stable = False
                    self._status(f"{action.name}次数窗口", f"单帧符合预期={count[0]}/{count[1]}")
                    return count
                samples.append(count)
                # Two equal reads already make the window stable; the third
                # read only cost time (~0.3 s x 6 per battle map).
                if samples.count(count) >= 2:
                    break
            if attempt + 1 < ACTION_OCR_WINDOW_SAMPLES:
                self.task.sleep(ACTION_OCR_WINDOW_INTERVAL)
        if not samples:
            self._last_count_window_stable = False
            return None
        count, occurrences = Counter(samples).most_common(1)[0]
        self._last_count_window_stable = occurrences >= 2
        if occurrences < 2 and not allow_single:
            self._status(
                f"{action.name}次数窗口",
                f"不稳定：{samples}",
            )
            self._last_count_samples = tuple(samples)
            return None
        self._status(
            f"{action.name}次数窗口",
            (
                f"{'稳定' if self._last_count_window_stable else '单帧'}="
                f"{count[0]}/{count[1]}；samples={samples}"
            ),
        )
        if self._last_count_window_stable:
            self._remember_limit(action.name, count[1])
        return count

    def _remember_limit(self, action_name: str, limit: int) -> None:
        """The limit a steady HUD read showed this run.  2K 2026-10-15: 压制
        read 0/75 … 6/75 steadily, yet its default 80 stayed, so "7175" (the
        slash read as 1) could not be split and the card was skipped."""
        seen = getattr(self, "_seen_limits", None)
        if seen is None:
            seen = self._seen_limits = {}
        seen[action_name] = int(limit)

    def _start_search(
        self,
        *,
        map_role: CollectionMapRole,
        slot_fallback: bool = False,
    ) -> SearchCountdownSession | SkillExecutionResult:
        # With the slot fallback the menu was just confirmed by 吸收 (icon
        # or count).  Demanding the 探查 icon too failed on bright ground
        # (2K 2026-10-07 埃克夏城: both read "absent"), cycled all three
        # skill groups and 探查 was never pressed.
        expected = (ABSORB_ICON,) if slot_fallback else (SEARCH_ICON, ABSORB_ICON)
        menu_confirmed = self._open_skill_menu(expected, allow_group_one_recovery=True)
        if not menu_confirmed:
            return SkillExecutionResult(False, message="未确认安全区技能栏")
        search_action = SEARCH_ACTION
        frame, detection = self._detect_action_icon(
            search_action.icon,
            require_stable=True,
        )
        self._report_icon_detection(search_action, detection)
        clear = detection.state is ActionIconState.AVAILABLE and detection.stable
        if not clear and not slot_fallback:
            if detection.state is ActionIconState.ABSENT:
                message = "未识别到探查图标"
            elif not detection.stable:
                message = "探查图标未达到跨帧稳定确认"
            else:
                message = f"探查图标状态不可点击：{detection.state.value}"
            return SkillExecutionResult(False, message=message)
        countdown_roi = self._countdown_roi()
        if clear:
            center = detection.match.center
        else:
            # The icon is washed out by the ground (snow, bright stone): its
            # slot is fixed (the countdown appears over it), so the press goes
            # there and only the toast or countdown proves it started.
            if search_action.name in getattr(self, "_bad_slots", ()):
                return SkillExecutionResult(
                    False,
                    message="技能栏第1格上次按下去打开了别的页面，探查图标也没认出来，这次不再按",
                )
            # The skills may have been moved (#186): never press a slot that
            # shows another skill, nor a 探查 that runs in another slot.
            left = self._search_seconds_left()
            if left is None and (
                self._slot_shows_another(search_action)
                or self._slot_taken_by(search_action) is not None
            ):
                self._look_for_search_again()
                left = self._search_seconds_left()
            if left is not None:
                self._status("采集进度", f"{map_role.label}：探查还在进行，不重复按")
                return SearchCountdownSession(self._countdown_roi(), left)
            countdown_roi = self._countdown_roi()
            other = self._slot_taken_by(search_action)
            if other is not None:
                found = self._find_elsewhere(search_action)
                pressed_at = getattr(self, "_search_pressed_at", None)
                if (
                    found is None
                    and pressed_at is not None
                    and monotonic() - pressed_at < SEARCH_MAYBE_RUNNING_SECONDS
                ):
                    # It was on the bar a moment ago: no reason to turn the
                    # groups or to end the run, the next look finds it.
                    return SkillExecutionResult(
                        False,
                        message=f"技能栏第{self._slot_no(search_action.name)}格是{other}，"
                        "刚才按过的探查换了位置，这次没认出在哪一格",
                    )
                if found is None and self._seek_in_other_groups(
                    [search_action], (SEARCH_ICON, ABSORB_ICON)
                ):
                    # Another group shows 探查 among the collection skills
                    # and is on screen now: start again there.
                    return self._start_search(map_role=map_role, slot_fallback=slot_fallback)
                if found is None:
                    raise skill_layout.SkillLayoutWrong(
                        skill_layout.other_skill_message(
                            search_action.name,
                            other,
                            self._slot_no(search_action.name),
                            groups_searched=self._in_no_group(search_action),
                        )
                    )
                countdown_roi = self._countdown_roi()
            elif self._slot_shows_count(search_action):
                number = self._slot_no(search_action.name)
                return SkillExecutionResult(
                    False,
                    message=f"技能栏第{number}格下面有次数，不是探查，"
                    "其他格也没认出探查，这次不按",
                )
            frame = self.vision.capture()
            center = relative_roi_center(countdown_roi, frame.shape)
            self._status("探查", "图标看不清，按固定栏位并以提示/倒计时确认")
        self.vision.click_client(
            center,
            frame.shape,
            after_sleep=ACTION_AFTER_CLICK_SECONDS,
        )
        # The bar dims right after this press; only then is a grey icon
        # waited out (see _detect_fresh_action_icon).
        self._search_pressed_at = monotonic()
        self._dim_waited_at = None
        feedback = self._read_action_feedback(search_action)
        left = (
            self._left_field_after_blind_press(search_action)
            if not clear and feedback.outcome != "success"
            else ""
        )
        if left == "battle":
            return SkillExecutionResult(False, message=BATTLE_AFTER_PRESS_MESSAGE)
        if left == "lost":
            return SkillExecutionResult(False, message=self._lost_why)
        if left:
            return SkillExecutionResult(
                False,
                message=f"技能栏第{self._slot_no(search_action.name)}格按下去打开了别的页面"
                f"（那格不是探查），已按 Esc 退回。{skill_layout.SETUP_TEXT}",
            )
        if feedback.outcome == "success":
            self._wait_after_feedback_match(search_action, feedback)
        elif not self._search_started_without_feedback():
            message = self._not_started_message(search_action, feedback)
            toast = re.sub(r"\s+", "", str(feedback.text or ""))
            other_toast = self._other_skill_toast(search_action, toast) if toast else None
            if other_toast is not None and not self._toast_left_over(other_toast[0]):
                self._forget_places()  # the caller's second press looks again
            return SkillExecutionResult(False, message=message)
        end_at = monotonic() + SEARCH_COUNTDOWN_TIMEOUT
        last_text = ""
        while monotonic() <= end_at:
            frame = self.vision.capture()
            # The normal search glyph is covered by the countdown digits as
            # soon as the action starts.  Its absence (or a transient
            # ``unknown`` state) is expected and must not veto the fixed OCR
            # countdown evidence.
            last_text = self.vision.ocr_text(
                frame,
                "探查倒计时",
                relative_roi=countdown_roi,
                target_height=ocr_size.READ_HEIGHT,
                ocr_scale=SKILL_OCR_UPSCALE,
            )
            countdown = re.sub(r"\D", "", last_text)
            self._status("探查倒计时", countdown or "-")
            if SEARCH_COUNTDOWN_PATTERN.fullmatch(countdown):
                return SearchCountdownSession(countdown_roi, int(countdown))
            self.task.sleep(SEARCH_COUNTDOWN_INTERVAL)
        self._diagnose(f"探查倒计时没读到：last_ocr={last_text or '-'}")
        return SkillExecutionResult(
            False,
            message="按了探查，游戏显示探查开始，但技能图标上一直没出现倒计时数字",
        )

    def _diagnose(self, text: str) -> None:
        """Raw numbers for the log file; the player's summary skips them."""
        try:
            self.task.log_info(f"{DIAGNOSTIC_PREFIX}地图采集：{text}")
        except AttributeError:  # tasks in tests without a log
            pass

    def _other_skill_toast(self, action: SkillAction, text: str) -> tuple[str, str] | None:
        """(skill, its phrase) when the toast is another collection skill's."""
        best = (0.0, "", "")
        for name in ACTION_SUCCESS_FEEDBACK:
            if name == action.name:
                continue
            phrases = (*ACTION_SUCCESS_FEEDBACK[name], *ACTION_FAILURE_FEEDBACK.get(name, ()))
            for phrase in phrases:
                ratio = self._feedback_character_ratio(text, phrase)
                if ratio > best[0]:
                    best = (ratio, name, phrase)
        return best[1:] if best[0] >= OTHER_SKILL_TOAST_RATIO else None

    def _toast_left_over(self, skill: str) -> bool:
        """``skill`` was itself pressed a moment before 探查: its words on
        screen answer that press, they do not say 探查's slot holds it."""
        pressed = (getattr(self, "_pressed_times", None) or {}).get(skill)
        searched = getattr(self, "_search_pressed_at", None)
        return (
            pressed is not None
            and searched is not None
            and 0 <= searched - pressed <= TOAST_STAYS_SECONDS
        )

    def _not_started_message(self, action: SkillAction, feedback) -> str:
        """Why a press did not start ``action``, in player words."""
        self._diagnose(
            f"{action.name}没有开始：ratio={feedback.ratio:.3f}, text={feedback.text or '-'}"
        )
        toast = re.sub(r"\s+", "", str(feedback.text or ""))
        other = self._other_skill_toast(action, toast) if toast else None
        if other is not None and self._toast_left_over(other[0]):
            return f"按了{action.name}，游戏没有显示{action.name}开始（画面上还是刚才{other[0]}的提示）"
        if other is not None:
            return (
                f"按了{action.name}的位置，游戏却显示{other[0]}的提示「{other[1]}」："
                f"技能栏可能放错位置了。{skill_layout.SETUP_TEXT}"
            )
        if toast:
            return (
                f"按了{action.name}，游戏没有显示{action.name}开始，"
                f"画面上的提示是「{toast[:20]}」"
            )
        return f"按了{action.name}，游戏没有显示{action.name}开始，也没出现倒计时"

    def _unproven_press_message(self, action, before, after, feedback, detection, post) -> str:
        """「按了吸收，次数没变……」: what was seen after the press, in player words."""
        after_text = f"{after[0]}/{after[1]}" if after is not None else "没读到"
        before_text = f"{before[0]}/{before[1]}" if before is not None else "没读到"
        self._diagnose(
            f"{action.name}执行证据不一致：count={before_text}->{after_text}, "
            f"icon={detection.state.value}->{post.state.value}, "
            f"feedback={feedback.outcome or 'unknown'}, text={feedback.text or '-'}"
        )
        if before is None:
            icon = "图标还亮着" if post.state is ActionIconState.AVAILABLE else "按后认不出图标"
            seen = f"按之前没读到次数，{icon}"
        elif after is None:
            seen = f"按之后没读到次数（之前 {before[0]}/{before[1]}）"
        elif tuple(after[:2]) == tuple(before[:2]):
            seen = f"次数没变（还是 {after_text}）"
        else:
            seen = f"次数 {before[0]}/{before[1]} → {after_text}"
        if feedback.outcome == "success":
            said = "游戏有显示成功的提示"
        elif feedback.outcome == "failure":
            said = f"游戏显示「{feedback.keyword or feedback.text}」"
        else:
            said = "游戏也没有显示提示"
        return f"按了{action.name}，{seen}，{said}，不能确定有没有按到"

    def _search_started_without_feedback(self) -> bool:
        """The short toast can be missed on a slow PC while 探查 did start:
        its countdown over the icon is the proof (never clicked again)."""
        end_at = monotonic() + SEARCH_MISSED_FEEDBACK_COUNTDOWN_SECONDS
        while True:
            if self._search_running():
                self.task.log_info("探查：没读到执行提示，但倒计时已出现，视为已开始。")
                return True
            if monotonic() >= end_at:
                return False
            self.task.sleep(SEARCH_COUNTDOWN_INTERVAL)

    def _read_search_countdown(self, frame) -> int | None:
        # 2K live test of #165 (2026-12-21): with 召集 in 探查's slot the box
        # read 召集's count 「13/21」; a single-digit one (「5/21」→521, 「0/21」
        # →021) would pass as a 3-digit countdown, and 探查 would be taken as
        # running and never pressed.  A count (with its 「/」) or another
        # collection skill placed in the slot is no countdown.
        if self._collection_skill_in(SEARCH_ACTION) is not None:
            self._status("探查倒计时", "那格是别的采集技能，不读")
            return None
        return self._read_countdown_box(frame, self._countdown_roi())

    def _countdown_at(self, frame, slot: str) -> int | None:
        return self._read_countdown_box(
            frame,
            skill_layout.count_roi_at(SEARCH_COUNTDOWN_RELATIVE_ROI, SEARCH_ACTION.name, slot),
        )

    def _read_countdown_box(self, frame, roi) -> int | None:
        for scale in (SKILL_OCR_UPSCALE, SEARCH_COUNTDOWN_SECOND_SCALE):
            text = self.vision.ocr_text(
                frame,
                "探查倒计时",
                relative_roi=roi,
                target_height=ocr_size.READ_HEIGHT,
                ocr_scale=scale,
            )
            if re.search(r"\d", text):
                break
        if "/" in text or "／" in text:
            self._status("探查倒计时", f"{text}（是次数，不是倒计时）")
            return None
        countdown = re.sub(r"\D", "", text)
        self._status("探查倒计时", countdown or "-")
        if not SEARCH_COUNTDOWN_PATTERN.fullmatch(countdown) or int(countdown) <= 0:
            return None
        return int(countdown)

    def _search_running(self) -> bool:
        """True only for a live 探查 countdown.

        Leo 2026-10-19 (第三章): 吸收 was pressed with 探查 never started
        (探查拾取物 0/7).  Every "探查 already runs, don't press" decision
        rests on this one check, and it trusted any 1-3 digits OCR found in
        the slot.  The digits cover the glyph while 探查 runs, so digits with
        the idle glyph still showing must also tick down to count.
        """
        return self._search_seconds_left() is not None

    def _search_seconds_left(self) -> int | None:
        """Seconds left on a live 探查 countdown, None when none runs
        (the rules of _search_running)."""
        frame = self.vision.capture()
        first = self._read_search_countdown(frame)
        if first is None:
            return None
        detection = self._detect(frame, SEARCH_ICON)
        # The digits cover the glyph while it runs (ZNCC under 0.45).  4K
        # clone 2026-12-26, bright sand: an idle glyph just under the icon
        # rules (0.940, ZNCC 0.89) was read as 「10」 and 探查 never pressed.
        glyph = detection.state is ActionIconState.AVAILABLE or (
            bool(detection.evidence_candidates)  # measured in this slot
            and detection.match.zncc_score >= SEARCH_ICON.evidence_min_zncc
        )
        if not glyph:
            return first
        self.task.sleep(SEARCH_TICK_CONFIRM_SECONDS)
        second = self._read_search_countdown(self.vision.capture())
        if second is not None and 0 < first - second <= SEARCH_TICK_MAX_DROP:
            return second
        self.task.log_info(
            f"探查：栏位读到数字 {first}→{second if second is not None else '-'}，"
            "但探查图标仍可按且数字没有倒数，不算进行中。"
        )
        return None

    def _search_on_for_absorb(
        self, *, map_role: CollectionMapRole
    ) -> tuple[bool, SkillExecutionResult | None]:
        """(探查 pressed again, failure) right before 吸收 is pressed.

        Player 2026-11-02 (Leo 「要有探查在倒數才吸收」): 探查 ran on the
        first map, was still counting down on arrival at the second (so it
        was not pressed again), and ended just before 吸收 went: the hidden
        items there were missed.  The countdown is read again at the press;
        with too little left it is waited out and 探查 started again.  If it
        cannot be started, 吸收 is not pressed and the map is reported.
        """
        left = self._search_seconds_left()
        if left is not None and left >= ABSORB_MIN_SEARCH_SECONDS:
            return False, None
        if left is not None:
            self._status(
                "采集进度",
                f"{map_role.label}：探查只剩 {left} 秒，等它结束重开探查再吸收",
            )
            for _look in range(SEARCH_END_WAIT_LOOKS):
                self.task.sleep(SEARCH_END_WAIT_INTERVAL)
                left = self._search_seconds_left()
                if left is None or left >= ABSORB_MIN_SEARCH_SECONDS:
                    break
            if left is not None and left >= ABSORB_MIN_SEARCH_SECONDS:
                # A misread small number: the countdown is still long.
                return False, None
        else:
            self._status("采集进度", f"{map_role.label}：要吸收时探查已经结束，先重开探查")
        started = self._ensure_search(map_role=map_role)
        if isinstance(started, SkillExecutionResult):
            return True, SkillExecutionResult(
                False,
                message=(
                    f"要按吸收时探查已经结束，重开探查没有成功（{started.message}），"
                    "这张图先不按吸收，免得漏掉探查才看得到的东西"
                ),
            )
        return True, None

    def _absorb_used_up(
        self, *, card_id: str, map_role: CollectionMapRole
    ) -> SkillExecutionResult | None:
        """Leo 2026-10-05: with 吸收 already at its daily limit a map that
        still needs it is not started at all - no 探查, no 召集/压制 (ch.8
        battle 2 at 21/21 still got all three).  Only a stable count window
        that the game agrees with stops the map (Leo 2026-10-28 「除非你確定跑
        圖次數已經確實滿了」): 吸收 grey with 探查 running.  Before 探查 every
        吸收 reads grey, so 探查 (it uses no count) goes first and 吸收's own
        look decides (_prepare_action); a bright or unreadable 吸收 on a full
        count is pressed alone and the game's answer decides
        (_prepare_before_click, _finish_after_click).  A used-up result or
        None, never another failure (that would end the run)."""
        self._map_absorb_count = None
        existing = self.progress.get_action_record(card_id, map_role, ABSORB_ACTION.name)
        if existing is not None and str(existing.get("state", "")) in LOCAL_DONE_STATES:
            return None
        if self._map_done_this_week(card_id, map_role):
            # Its 吸收 is grey because the map is done: no word on the day.
            return None
        if not self._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True):
            return None
        self._last_count_window_stable = False
        count = self._read_count_window(ABSORB_ACTION)
        if count is not None and self._last_count_window_stable:
            # Only a 吸收 press changes this count: the press on this map
            # starts from it instead of reading it twice again (~0.5 s).
            self._map_absorb_count = tuple(count)
        if count is None or count[0] < count[1] or not self._last_count_window_stable:
            return None
        if not self._search_running():
            self._status(
                "吸收次数", f"读到 {count[0]}/{count[1]}：先开探查，再看吸收图标是不是灰的"
            )
            return None
        frame, icon = self._detect_action_icon(ABSORB_ICON, require_stable=True)
        _frame, icon = self._wait_out_dim(ABSORB_ACTION, frame, icon)
        if icon.state is not ActionIconState.USED or not icon.stable:
            self._status(
                "吸收次数",
                f"读到 {count[0]}/{count[1]}，但吸收图标"
                + ("还亮着" if icon.state is ActionIconState.AVAILABLE else "看不清")
                + "：不算用完，照常做这张图，按了看游戏",
            )
            return None
        if self._confirm_full_count(ABSORB_ACTION, count) is not True:
            # One way of reading is not enough; the map's own 吸收 decides
            # again (_absorb_limit_here) with the count kept.
            return None
        return SkillExecutionResult(
            False,
            True,
            f"吸收今日已用完（次数 {count[0]}/{count[1]}，再读一次也是满的，吸收图标也是灰的），"
            f"{map_role.label}不按吸收/召集/压制，留待次日",
        )

    def _ensure_search(
        self, *, map_role: CollectionMapRole
    ) -> SearchCountdownSession | SkillExecutionResult | None:
        """探查 once per cartridge, before 吸收/召集/压制 (user rule 2026-09-28).

        Decided by text, not by the icon's look (Leo 2026-10-06: snow and
        bright stone wash the half-transparent icon out): a countdown over
        the slot means it is running; otherwise it is pressed (the icon's
        match when clear, else the fixed slot) and counts as started only
        when its toast or countdown appears.  Pressing a running or cooling
        探查 does nothing, and its length (240 s, 60 s…) is never assumed.
        """
        if self._search_running():
            self._status("采集进度", f"{map_role.label}：探查进行中，不重复按")
            return None
        places = dict(getattr(self, "_placement", None) or {})
        if not self._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True):
            return SkillExecutionResult(False, message="未确认采集技能栏")
        if (getattr(self, "_placement", None) or {}) != places and self._search_running():
            # The countdown was read in a slot 探查 is not in any more (#186).
            self._status("采集进度", f"{map_role.label}：探查换了位置，还在进行，不重复按")
            return None
        started = self._start_search(map_role=map_role, slot_fallback=True)
        if not isinstance(started, SkillExecutionResult):
            return started
        # Not proven started.  Leo 2026-10-07: never go on to 吸收 without a
        # 探查 (the hidden items stay unshown and the 吸收 finds nothing).
        # A late countdown is accepted, then one more press; else stop here.
        self.task.sleep(SEARCH_RETRY_PAUSE_SECONDS)
        if self._search_running():
            self._status("采集进度", f"{map_role.label}：探查倒计时出现，已在进行")
            return None
        retried = self._start_search(map_role=map_role, slot_fallback=True)
        if not isinstance(retried, SkillExecutionResult):
            return retried
        return SkillExecutionResult(
            False,
            message=f"探查没有开始（{retried.message}），不按吸收以免浪费次数",
        )

    def _verify_search_countdown(self, session: SearchCountdownSession) -> bool:
        end_at = monotonic() + SEARCH_COUNTDOWN_TIMEOUT
        last_text = ""
        while monotonic() <= end_at:
            last_text = self.vision.ocr_text(
                self.vision.capture(),
                "战斗区域1探查倒计时",
                relative_roi=session.relative_roi,
                target_height=ocr_size.READ_HEIGHT,
                ocr_scale=SKILL_OCR_UPSCALE,
            )
            countdown = re.sub(r"\D", "", last_text)
            self._status("探查倒计时", countdown or "-")
            if SEARCH_COUNTDOWN_PATTERN.fullmatch(countdown):
                return True
            self.task.sleep(SEARCH_COUNTDOWN_INTERVAL)
        self._diagnose(f"战斗区域1探查倒计时没读到：last_ocr={last_text or '-'}")
        self.task.log_warning(
            "地图采集：进入战斗区域1后，探查图标上的倒计时数字不见了（探查可能已经结束）。"
        )
        return False

    def _suppress_first(self, card_id: str, map_role: CollectionMapRole) -> SkillExecutionResult:
        """压制 on its own, before 探查/吸收/召集 on a battle area (Leo
        2026-12-05 「壓制要是最先的 可以減少遇到怪的機率」「探查開著 就 壓制 吸收
        召集」).  The same checks as any press (icon, count, toast, grey);
        a grey 压制 (already done on this map) counts as done."""
        self._status("采集进度", f"{map_role.label}：先按压制清怪，再探查、吸收、召集")
        return self._use_actions((SUPPRESS_ACTION,), card_id=card_id, map_role=map_role)

    def _use_actions(
        self,
        actions: tuple[SkillAction, ...],
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> SkillExecutionResult:
        # A battle area's presses are split around 探查 (压制 first, then
        # 吸收/召集): the bar is still confirmed by all three icons, as when
        # they went in one batch.
        menu_actions = (
            BATTLE_ACTIONS
            if any(action.name in (SUPPRESS_ACTION.name, SUMMON_ACTION.name) for action in actions)
            else actions
        )
        self._pressing_now = (frozenset(action.name for action in actions), card_id, map_role)
        try:
            menu_confirmed = self._open_skill_menu(
                tuple(action.icon for action in menu_actions),
                allow_group_one_recovery=True,
            )
        finally:
            self._pressing_now = None
        if not menu_confirmed:
            return SkillExecutionResult(False, message="未确认采集技能栏")

        depleted = False
        pending_actions: list[str] = []
        # Leo 2026-09-29: the slots are fixed, so the three skills are
        # pressed back to back and verified afterwards (was detect / click /
        # wait / verify one at a time, ~10 s per battle map at 2K).
        self._missed_presses = set()
        self._pressed_again = set()
        self._records_from_this_visit = False
        self._full_reads = set()
        self._steady_full_reads = set()
        # One map visit: a refusal on a full count counts once per visit.
        self._skill_visit_no = getattr(self, "_skill_visit_no", 0) + 1
        results = self._use_actions_pipelined(actions, card_id=card_id, map_role=map_role)
        # Any press the game answered with nothing: the map's other skills
        # may have run after a skill that failed (_use_actions_pipelined).
        missed = next(
            (result for result in results if not result.completed and result.press_again), None
        )
        if missed is not None:
            # Done skills are skipped on the next pass by their records; the
            # bright one is pressed again (its record turns void first).
            self._status(
                "采集技能",
                f"{missed.message}；按钮还亮着，等{PRESS_AGAIN_PAUSE_SECONDS:.1f}秒补按一次",
            )
            self._pressed_again = set(self._missed_presses)
            self._records_from_this_visit = True
            self.task.sleep(PRESS_AGAIN_PAUSE_SECONDS)
            results = self._use_actions_pipelined(actions, card_id=card_id, map_role=map_role)
        for result in results:
            if not result.completed:
                # A skill the game showed used up outweighs a map problem
                # before it.
                used_up = next((other for other in results if other.depleted), None)
                shown = used_up if used_up is not None and not used_up.completed else result
                return SkillExecutionResult(
                    False,
                    used_up is not None,
                    shown.message,
                    tuple(pending_actions) + result.pending_actions,
                )
            depleted = depleted or result.depleted
            pending_actions.extend(result.pending_actions)
        message = ""
        if pending_actions:
            message = "动作已完成；次数待后续明亮帧对账：" + "、".join(pending_actions)
        return SkillExecutionResult(
            True,
            depleted,
            message,
            tuple(pending_actions),
        )

    def _use_actions_pipelined(
        self,
        actions: tuple[SkillAction, ...],
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> list[SkillExecutionResult]:
        """Prepare every action, click them in a row, then verify each.

        The per-action safety is unchanged: the same stable icon detection,
        count baseline, ARMED/CLICKED records and post-click proof (icon
        used + feedback or an exact +1 count) as ``_use_action``.  Only the
        order differs, and the 0.8 s pause after each toast is gone (a
        hidden toast is covered by the +1 count proof).  An action that
        cannot be prepared is reported and the others still go; only one the
        game showed used up stops the batch before any later click.
        """
        results: list[SkillExecutionResult] = []
        armed: list[tuple[SkillAction, object, ActionIconDetection, tuple[int, int] | None]] = []
        later: tuple[SkillAction, ...] = ()
        map_done = False
        self._snow_card = card_id in SNOW_CARD_IDS
        for position, action in enumerate(actions):
            if map_done and action.name == SUPPRESS_ACTION.name:
                # Leo 2026-10-15 「活動卡帶記憶邊緣 戰鬥區 就算沒資源能吸收 也要按
                # 壓制」, and 10-16 the same on 戏水女王 and 角色卡7: grey
                # 吸收/召集 on a battle area skipped 压制 and the card stayed
                # unfinished.  压制 is judged on its own icon on every card
                # (a card is only entered while its badges are unfinished).
                map_done = False
            if map_done and action.name != SUMMON_ACTION.name:
                # Leo 2026-10-07: a grey 吸收 (with 探查 on) means the map was
                # done this week; 压制 stays pressable as monsters come back,
                # and pressing it again only spent a count.
                self.progress.mark_action_seen_done(card_id, map_role, action.name)
                results.append(
                    SkillExecutionResult(True, message="吸收已是灰色，这张图本周做过，跳过")
                )
                continue
            self._grey_done = False
            early, prepared = self._prepare_action(action, card_id=card_id, map_role=map_role)
            if action.name == ABSORB_ACTION.name and early is not None and self._grey_done:
                map_done = True
            elif action.name == SUMMON_ACTION.name and map_done and not (
                early is not None and self._grey_done
            ):
                # 吸收 grey but 召集 still bright: only 吸收 was done here by
                # hand (live 4K 2026-10-09: the run skipped 召集 and 压制 and
                # 💀4 stayed; YES-BD2 #10, E5/E7 marked done without 压制).
                # Leo's rule: grey 吸收 alone is not done, 召集 and 压制 go on.
                map_done = False
            if early is not None:
                results.append(early)
                if not early.completed and early.depleted:
                    # Only a day the game showed used up holds the others back.
                    break
                # One skill that could not be pressed no longer stops the
                # map's others: each goes by its own icon (Leo 2026-10-15
                # 「就算沒資源能吸收 也要按壓制」; 2026-11-09 a 吸收 left
                # unpressed kept 召集/压制 unpressed too).
                continue
            armed.append(prepared)
            if action.name in getattr(self, "_full_reads", ()):
                # Its count read full while the game shows it pressable: it is
                # pressed alone and judged first, the map's other skills only
                # once the game took it (Leo 2026-10-28 「除非你確定跑圖次數已經
                # 確實滿了」; 2026-10-05: at 吸收's limit 召集/压制 stay unpressed).
                later = tuple(actions[position + 1 :])
                break
        stop_after = (
            len(results) if results and not results[-1].completed and results[-1].depleted else None
        )
        clicked = []
        last_click_at = None
        for armed_at, (action, frame, detection, before) in enumerate(armed):
            if clicked:
                last_click_at = self._settle_before_next_press(clicked, action, last_click_at)
            if action.name == ABSORB_ACTION.name:
                pressed_search, failure = self._search_on_for_absorb(map_role=map_role)
                if failure is not None:
                    # Only 吸收 waits for 探查; 召集/压制 go on by their own
                    # icons (Leo 2026-10-15 「就算沒資源能吸收 也要按壓制」).
                    # The map is reported and done again on a later visit;
                    # its armed record is let go (it was never clicked).
                    self.progress.mark_action_void(
                        card_id, map_role, action.name, "探查没开起来，没按吸收"
                    )
                    results.append(failure)
                    continue
                if pressed_search:
                    # The bar dims after 探查: look again before pressing.
                    new_frame, new_detection = self._detect_action_icon(
                        action.icon, require_stable=True
                    )
                    new_frame, new_detection = self._wait_out_dim(
                        action, new_frame, new_detection
                    )
                    if new_detection.state is ActionIconState.AVAILABLE and new_detection.match:
                        frame, detection = new_frame, new_detection
                    last_click_at = None
            if last_click_at is not None:
                # Slower PCs missed presses 0.5 s apart (player, 2026-10-09).
                self.task.sleep(max(0.0, self._click_interval() - (monotonic() - last_click_at)))
            last_click_at = monotonic()
            self.vision.click_client(
                detection.match.center,
                frame.shape,
                after_sleep=ACTION_AFTER_CLICK_SECONDS,
            )
            self.progress.mark_action_clicked(card_id, map_role, action.name)
            self._note_pressed(action)
            self._note_click_point(action, detection.match.center, frame)
            feedback = self._read_action_feedback(action)
            left = self._left_field_after_blind_press(action) if detection.reason == SLOT_REASON else ""
            if left == "lost":
                self.progress.mark_action_void(card_id, map_role, action.name, self._lost_why)
                return results + [SkillExecutionResult(False, message=self._lost_why)]
            if left == "battle":
                # Nothing more is pressed on a battle screen; every press of
                # this map is done again after the run-away (the collector's
                # _leave_battle, 压制 first).
                for pressed in [entry[0] for entry in clicked + armed[armed_at:]]:
                    self.progress.mark_action_void(
                        card_id, map_role, pressed.name, "撞到怪进了战斗，逃跑后重做"
                    )
                return results + [SkillExecutionResult(False, message=BATTLE_AFTER_PRESS_MESSAGE)]
            if left:
                self.progress.mark_action_void(
                    card_id, map_role, action.name, "按下去打开了别的页面，已退回"
                )
                results.append(
                    SkillExecutionResult(
                        False,
                        message=f"技能栏第{self._slot_no(action.name)}格按下去打开了"
                        f"别的页面（那格不是{action.name}），已按 Esc 退回，这次不再按这一格",
                    )
                )
                continue
            clicked.append((action, detection, before, feedback))
        if clicked:
            # Let the last icon finish greying before it is judged (live 2K
            # 2026-09-29: a lone 吸收 read "absent" right after the click);
            # no longer than it takes to read grey.
            last = clicked[-1][0]
            if self._toast_is_enough(clicked[-1][3]):
                pass  # snow card: the success toast is the proof
            elif last.name == SUPPRESS_ACTION.name:
                self.task.sleep(ACTION_FEEDBACK_SUCCESS_DELAY_SECONDS)
            else:
                self._icon_state_within(
                    last.icon, ActionIconState.USED, ACTION_FEEDBACK_SUCCESS_DELAY_SECONDS
                )
        verified = []
        for action, detection, before, feedback in clicked:
            _post_frame, post_detection = self._post_press_icon(
                action.icon, rechecks=0 if self._toast_is_enough(feedback) else None
            )
            self._report_icon_detection(action, post_detection)
            result = self._finish_after_click(
                action,
                card_id=card_id,
                map_role=map_role,
                before=before,
                detection=detection,
                post_detection=post_detection,
                feedback=feedback,
            )
            if (
                not result.completed
                and not result.depleted
                and action.name in getattr(self, "_pressed_again", ())
                and action.name not in getattr(self, "_full_reads", ())
            ):
                # Leo 2026-10-09: a missed press is almost always fixed by
                # the second one, so it is not checked again.  Not on a count
                # read full: there the press may have met the day's limit, so
                # an unproven press is left to the next visit, never recorded
                # done (and both presses answered with nothing is the day used
                # up, _finish_after_click).
                self.progress.mark_action_seen_done(card_id, map_role, action.name)
                self._status(f"{action.name}状态", "已补按一次，不再检查")
                result = SkillExecutionResult(True, result.depleted, "已补按一次，不再检查")
            if result.completed and not result.depleted:
                self._prove_click_point(action)
            verified.append(result)
        if stop_after is not None:
            # Keep the order: verified clicks first, then the failure.
            return verified + results
        if later and not any(result.depleted for result in verified):
            # Taken, refused with this map's own toast, or not proven: the
            # map's other skills are judged on their own icons (Leo 2026-10-15
            # 「就算沒資源能吸收 也要按壓制」).  Only a day the game showed used
            # up holds them back.
            return results + verified + self._use_actions_pipelined(
                later, card_id=card_id, map_role=map_role
            )
        return results + verified

    def _click_interval(self) -> float:
        """The player's gap between skill presses, kept within 0.5-2 s."""
        try:
            value = float(self.task.config.get(SKILL_INTERVAL_KEY, SKILL_INTERVAL_DEFAULT))
        except (AttributeError, TypeError, ValueError):
            value = SKILL_INTERVAL_DEFAULT
        low, high = SKILL_INTERVAL_RANGE
        return min(high, max(low, value))

    def _icon_state_within(self, icon, wanted, timeout: float):
        """Poll single frames until the icon reads ``wanted`` (True) or the
        time runs out (False, with the last detection)."""
        looks = 1 + max(0, round(timeout / PRESS_TAKEN_POLL_SECONDS))
        for look in range(looks):
            frame = self.vision.capture()
            detection = self._detect(frame, icon)
            if detection.state is wanted:
                return True, frame, detection
            if look + 1 < looks:
                self.task.sleep(PRESS_TAKEN_POLL_SECONDS)
        return False, frame, detection

    def _settle_before_next_press(self, clicked, next_action, last_click_at):
        """Wait until the game took the last press and the next skill is
        ready (YES-BD2 #23).  Returns the time the interval counts from."""
        action, detection, before, feedback = clicked[-1]
        if action.name == SUPPRESS_ACTION.name:
            # 压制 can stay bright after a press (monsters come back).
            return last_click_at
        if self._toast_is_enough(feedback):
            return last_click_at
        pressed_again = getattr(self, "_pressed_again", None)
        if pressed_again is None:
            pressed_again = self._pressed_again = set()
        taken, frame, seen = self._icon_state_within(
            action.icon, ActionIconState.USED, PRESS_TAKEN_WAIT_SECONDS
        )
        # A press seen taken keeps its click time: Leo's 1.2 s runs press to
        # press, not from the moment it read grey (that made it ~2 s, live
        # 4K 2026-10-14).
        if not taken and seen.state is ActionIconState.AVAILABLE and action.name not in pressed_again:
            # Still bright: the press was dropped.  Press it again now
            # (Leo 2026-10-13 「按東西沒反應一定要補按吧」), once.
            self._status(f"{action.name}状态", "按了没反应，补按一次再按下一个")
            pressed_again.add(action.name)
            self.vision.click_client(  # 不用确认：下面看变灰，之后再核对次数
                seen.match.center,
                frame.shape,
                after_sleep=ACTION_AFTER_CLICK_SECONDS,
            )
            self._note_pressed(action)
            feedback = self._read_action_feedback(action)
            clicked[-1] = (action, detection, before, feedback)
            taken, _frame, _seen = self._icon_state_within(
                action.icon, ActionIconState.USED, PRESS_TAKEN_WAIT_SECONDS
            )
            last_click_at = monotonic()
        if not taken:
            self._status(f"{action.name}状态", "没看到变灰，照常按下一个，之后再核对")
        ready, _frame, _seen = self._icon_state_within(
            next_action.icon, ActionIconState.AVAILABLE, PRESS_TAKEN_WAIT_SECONDS
        )
        if not ready:
            self._status(f"{next_action.name}状态", "还没亮起，照常按，之后再核对")
        return last_click_at

    def _prepare_action(
        self,
        action: SkillAction,
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ):
        """(early result, None) or (None, (action, frame, detection, before))."""
        existing = self.progress.get_action_record(card_id, map_role, action.name)
        if getattr(self, "_records_from_this_visit", False):
            # The second pass on the same map: what the first pass just
            # recorded stands (its icon may still be dimming).
            early = self._existing_record_outcome(action, existing)
            if early is not None:
                return early, None
        frame, detection = self._detect_fresh_action_icon(action, existing)
        self._report_icon_detection(action, detection)
        bright = detection.state is ActionIconState.AVAILABLE and detection.stable
        if bright and existing is not None:
            # The game shows the skill still to press: an older record that
            # calls it done or pending is let go (Leo 2026-10-20 「以遊戲為
            # 準」; a record written from a press that did not take kept the
            # card's retry from pressing anything).  A used skill greys out,
            # so a press here is never charged twice (Leo 2026-10-07).
            self.progress.mark_action_void(
                card_id, map_role, action.name, "游戏图标还亮着，照游戏画面再按"
            )
            self._status(f"{action.name}状态", "记录说做过，但游戏图标还亮着，照游戏再按")
            existing = self.progress.get_action_record(card_id, map_role, action.name)
        else:
            early = self._existing_record_outcome(action, existing)
            if early is not None:
                return early, None
        if detection.state is ActionIconState.USED and not detection.stable:
            return SkillExecutionResult(
                False,
                message=f"{action.name}图标像是灰的，但连看几次都不一样，认不准就没按",
            ), None
        # Bright, but no two looks in a row agree: pressed at its fixed slot
        # whatever its count reads, and the game's answer decides (4K clone
        # 2026-10-28, 第13章主城区 吸收: its bright core read 0.852 against the
        # 0.85 line and the last look's edge 0.717 against 0.72, while its
        # count read 0/21 steadily; the map was left unpressed, and on a
        # battle map 召集/压制 with it).
        unsteady = detection.state is ActionIconState.AVAILABLE and not detection.stable
        # A pending ARMED/CLICKED record whose icon is not bright is settled
        # by the count first (its icon may read nothing on some maps).
        by_count = None if bright else self._resume_by_count(
            action, existing, card_id=card_id, map_role=map_role
        )
        if by_count is not None:
            return by_count, None
        resumed = self._resume_pending_intent(
            action, existing, detection, card_id=card_id, map_role=map_role
        )
        if resumed is not None:
            return resumed, None
        proven = None
        if (
            unsteady or detection.state in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}
        ) and action.name in getattr(self, "_bad_slots", ()):
            return SkillExecutionResult(
                False,
                message=f"技能栏第{self._slot_no(action.name)}格上次按下去打开了"
                f"别的页面，图标也没认出来，这次不再按",
            ), None
        if unsteady or detection.state in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}:
            proven = self._proven_detection(action)
        if proven is not None:
            frame, detection = proven
        elif unsteady or detection.state in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}:
            # Its icon was not taken while the others proved the bar
            # (_siblings_prove_menu): pressed at its slot like a bright one,
            # the game's answer decides (a press on a used skill does nothing).
            # Only with a number under it: no number, not one of the three.
            other = self._slot_taken_by(action)
            by_siblings = (
                action.icon.name in getattr(self, "_menu_missing_icons", ())
                and action.name not in getattr(self, "_bad_slots", ())
                and other is None
                and not self._slot_held_by_other(action)
                and self._slot_has_number(action)
            )
            elsewhere = None
            if other is not None or (
                action.icon.name in getattr(self, "_menu_missing_icons", ()) and not by_siblings
            ):
                # Its slot holds another skill (blacklist), or neither its
                # icon nor a number: look in the other slots first.
                elsewhere = self._find_elsewhere(action) or self._find_by_number(action)
                if elsewhere is None and not self._sure_not_on_bar(action.name):
                    return SkillExecutionResult(
                        False, message=self._left_out_here(action.name)
                    ), None
                if elsewhere is None and other is not None:
                    raise skill_layout.SkillLayoutWrong(
                        skill_layout.other_skill_message(
                            action.name,
                            other,
                            self._slot_no(action.name),
                            groups_searched=self._in_no_group(action),
                        )
                    )
                if elsewhere is None:
                    self._stop_if_not_on_bar(action)
            slot = elsewhere or self._slot_detection(
                action, seen_bright=unsteady or by_siblings, by_siblings=by_siblings
            )
            if slot is None:
                if unsteady:
                    return SkillExecutionResult(
                        False,
                        message=f"{action.name}图标是亮的，但连看几次都不一样，认不准就没按",
                    ), None
                if detection.state is ActionIconState.ABSENT:
                    return SkillExecutionResult(False, message=f"未识别到{action.name}图标"), None
                return SkillExecutionResult(False, message=f"{action.name}图标状态未知"), None
            frame, detection = slot
        if detection.state is ActionIconState.USED:
            frame, detection, failure = self._grey_with_search_on(
                action, frame, detection, map_role
            )
            if failure is not None:
                return failure, None
        if detection.state is ActionIconState.USED and action.name == ABSORB_ACTION.name:
            limit, frame, detection = self._absorb_limit_here(
                frame, detection, card_id=card_id, map_role=map_role
            )
            if limit is not None:
                return limit, None
        if detection.state is ActionIconState.USED:
            return (
                self._resolve_preexisting_used(
                    action, detection, card_id=card_id, map_role=map_role
                ),
                None,
            )
        before, failure = self._prepare_before_click(
            action, detection, card_id=card_id, map_role=map_role
        )
        if failure is not None:
            return failure, None
        return None, (action, frame, detection, before)

    def _slot_detection(
        self, action: SkillAction, *, seen_bright: bool = False, by_siblings: bool = False
    ):
        """(frame, detection) at the action's fixed slot when its icon is
        washed out but the count under it reads steadily (Leo 2026-10-06:
        decide by the text), or when it was seen bright with no two looks in
        a row agreeing (``seen_bright``): bright is pressed whatever the count
        reads (Leo 2026-10-28 「除非你確定跑圖次數已經確實滿了」).  The press is
        then proven by an exact +1 on that count or the game's answer (the
        icon greying, its toast); a full count is pressed once and judged the
        same way (_finish_after_click)."""
        if self._count_roi(action) is None:
            return None
        self._last_count_window_stable = False
        count = self._read_count_window(action)
        steady = count is not None and self._last_count_window_stable
        if not steady and not seen_bright:
            return None
        frame = self.vision.capture()
        height, width = frame.shape[:2]
        left, top, right, _bottom = self._count_roi(action)
        # The button's face sits just above its count.
        x = round((left + right) / 2 * width)
        y = round((top - SLOT_ICON_ABOVE_COUNT) * height)
        side = max(4, round(SLOT_ICON_SIZE * height))
        match = MatchResult(0.0, (x - side // 2, y - side // 2), (side, side))
        by_count = f"以次数 {count[0]}/{count[1]} 为准" if steady else "次数没读稳，看游戏的反应"
        if by_siblings:
            seen = "图标没认出来（其他采集技能在栏上）"
        elif seen_bright:
            seen = "是亮的，但连看几次都不一样"
        else:
            seen = "看不清"
        self._status(f"{action.name}图标", f"{seen}，按固定栏位，{by_count}")
        detection = ActionIconDetection(
            ActionIconState.AVAILABLE,
            match,
            reason=SLOT_REASON,
            stable=True,
        )
        return frame, detection

    def _detect_fresh_action_icon(self, action: SkillAction, existing):
        """The icon's state; a dark one with no record yet is read again after
        a pause (the bar dims for a moment after 探查)."""
        frame, detection = self._detect_action_icon(action.icon, require_stable=True)
        if existing is not None:
            return frame, detection
        return self._wait_out_dim(action, frame, detection)

    def _wait_out_dim(self, action: SkillAction, frame, detection):
        """A grey icon soon after 探查 was pressed is looked at again after a
        pause: the bar dims for a moment, and a dimmed icon is not the game
        saying the skill is used."""
        # Only a 探查 pressed just now dims the bar, and the dim passes once
        # for the whole bar (Leo 2026-10-15 「切換地圖後 按技能前都要罰站很久」:
        # 2K, 探查 already running, 召集 then 压制 each still waited ~4 s).
        pressed_at = getattr(self, "_search_pressed_at", None)
        if pressed_at is None or monotonic() - pressed_at > DIM_WAIT_VALID_SECONDS:
            return frame, detection
        if getattr(self, "_dim_waited_at", None) is not None:
            return frame, detection
        for _attempt in range(ACTION_USED_RECHECKS):
            if detection.state is not ActionIconState.USED:
                break
            self._status(f"{action.name}图标", "看起来已使用，稍等再看一次")
            self.task.sleep(ACTION_USED_RECHECK_SECONDS)
            frame, detection = self._detect_action_icon(action.icon, require_stable=True)
            self._dim_waited_at = monotonic()
        return frame, detection

    def _use_action(
        self,
        action: SkillAction,
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> SkillExecutionResult:
        existing = self.progress.get_action_record(card_id, map_role, action.name)
        # A process restart may leave an ARMED/CLICKED intent.  Even when the
        # icon is bright again we must not click a second time; a later USED
        # frame can safely reconcile the intent instead.
        early = self._existing_record_outcome(action, existing)
        if early is not None:
            return early
        frame, detection = self._detect_fresh_action_icon(action, existing)
        self._report_icon_detection(action, detection)
        if (
            detection.state in {ActionIconState.AVAILABLE, ActionIconState.USED}
            and not detection.stable
        ):
            return SkillExecutionResult(
                False,
                message=f"{action.name}图标未达到跨帧稳定确认",
            )
        resumed = self._resume_pending_intent(
            action,
            existing,
            detection,
            card_id=card_id,
            map_role=map_role,
        )
        if resumed is not None:
            return resumed
        if detection.state in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}:
            if detection.state is ActionIconState.ABSENT:
                return SkillExecutionResult(
                    False,
                    message=f"未识别到{action.name}图标",
                )
            return SkillExecutionResult(False, message=f"{action.name}图标状态未知")
        if detection.state is ActionIconState.USED:
            frame, detection, failure = self._grey_with_search_on(
                action, frame, detection, map_role
            )
            if failure is not None:
                return failure
        if detection.state is ActionIconState.USED:
            return self._resolve_preexisting_used(
                action,
                detection,
                card_id=card_id,
                map_role=map_role,
            )
        before, failure = self._prepare_before_click(
            action,
            detection,
            card_id=card_id,
            map_role=map_role,
        )
        if failure is not None:
            return failure
        self.vision.click_client(
            detection.match.center,
            frame.shape,
            after_sleep=ACTION_AFTER_CLICK_SECONDS,
        )
        # CLICKED is durable only after the recognized-center click
        # returns successfully.  A crash/exception during the click
        # therefore leaves the pre-click ARMED intent for safe recovery.
        self.progress.mark_action_clicked(card_id, map_role, action.name)
        self._note_pressed(action)
        feedback = self._read_action_feedback(action)
        self._wait_after_feedback_match(action, feedback)
        post_frame, post_detection = self._post_press_icon(action.icon)
        self._report_icon_detection(action, post_detection)
        return self._finish_after_click(
            action,
            card_id=card_id,
            map_role=map_role,
            before=before,
            detection=detection,
            post_detection=post_detection,
            feedback=feedback,
        )

    def _existing_record_outcome(
        self,
        action: SkillAction,
        existing: dict[str, object] | None,
    ) -> SkillExecutionResult | None:
        if existing is None:
            return None
        existing_state = str(existing.get("state", existing.get("status", "")))
        if existing_state in LOCAL_DONE_STATES:
            pending = bool(existing.get("pending", False))
            self._status(
                f"{action.name}状态",
                "已本地完成，待次数对账" if pending else "已本地完成",
            )
            return SkillExecutionResult(
                True,
                pending_actions=(action.name,) if pending else (),
                message=("次数待后续明亮帧对账" if pending else ""),
            )
        return None

    def _resume_pending_intent(
        self,
        action: SkillAction,
        existing: dict[str, object] | None,
        detection: ActionIconDetection,
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> SkillExecutionResult | None:
        if existing is None:
            return None
        existing_state = str(existing.get("state", existing.get("status", "")))
        if existing_state not in {"armed", "clicked", "blocked"}:
            return None
        if detection.state is ActionIconState.USED:
            self.progress.mark_action_local_done(
                card_id,
                map_role,
                action.name,
                pending=True,
            )
            return SkillExecutionResult(
                True,
                message="重启后由稳定已使用状态完成；次数待后续明亮帧对账",
                pending_actions=(action.name,),
            )
        if detection.state is ActionIconState.AVAILABLE:
            # The icon is bright again, so the earlier press did not take
            # (2K 2026-10-07 埃克夏城: a 吸收 without 探查 found nothing and its
            # record blocked the map for the day).  A used one greys out, so
            # pressing again cannot be charged twice (Leo 2026-10-07).
            self.progress.mark_action_void(
                card_id, map_role, action.name, "图标仍可按，上次点击没有生效"
            )
            self._status(f"{action.name}状态", "上次点击没有生效，图标仍可按，再按一次")
            return None
        # Neither grey nor bright: the earlier press is not decided by a
        # record any more (Leo 2026-10-20 「以遊戲為準 不要讓工具紀錄的狀況影
        # 響跑圖」; a 2560x1440 player had ch1-3, 5, 6 all left 「今天不再按这
        # 张图」).  The record is let go and the icon is judged as on any map.
        self.progress.mark_action_void(
            card_id, map_role, action.name, "上次点击没确认，照游戏画面重新判断"
        )
        self._status(f"{action.name}状态", "上次点击没确认，照游戏画面重新判断")
        return None

    def _toast_is_enough(self, feedback) -> bool:
        """On a snow card the game's success toast proves the press; its
        icon is not waited on (``SNOW_CARD_IDS``)."""
        return bool(getattr(self, "_snow_card", False)) and (
            getattr(feedback, "outcome", None) == "success"
        )

    def _post_press_icon(
        self, icon: ActionIconSpec, rechecks: int | None = None
    ) -> tuple[object, ActionIconDetection]:
        """The pressed icon's state, looked at again while it does not read
        at all (the press's effect covering the bar for a moment)."""
        frame, detection = self._detect_action_icon(icon, require_stable=True)
        for _ in range(POST_PRESS_ICON_RECHECKS if rechecks is None else rechecks):
            if detection.state not in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}:
                break
            self.task.sleep(PIPELINE_RECHECK_SECONDS)
            frame, detection = self._detect_action_icon(icon, require_stable=True)
        return frame, detection

    def _grey_with_search_on(self, action, frame, detection, map_role):
        """(frame, detection, failure): a grey icon means "done" only while
        探查 runs (Leo 2026-10-07).  With no countdown, 探查 is turned on
        first and the icon looked at again."""
        if self._search_running():
            return frame, detection, None
        started = self._ensure_search(map_role=map_role)
        if isinstance(started, SkillExecutionResult):
            return frame, detection, started
        frame, detection = self._detect_action_icon(action.icon, require_stable=True)
        # 探查 was just pressed: the dim after it is not "done this week".
        frame, detection = self._wait_out_dim(action, frame, detection)
        return frame, detection, None

    def _absorb_limit_here(self, frame, detection, *, card_id, map_role):
        """(result or None, frame, detection) for a grey 吸收 with 探查 on
        whose count read full on this map (_absorb_used_up).  The day's limit
        only when the game and two ways of reading agree (Leo 2026-10-28
        「除非你確定跑圖次數已經確實滿了」): still grey once the dim after 探查
        passed, and the count read full again another way.  A map recorded
        done this week greys for that reason.  When it cannot be told, the
        map's skills are left for the next visit and the route goes on."""
        full = getattr(self, "_map_absorb_count", None)
        if full is None or full[0] < full[1]:
            return None, frame, detection
        self._map_absorb_count = None
        if self._map_done_this_week(card_id, map_role):
            return None, frame, detection
        frame, detection = self._wait_out_dim(ABSORB_ACTION, frame, detection)
        if detection.state is ActionIconState.AVAILABLE and detection.stable:
            return None, frame, detection  # it was the dim: pressed as usual
        seen = f"吸收次数读到 {full[0]}/{full[1]}"
        if detection.state is not ActionIconState.USED or not detection.stable:
            return (
                SkillExecutionResult(
                    False,
                    False,
                    f"{seen}，吸收图标看不清：不能确定今天用完了，这张图先不按，接着跑下一张图",
                ),
                frame,
                detection,
            )
        confirmed = self._confirm_full_count(ABSORB_ACTION, full)
        if confirmed is True:
            return (
                SkillExecutionResult(
                    False,
                    True,
                    f"吸收今日已用完（次数 {full[0]}/{full[1]}，再读一次也是满的；"
                    f"开了探查吸收图标仍是灰的），{map_role.label}不按召集/压制，留待次日",
                ),
                frame,
                detection,
            )
        why = "再读一次没读出来" if confirmed is None else "再读一次读到的不一样"
        return (
            SkillExecutionResult(
                False,
                False,
                f"吸收图标是灰的，{seen}，但{why}：不能确定是今天用完了还是这张图本周做过，"
                "这张图先不按，接着跑下一张图",
            ),
            frame,
            detection,
        )

    def _map_done_this_week(self, card_id: str, map_role: CollectionMapRole) -> bool:
        """The map is recorded done this week (its grey 吸收 says so)."""
        try:
            return map_role.value in self.progress.state.completed_targets(card_id)
        except AttributeError:
            return False

    def _resolve_preexisting_used(
        self,
        action: SkillAction,
        detection: ActionIconDetection,
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> SkillExecutionResult:
        """Grey on arrival: done on this map this week, by this PC or the
        other one (Leo 2026-10-07).  It is not pressed and never waits for
        a count: 2K 埃克夏森林深处's grey 吸收 waited for an old 待对账 record
        and stopped the run."""
        self.progress.mark_action_seen_done(card_id, map_role, action.name)
        self._grey_done = True
        if action.name == SUPPRESS_ACTION.name and self._suppress_locked(map_role):
            return SkillExecutionResult(True, message="压制是灰的、怪还没清，按不了，跳过")
        self._status(f"{action.name}状态", "图标已是灰色：这张图本周已做过，跳过")
        return SkillExecutionResult(True, message="动作已使用，跳过点击")

    def _suppress_locked(self, map_role: CollectionMapRole) -> bool:
        """压制 is grey with monsters left on the map: not done, but it can't
        be pressed (monster_badge).  The map goes on as before (all its maps
        done = the card is done, Leo 2026-10-21); the player is told, once a
        card."""
        try:
            left = monster_badge.monsters_left(self.vision.capture())
            count = self._read_count(SUPPRESS_ACTION) if left else None
        except Exception as exc:  # 看不了骷髅数字：照以前当作做过
            reraise_if_stopping()
            self._status("压制状态", f"看左上角剩余怪物时出错：{exc}")
            return False
        if not left:
            return False
        card = getattr(self, "_card_now", None)
        name = card.label if card is not None else map_role.label
        self._status("压制状态", f"{map_role.label}：图标是灰的，左上角还有怪没清，压制没做到")
        told = self.__dict__.setdefault("_suppress_locked_told", set())
        if name not in told:
            told.add(name)
            if count is not None and count[0] >= count[1]:
                why = f"今天的压制次数用完了（{count[0]}/{count[1]}）"
            else:
                why = "多半是这章剧情（或重玩）还没打完，打完才能压制"
            note = f"{name}压制没做到：图标是灰的，怪还没清。{why}"
            self.task.log_warning(f"地图采集：{note}。")
            run_report.add_skip_note(note)
        return True

    def _prepare_before_click(
        self,
        action: SkillAction,
        detection: ActionIconDetection,
        *,
        card_id: str,
        map_role: CollectionMapRole,
    ) -> tuple[tuple[int, int] | None, SkillExecutionResult | None]:
        # Only 吸收 takes the count read before the map (压制 now goes first
        # and must not use it up, 2026-12-05).
        cached = None
        if action.name == ABSORB_ACTION.name:
            cached = getattr(self, "_map_absorb_count", None)
            self._map_absorb_count = None
        if cached is not None:
            before = cached
            self._last_count_window_stable = True
            self._status(f"{action.name}次数窗口", f"沿用本图刚读到的稳定次数={before[0]}/{before[1]}")
        else:
            self._last_count_window_stable = False
            before = self._read_count_window(action, detection)
        # Leo 2026-10-28 「除非你確定跑圖次數已經確實滿了」 (and 10-15 「要以遊戲為
        # 主」): the count never holds a press back.  The game shows the skill
        # pressable, so it is pressed and the game's answer decides
        # (_finish_after_click); only a press it refuses on a full count ends
        # the day.
        if before is None:
            self._status(
                f"{action.name}次数",
                f"没读出来（{self._count_failure_reason()}），图标亮着，照游戏按",
            )
        else:
            self._status(f"{action.name}次数", f"{before[0]}/{before[1]}")
            # Leo 2026-10-07: each map's 吸收/召集/压制 works once a week and a
            # used one greys out, so a press can never be charged twice.  With
            # 探查 running, a pressable icon is pressed; unsettled earlier counts
            # are only tidied up here, they never hold a press back.
            if self.progress.pending_count(action.name) and self._last_count_window_stable:
                self.progress.reconcile_pending(action.name, before)
                self.progress.settle_unconsumed_preexisting(
                    action.name, before, card_id=card_id, map_role=map_role
                )
            if before[0] >= before[1]:
                # Full by the count, pressable by the game: one of the two is
                # wrong.  It is pressed alone first (_use_actions_pipelined).
                self._full_reads = getattr(self, "_full_reads", set()) | {action.name}
                if self._last_count_window_stable:
                    self._steady_full_reads = getattr(self, "_steady_full_reads", set()) | {
                        action.name
                    }
                self._status(
                    f"{action.name}次数",
                    f"读到 {before[0]}/{before[1]}，但游戏显示还能按：先单独按一次，看游戏接不接受",
                )
        if before is None or before[0] < before[1]:
            # This press's own read decides (a second pass may read it right).
            self._full_reads = getattr(self, "_full_reads", set()) - {action.name}
            self._steady_full_reads = getattr(self, "_steady_full_reads", set()) - {action.name}
        if not self.progress.arm_action(
            card_id,
            map_role,
            action.name,
            baseline=before,
        ):
            # Only an earlier press still unsettled refuses this (the daily
            # limit never does): not a used-up day.
            return None, SkillExecutionResult(
                False,
                message=f"{action.name}还有上一次没确认完的点击，这张图先不按",
            )
        return before, None

    def _finish_after_click(
        self,
        action: SkillAction,
        *,
        card_id: str,
        map_role: CollectionMapRole,
        before: tuple[int, int] | None,
        detection: ActionIconDetection,
        post_detection: ActionIconDetection,
        feedback: SkillFeedbackObservation,
    ) -> SkillExecutionResult:
        count_detection = post_detection if post_detection.present else detection
        self._last_count_window_stable = False
        # ``before`` is None when the count did not read: the game's answer
        # (icon, toast) decides alone.  A count read full on a pressable skill
        # (_prepare_before_click) ends the day only when the game does not
        # answer this press at all, twice (Leo 2026-10-28 「除非你確定跑圖次數
        # 已經確實滿了」).
        full_read = before is not None and action.name in getattr(self, "_full_reads", ())
        expect = None
        if (
            before is not None
            and feedback.outcome == "success"
            and post_detection.state is ActionIconState.USED
            and not self.progress.pending_count(action.name)
        ):
            # Its toast said success and the icon is steadily grey: one read
            # showing exactly +1 already proves it (as a single exact +1 does
            # below); the second read only cost time (2K 10-12, ~0.5 s each).
            expect = (before[0] + 1, before[1])
        after = self._read_count_window(
            action,
            count_detection,
            allow_single=True,
            expect=expect,
        )
        post_window_stable = bool(self._last_count_window_stable)
        icon_used = post_detection.state is ActionIconState.USED
        # A press never lowers the count, so a lower read is a misread.
        # Player 2026-10-15 (1080p, 角色卡3 主城区): 吸收 16/21 read 7/21
        # after the press (17 without its thin leading 1) while the icon
        # turned grey; the card was skipped as 「执行证据不一致」.  The
        # misread is never trusted or reconciled; with the icon greyed it
        # counts as done and the count is checked again on a later frame.
        impossible_read = bool(
            before is not None
            and after is not None
            and after[1] == before[1]
            and after[0] < before[0]
        )
        raw_after = after
        if impossible_read:
            self._status(
                f"{action.name}次数读错",
                f"{before[0]}/{before[1]}->{after[0]}/{after[1]}（次数不会变少，不采用）",
            )
            after = None
            post_window_stable = False
        exact_single_increment = bool(
            before is not None
            and after is not None
            and after[1] == before[1]
            and after[0] == before[0] + 1
        )
        if after is not None:
            self._status(f"{action.name}次数", f"{after[0]}/{after[1]}")
            if post_window_stable:
                self.progress.reconcile_pending(action.name, after)

        # Explicit failure wins over a stale/bright post frame.  Absorb's
        # positive token is accepted only with a stable USED post state; a
        # negative token is never converted into success.
        if (
            feedback.outcome == "failure"
            and before is not None
            and after is not None
            and tuple(after) == tuple(before)
            and post_window_stable
            and not full_read
        ):
            # "Nothing to absorb / summon / subdue here", with 探查 running
            # and the count unchanged: the map was already done, e.g. from
            # the other PC on the same account (Leo 2026-10-07: judge by the
            # game's result, not by this PC's records).  Done, nothing used.
            self.progress.mark_action_local_done(
                card_id, map_role, action.name, pending=False, observed=tuple(after)
            )
            self._status(f"{action.name}状态", f"这张图已经做过（{feedback.text}），不扣次数")
            return SkillExecutionResult(True, False, "这张图已经做过")
        if feedback.outcome == "failure":
            # Never a block for the day: the next visit judges the icon
            # (grey = done, bright = press) (Leo 2026-10-20).  The toast
            # speaks of this map (nothing around to take), not of the day's
            # uses: on a count read full the map is not taken as done
            # either, and the next map's 吸收 decides (Leo 2026-10-28).
            self.progress.mark_action_void(
                card_id,
                map_role,
                action.name,
                feedback.text or "失败反馈与图标状态冲突",
            )
            if full_read:
                return SkillExecutionResult(
                    False,
                    False,
                    f"{action.name}次数读到 {before[0]}/{before[1]}，按了之后游戏显示"
                    f"「{feedback.keyword or feedback.text or '-'}」：这张图先不记成做过，"
                    "也不算今天用完，接着跑下一张图",
                )
            return SkillExecutionResult(
                False,
                False,
                f"{action.name}执行反馈明确失败：{feedback.text or '-'}",
            )

        feedback_success = feedback.outcome == "success"
        if action.name == "吸收" and feedback.outcome is None and feedback.text:
            # A meaningful positive-token overlap is still required when the
            # engine does not set ``outcome=success``.  The exact
            # ``吸收周围的拾取物`` token normally sets ``outcome=success``.
            overlap = self._feedback_character_ratio(
                feedback.text,
                ACTION_SUCCESS_FEEDBACK["吸收"][0],
            )
            feedback_success = overlap >= 0.50
            if feedback_success:
                self._status("吸收成功反馈待标定", feedback.text)
        # The count rising by exactly one on a trusted frame, with the icon
        # greyed, proves the action even when its toast was hidden behind
        # the previous one (live 2026-09-28: 吸收 3/21->4/21 while the toast
        # area still showed 探查's "在240秒内确认隐藏物品的位置").
        count_proves = (
            before is not None
            and after is not None
            and after[1] == before[1]
            and after[0] == before[0] + 1
            and (post_window_stable or exact_single_increment)
        )
        # Its own count up by exactly one is the game taking the press, even
        # on one read with another skill's toast still showing and the icon
        # not read (live 4K 2026-11-09: 吸收 6->7 and 9->10 under 探查's
        # toast came out "unknown").  While the icon still reads bright one
        # read is not enough (a press that did not take stays bright).
        # The count is this action's own, so a stable exact +1 is the game
        # taking the press whatever the icon reads: on bright ground (towns in
        # snow or stone, live 2K 2026-09-29) the greyed icon fails its
        # template, 压制 stays bright (记忆裂缝, live 2K), and on sand the grey
        # 吸收 read as bright with its toast hidden behind 探查's (player
        # 2026-10-12, Q_sp5 主城区 12/21->13/21 stopped the run as
        # 「执行证据不一致」).
        # The game decides (Leo 2026-10-15: 「要以遊戲為主」): the icon
        # turning from bright to grey on this press is the game taking it,
        # whatever the count read or the toast showed.  The count is then
        # checked on a later frame.  The fixed slot's stand-in for a
        # washed-out icon was never seen bright: on a count read full its
        # grey after the press may be the limit's grey, not this press.
        greyed_by_press = (
            icon_used
            and detection.state is ActionIconState.AVAILABLE
            and not (full_read and detection.reason == SLOT_REASON)
        )
        # The game's own success toast after pressing a bright icon that no
        # longer reads bright: the press took, even when the icon and the
        # count could not be read right then (Leo 2026-10-20 「為什麼還會有
        # 吸收执行证据不一致」: ch11 战斗区域1 吸收, toast 「吸收周围的拾取物」,
        # icon "absent" on the post-press look and grey on later frames).
        # The count is checked on a later frame as with any pending press.
        toast_took = (
            feedback.outcome == "success"
            and detection.state is ActionIconState.AVAILABLE
            and (
                post_detection.state in {ActionIconState.ABSENT, ActionIconState.UNKNOWN}
                # On snow a used icon can still read bright.
                or self._toast_is_enough(feedback)
            )
        )
        if toast_took:
            self._status(
                f"{action.name}状态",
                f"游戏提示成功（{feedback.text}），按后图标一时没认出，次数稍后再对",
            )
        # On a count read full no +1 can show, and 压制 stays bright after a
        # press that took: the game's own success toast for this skill is
        # its answer.
        toast_answered = full_read and feedback.outcome == "success"
        if toast_took or (
            icon_used and (feedback_success or count_proves or impossible_read)
        ) or greyed_by_press or (
            count_proves
            and (post_window_stable or post_detection.state is not ActionIconState.AVAILABLE)
        ) or toast_answered:
            # A valid absolute snapshot is settled immediately; any
            # dim/bare/invalid post OCR remains a durable pending action.
            trusted_post = post_window_stable or exact_single_increment
            if (
                before is not None
                and after is not None
                and after[1] == before[1]
                and after[0] >= before[0] + 1
                and trusted_post
            ):
                self.progress.mark_action_local_done(
                    card_id,
                    map_role,
                    action.name,
                    pending=False,
                    observed=after,
                )
                pending = False
            else:
                self.progress.mark_action_local_done(
                    card_id,
                    map_role,
                    action.name,
                    pending=True,
                    observed=after,
                )
                pending = True
            # The game took a press: earlier refusals on a full count were
            # not the day's limit (a misread count).
            self._forget_full_refusals(action)
            # Used up for the day only when this press is seen taking the
            # last use: the count moved exactly +1 onto its limit.  Any other
            # full read is left to the next map's icon and press.
            return SkillExecutionResult(
                True,
                exact_single_increment and after[0] >= after[1],
                "次数待后续明亮帧对账" if pending else "",
                (action.name,) if pending else (),
            )

        if full_read:
            # The game answered nothing at all on a count read full: still
            # steadily bright, no toast, the count as before (压制 stays
            # bright after a press that took, so only its count can say).
            # Pressed once more first (Leo 2026-10-13 「按東西沒反應一定要補按
            # 吧」); the second silence is the day's uses gone.  Anything else
            # (the icon unreadable, a count that moved) is not proof either
            # way: the map is reported and the route goes on.
            unanswered = (
                post_detection.state is ActionIconState.AVAILABLE
                and post_detection.stable
                and feedback.outcome is None
                and not feedback_success
                and (
                    tuple(raw_after) == tuple(before)
                    if raw_after is not None
                    else action.name != SUPPRESS_ACTION.name
                )
            )
            if unanswered:
                return SkillExecutionResult(
                    False,
                    True,
                    self._used_up_message(action, before, feedback),
                    press_again=self._note_missed_press(action, True),
                )
            unproven = self._unproven_press_message(
                action, before, raw_after, feedback, detection, post_detection
            )
            refused_here = (
                action.name in getattr(self, "_steady_full_reads", ())
                and post_window_stable
                and raw_after is not None
                and tuple(raw_after) == tuple(before)
                and feedback.outcome != "success"
                and not feedback_success
            )
            if refused_here:
                # The count can never pass its limit, so this press used
                # nothing: its record is let go (it was counted on top of the
                # full count, 「吸收 24/20」 on 2026-12-15).
                self.progress.mark_action_void(
                    card_id, map_role, action.name, "次数已满，按了游戏没有接受"
                )
                refusals = self._note_full_refusal(action, before, card_id, map_role)
                if refusals >= FULL_REFUSAL_MAPS:
                    return SkillExecutionResult(
                        False,
                        True,
                        self._used_up_on_maps_message(action, before, unproven),
                    )
            return SkillExecutionResult(
                False,
                False,
                unproven
                + "；次数读到满也不算今天用完，这张图先不记成做过，接着跑下一张图",
            )
        if before is None:
            # No count to compare: still bright with no toast is a dropped
            # press for the skills that grey once taken.  压制 stays bright
            # after a press that took, and a second press costs a use.
            missed = (
                post_detection.state is ActionIconState.AVAILABLE
                and feedback.outcome is None
                and not feedback_success
                and action.name != SUPPRESS_ACTION.name
            )
        else:
            # Pressed again only when every sign says the game never got the
            # press: icon still bright, no toast, and the count read steadily
            # at exactly its value before.  压制 stays bright after a press
            # that took (Leo 2026-10-07), so its count decides; before the
            # next press the count is read once more (_resume_by_count).
            # 召集 is pressed again even when its count did not read
            # steadily: it greys out once it takes, so still bright means the
            # game dropped it (a slow PC, right after 吸收; two players
            # 2026-10-09).  压制 stays bright either way, so its count decides.
            missed = (
                post_detection.state is ActionIconState.AVAILABLE
                and feedback.outcome is None
                and not feedback_success
                and (
                    (post_window_stable and after is not None and tuple(after) == tuple(before))
                    or (
                        action.name == SUMMON_ACTION.name
                        and (after is None or tuple(after) == tuple(before))
                    )
                )
            )
        # Not proven either way: this map is reported and the route goes on;
        # a count read here never ends the day.
        return SkillExecutionResult(
            False,
            False,
            self._unproven_press_message(
                action, before, after, feedback, detection, post_detection
            ),
            press_again=self._note_missed_press(action, missed),
        )

    def _used_up_message(self, action: SkillAction, count, feedback) -> str:
        """The day's uses gone: a count read full and a press the game did
        not answer at all."""
        self._diagnose(
            f"{action.name}次数用完：count={count[0]}/{count[1]}, "
            f"feedback={feedback.outcome or 'unknown'}, text={feedback.text or '-'}"
        )
        return (
            f"{action.name}次数是 {count[0]}/{count[1]}，按了之后游戏没有接受："
            f"今天的{action.name}次数用完了，剩下的地图明天再跑"
        )

    def _note_full_refusal(
        self, action: SkillAction, count, card_id: str, map_role: CollectionMapRole
    ) -> int:
        """How many map visits in this run the game refused ``action`` on the
        same full count (steady before and after the press, no success toast,
        no +1).  Each visit counts once; a press the game takes clears them
        (_forget_full_refusals).

        Player 2026-12-15 (v0.5.47, 第13章 雪地): 吸收 read 20/20 steadily on
        every map and the game took none of the presses, but on snow the grey
        icon reads bright now and then, so no single map could prove the day
        used up (E1 needs a steady grey icon, E2 a steady bright one).  The
        run went on over 第12、13章 (第13章 twice) and into 第14章.  The same
        refusal on two map visits is the game saying it, not a misread
        (Leo 2026-10-28 「除非你確定跑圖次數已經確實滿了」)."""
        refusals = getattr(self, "_full_refusals", None)
        if refusals is None:
            refusals = self._full_refusals = {}
        visit = getattr(self, "_skill_visit_no", 0)
        seen = refusals.get(action.name)
        if seen and seen[0][0] != tuple(count):
            seen = []  # another count: start again
        seen = list(seen or [])
        if not any(entry[1] == visit for entry in seen):
            seen.append((tuple(count), visit, f"{card_id}/{map_role.value}"))
        refusals[action.name] = seen
        self._diagnose(
            f"{action.name}满次数未被接受：count={count[0]}/{count[1]}, "
            f"本次运行第{len(seen)}张图（{', '.join(entry[2] for entry in seen)}）"
        )
        return len(seen)

    def _forget_full_refusals(self, action: SkillAction) -> None:
        refusals = getattr(self, "_full_refusals", None)
        if refusals:
            refusals.pop(action.name, None)

    def _used_up_on_maps_message(self, action: SkillAction, count, unproven: str) -> str:
        return (
            f"{action.name}今日已用完（次数一直是 {count[0]}/{count[1]}，"
            f"{FULL_REFUSAL_MAPS}张图按了游戏都没有接受；这一张：{unproven}），"
            "剩下的地图明天再跑"
        )

    def _known_limit(self, action_name: str) -> int | None:
        """Today's limit as the HUD showed it, else the usual one."""
        seen = (getattr(self, "_seen_limits", None) or {}).get(action_name)
        if seen:
            return seen
        try:
            return self.progress.limit_of(action_name)
        except Exception:
            return SKILL_DAILY_LIMITS.get(action_name)

    def _note_missed_press(self, action: SkillAction, missed: bool) -> bool:
        if missed:
            self._missed_presses = getattr(self, "_missed_presses", set()) | {action.name}
        return bool(missed)

    def _report_icon_detection(
        self,
        action: SkillAction,
        detection: ActionIconDetection,
    ) -> None:
        match = detection.match
        brightness = (
            "-" if detection.bright_core_ratio is None else f"{detection.bright_core_ratio:.3f}"
        )
        geometry = getattr(self.vision, "last_frame_geometry", None)
        frame_shape = getattr(self, "_last_skill_frame_shape", None)
        geometry_data = self._serialize_frame_geometry(geometry, frame_shape)
        candidates = detection.evidence_candidates
        if not candidates:
            evidence_by_name = getattr(self.vision, "last_candidate_evidence", {})
            try:
                candidates = tuple(evidence_by_name.get(action.template.name, ()))
            except AttributeError:
                candidates = ()
        candidate_data = tuple(
            self._serialize_candidate(candidate)
            for candidate in candidates[:8]
        )
        self._last_skill_geometry = geometry_data
        self._status(
            f"{action.name}图标",
            (
                f"{detection.state.value}; match={match.score:.3f}; "
                f"pixel={match.pixel_score:.3f}; zncc={match.zncc_score:.3f}; "
                f"gradient={match.gradient_zncc_score:.3f}; "
                f"edge={match.edge_score:.3f}; scale={match.scale:.3f}; "
                f"margin={detection.candidate_margin:.3f}; "
                f"stable={detection.stable}/{detection.sample_count}; "
                f"bright={brightness}; reason={detection.reason or '-'}"
            ),
        )
        self._last_skill_observations[action.name] = {
            "state": detection.state.value,
            "semantic_state": str(detection.semantic_state or ""),
            "stable": bool(detection.stable),
            "sample_count": int(max(1, detection.sample_count)),
            "match": round(float(match.score), 4),
            "pixel": round(float(match.pixel_score), 4),
            "zncc": round(float(match.zncc_score), 4),
            "gradient": round(float(match.gradient_zncc_score), 4),
            "edge": round(float(match.edge_score), 4),
            "scale": round(float(match.scale), 4),
            "position": [int(value) for value in match.position],
            "size": [int(value) for value in match.size],
            "center": [int(value) for value in match.center],
            "candidate_margin": round(float(detection.candidate_margin), 4),
            "geometry": geometry_data,
            "candidates": list(candidate_data),
            "bright": (
                None
                if detection.bright_core_ratio is None
                else round(float(detection.bright_core_ratio), 4)
            ),
            "reason": str(detection.reason or "")[:SKILL_FAILURE_TEXT_LIMIT],
        }

    @staticmethod
    def _finite_number(value, default: float = -1.0) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return default
        return number if number == number and abs(number) != float("inf") else default

    @classmethod
    def _serialize_frame_geometry(cls, geometry, frame_shape) -> dict[str, object]:
        if geometry is None:
            if frame_shape is None:
                return {}
            return {
                "frame_width": int(frame_shape[1]),
                "frame_height": int(frame_shape[0]),
            }
        return {
            "frame_width": int(geometry.frame_width),
            "frame_height": int(geometry.frame_height),
            "content": [
                int(geometry.content_left),
                int(geometry.content_top),
                int(geometry.content_width),
                int(geometry.content_height),
            ],
            "scale_x": round(cls._finite_number(geometry.scale_x), 4),
            "scale_y": round(cls._finite_number(geometry.scale_y), 4),
            "client_scale": round(cls._finite_number(geometry.client_scale), 4),
            "aspect_ratio": round(cls._finite_number(geometry.aspect_ratio), 4),
            "effective_aspect_ratio": round(
                cls._finite_number(geometry.effective_aspect_ratio),
                4,
            ),
            "accepted": bool(geometry.accepted),
            "rejection_reasons": [
                str(value)[:SKILL_FAILURE_TEXT_LIMIT]
                for value in tuple(geometry.rejection_reasons)[:8]
            ],
        }

    @classmethod
    def _serialize_candidate(cls, candidate) -> dict[str, object]:
        result = getattr(candidate, "result", candidate)
        return {
            "position": [int(value) for value in result.position],
            "size": [int(value) for value in result.size],
            "center": [int(value) for value in result.center],
            "scale": round(cls._finite_number(getattr(result, "scale", 1.0)), 4),
            "interpolation": str(getattr(candidate, "interpolation", ""))[:32],
            "m": round(cls._finite_number(result.score), 4),
            "p": round(cls._finite_number(result.pixel_score), 4),
            "z": round(cls._finite_number(result.zncc_score), 4),
            "gradient": round(cls._finite_number(result.gradient_zncc_score), 4),
            "edge": round(cls._finite_number(result.edge_score), 4),
            "rejection_reasons": [
                str(value)[:SKILL_FAILURE_TEXT_LIMIT]
                for value in tuple(getattr(candidate, "rejection_reasons", ()))[:8]
            ],
        }

    def _read_count(
        self,
        action: SkillAction,
        detection: ActionIconDetection | None = None,
    ) -> tuple[int, int] | None:
        """The skill's "used/limit" by the shared count rules
        (src/utils/ocr_count.py).  The calibrated fixed box is read again
        another way on a fresh frame (``ocr_count.LOOKS``: 3x, then 3x inside
        a border) until a read is a count; the box is never widened into the
        UI text beside it.  ``_last_count_read`` keeps what was read, for the
        skip reason."""
        name = f"{action.name}次数"
        roi = self._count_roi(action)

        def fixed_box(look: ocr_count.Look):
            return lambda: self._read_count_box(action, look)

        def beside_icon() -> str:
            frame = self.vision.capture()
            return self.vision.ocr_text(
                frame,
                name,
                relative_roi=self._action_text_relative_roi(detection, frame.shape),
                target_height=ocr_size.READ_HEIGHT,
            )

        if roi is not None:
            looks = [fixed_box(look) for look in ocr_count.LOOKS]
        elif detection is not None:
            looks = [beside_icon]
        else:
            looks = []
        result = ocr_count.read_count(
            looks,
            limit=self._known_limit(action.name),
            seen_limit=self._screen_limit(action.name),
        )
        self._last_count_read = result
        return result.value

    def _read_count_box(self, action: SkillAction, look: ocr_count.Look) -> str:
        """The skill's calibrated count box read one way, on a fresh frame."""
        return self.vision.ocr_text(
            self.vision.capture(),
            f"{action.name}次数",
            relative_roi=self._count_roi(action),
            target_height=ocr_size.READ_HEIGHT,
            ocr_scale=look.scale,
            **({"bordered": True} if look.bordered else {}),
        )

    def _read_count_again(self, action: SkillAction) -> tuple[int, int] | None:
        """The count box read once more, the last way (inside a border)."""
        return ocr_count.parse_count(
            self._read_count_box(action, ocr_count.LOOKS[-1]),
            limit=self._known_limit(action.name),
            seen_limit=self._screen_limit(action.name),
        )

    def _confirm_full_count(self, action: SkillAction, count) -> bool | None:
        """A full count read again another way before it may end the day:
        True when it reads the same, False when another count, None when
        nothing (or the skill has no fixed box).  One way's misread ("2/2"
        for 2/21, its last digit lost) is then not enough."""
        if self._count_roi(action) is None:
            return None
        again = self._read_count_again(action)
        self._status(
            f"{action.name}次数复核",
            f"{count[0]}/{count[1]} → "
            + (f"{again[0]}/{again[1]}" if again is not None else "没读出来"),
        )
        if again is None:
            return None
        return tuple(again) == tuple(count)

    def _screen_limit(self, action_name: str) -> int | None:
        """Today's limit as the HUD itself showed it (this run, else earlier
        today), never the code's usual one: a player's 召集 is 7."""
        seen = (getattr(self, "_seen_limits", None) or {}).get(action_name)
        if seen:
            return seen
        try:
            return self.progress.state.observed_limits.get(action_name) or None
        except AttributeError:
            return None

    def _count_failure_reason(self) -> str:
        """Why the count window gave nothing, in player words (Leo
        2026-10-24 「錯誤要寫原因」); it was 「次数 OCR 失败」."""
        samples = getattr(self, "_last_count_samples", ())
        if samples:
            seen = "、".join(f"{used}/{limit}" for used, limit in samples)
            return f"几次读到的不一样：{seen}"
        last = getattr(self, "_last_count_read", None)
        return last.why() if last is not None else "没读到数字"
