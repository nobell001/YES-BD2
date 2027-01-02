"""每周偷窃: each NPC on the list, every steal card that is not used yet.

Per cartridge: enter it, then per NPC: walk beside him, F, press each steal
card without a time on it, 偷窃 in the popup, check the gold banner, Esc.
Everything is decided from the screen (Leo: never hard-code game limits):
how many steal characters the player has and which are used this week are
read off the panel each time.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import hypot

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks import problem_report
from src.tasks.map_trade.models import ScreenState
from src.tasks.steal import map_walk, week_check, week_record
from src.tasks.steal import panel as screen
from src.tasks.steal.targets import (
    DOOR_STEP,
    ROUTE_NAV,
    ROUTE_SHOP,
    ROUTE_TOWN_CIRCLE,
    ROUTE_UNKNOWN,
    TARGETS,
    StealTarget,
    known_targets,
)
from src.utils import minimap_nav as nav
from src.utils.calibration import FHD_1080, reference_rect_to_relative_roi
from src.utils.frozen_screen import FrozenScreen, RunOver, watch_over_again
from src.utils.press_confirm import press_and_confirm, wait_for
from src.utils.stage_walk import WalkStep
from src.utils.stop_exc import reraise_if_stopping

LOG = "偷窃"
SHOP_NAV_ENTRY = "商店"
# ≡商店 trips for a shopkeeper before the area map's shop icon; the step out
# of his shop's area first when the game refused the second one.
SHOP_TRIPS = 2
SHOP_STEP_OUT = ("s", 1.0)
TALK_KEY = "F"
# Waits (s).  Each look is an OCR read, so the counts stay small.
PROMPT_WAIT = 6.0
PANEL_WAIT = 4.0
POPUP_WAIT = 3.0
RESULT_WAIT = 5.0
CLOSE_WAIT = 2.5
# After 偷窃 with no gold banner read: how long the card may take to show its time.
AFTER_STEAL_WAIT = 2.0
# Talk presses before giving up on the panel; card presses before giving up
# on one card (丝路商团商人's first talk is a story line that eats a press).
TALK_TRIES = 3
CARD_TRIES = 4
# More steal cards than a player can have: a loop guard only.
MAX_STEALS_PER_NPC = 12
# The panel's back arrow, top left (the second way to close it after Esc).
PANEL_BACK_POINT = (172, 50)
# One more short step the walk's last way when the walk ended next to him but
# his name did not show (the character stops a little short).
WALK_MORE_SECONDS = 0.5
# After each walk step: his name is looked for this long.
WALK_PROMPT_WAIT = 2.0
WALK_KEYS = frozenset("wasd")
# After walking into a door, before looking for the map behind it.
DOOR_SETTLE_SECONDS = 1.0
# ≡ trips and walks per ≡ target (第3章佣兵: passers-by stopped the first
# walk most times, live 2026-12-05).
NAV_TRIES = 3
# A name in the panel header after F (it shows a moment after the cards);
# none read by then: the place says it is him.
HEADER_WAIT = 2.5
# Esc presses (each after a look) to close what a key opened by mistake.
FIELD_BACK_ESC = 2
# After the teleport to the town circle, before the timed walk.  4K 桌面分身
# 2026-12-06 (ARRIVAL-TIMING.md): the walk to 渡船船夫 started 0.0-0.1 s after
# the field was confirmed, with the arrival's green light still up, and the
# first step went about half as far: the whole walk ended by the east hut
# (S1, C2, C1).  Started ~4 s after (no teleport) it reached him; the ≡ routes
# start 7-8 s after arriving and never missed.
CIRCLE_ARRIVAL_SETTLE = 3.0
# The minimap walk (map_walk): looks at one frame that may not place him
# (a loading frame, a passer-by over the minimap) before it counts as lost.
MINIMAP_LOOKS = 4
MINIMAP_LOOK_GAP = 0.4
# No minimap at all on those looks: after clearing what covers the HUD, this
# many more (about 3 s) before the recorded walk.
MINIMAP_ABSENT_LOOKS = 8
# Best scores under this on every look: no minimap to match (a real one,
# even beside the wrong place, scores 0.5 and more; 2K/4K 桌面分身 12-06/08).
MINIMAP_ABSENT_SCORE = 0.3
# His name is read only this close to his smiley (base px): each read is an
# OCR, the walk looks every pulse.
NAME_LOOK_RADIUS = 30.0
# A door: walk to this near it, then push into it until the screen goes to
# loading (no minimap); at most this many pushes.
DOOR_NEAR = 6.0
DOOR_PUSHES = 8
DOOR_PUSH_SECONDS = 0.4
# Walks per leg: the second one starts from wherever the first stopped.
LEG_TRIES = 2
# Looks for the first place behind a door: the minimap draws a moment after
# the loading screen (桌面分身 2026-12-06 round 1: out of 罗戴夫's shop four
# looks in 1.2 s placed him nowhere).
AFTER_DOOR_LOOKS = 8
# By a door: looks in a row placing him on neither map before giving up
# (walking on there would be blind).
DOOR_LOST_LOOKS = 4
DOOR_GIVE_UP = "门口认不出位置"


@dataclass
class NpcOutcome:
    target: StealTarget
    stolen: int = 0
    gold: int = 0
    done: bool = False  # every steal card on him shows its time
    why: str = ""  # why he was not finished
    had_free: bool = False  # a steal card without a time was read on him
    # Not walked to: two cartridges showed the week done (week_check.py).
    week_done_elsewhere: bool = False

    @property
    def ok(self) -> bool:
        return self.done and not self.why


@dataclass
class StealResult:
    success: bool
    message: str
    outcomes: list[NpcOutcome] = field(default_factory=list)
    skipped: bool = False


def _columns(panel: screen.Panel) -> tuple:
    """Each card's column and what it is (steal, 砍价, used, unread)."""
    return tuple(
        (round(card.x / 40), card.is_steal, card.is_bargain, card.used, card.unread) for card in panel.cards
    )


def _roi(rect):
    return reference_rect_to_relative_roi(rect, FHD_1080)


class StealRunner:
    def __init__(self, task, vision, navigator) -> None:
        self.task = task
        self.vision = vision
        self.nav = navigator
        self.week_check = week_check.WeekDoneCheck()

    # ------------------------------------------------------------- reads

    def boxes(self, rect, name: str, frame=None):
        frame = self.vision.capture() if frame is None else frame
        raw = self.vision.ocr_boxes(frame, name, relative_roi=_roi(rect))
        return screen.to_reference(raw, frame.shape)

    def look_panel(self, frame=None) -> screen.Panel:
        return screen.read_panel(self.boxes(screen.PANEL_RECT, "偷窃天赋卡", frame))

    def look_popup(self, frame=None) -> screen.Popup:
        return screen.read_popup(self.boxes(screen.POPUP_RECT, "偷窃弹窗", frame))

    def prompt(self, target: StealTarget, frame=None):
        return screen.prompt_names(self.boxes(screen.PROMPT_RECT, "偷窃NPC名字", frame), target.regex)

    def click(self, point, after_sleep: float = 0.0) -> None:
        x, y = point
        self.task.operate_click(x / screen.REF_W, y / screen.REF_H, after_sleep=after_sleep)  # 不用确认：每个调用处自己看结果

    def status(self, value: str) -> None:
        self.task.info_set("当前阶段", value)

    def wait(self, seconds: float, look):
        """``look()`` until it gives something truthy or ``seconds`` pass."""
        return wait_for(look, seconds, sleep=self.task.sleep, poll=0.4, clock=lambda: monotonic())

    # -------------------------------------------------------------- run

    def run(self) -> StealResult:
        """每周偷窃 on its own: every NPC, whatever the week record says (the
        game decides: a done NPC shows 「本周已经偷完」 in a few seconds)."""
        unknown = [target for target in TARGETS if target.route == ROUTE_UNKNOWN]
        outcomes = self._visit(known_targets())
        if unknown:
            names = "、".join(target.label for target in unknown)
            self.task.log_info(f"{LOG}：还没有走到这些 NPC 的路线，这次不去：{names}。")
        return self.summarize(outcomes)

    def catch_up(self) -> StealResult:
        """After the map run with 跑图时顺便偷窃: only the NPCs the game has not
        shown done this week (the cards the map run did not enter today)."""
        done = week_record.done_names()
        left = [target for target in known_targets() if target.name not in done]
        if not left:
            self.task.info_set("偷窃次数", "0")
            return StealResult(True, "本周名单上的 NPC 都偷完了", [], skipped=False)
        names = "、".join(target.label for target in left)
        self.task.log_info(f"{LOG}：跑图没顺路偷到的，现在去：{names}。")
        return self.summarize(self._visit(left, in_field=True))

    def steal_card(self, card_id: str) -> list[NpcOutcome]:
        """The map run just entered ``card_id``: its NPCs not done this week,
        from where the card put the character (Leo 2026-12-06 「跑圖結合偷竊」)."""
        done = week_record.done_names()
        outcomes = []
        for target in known_targets():
            if target.card_id != card_id or target.name in done:
                continue
            if self.week_check.decided:
                break  # the rest were written to the week record
            outcome = self.steal_and_record(target)
            outcomes.append(outcome)
            self.task.log_info(f"{LOG}：{self.describe(outcome)}。")
            if self.week_check.note(outcome):
                self._week_done_elsewhere(self._left_after(outcome.target))
                break
        return outcomes

    def _left_after(self, target: StealTarget) -> list[StealTarget]:
        """The known NPCs the week record does not have yet (``target`` aside)."""
        done = week_record.done_names()
        return [each for each in known_targets() if each.name not in done and each is not target]

    def _week_done_elsewhere(self, rest) -> list[NpcOutcome]:
        """Two cartridges' NPCs showed this week done: the rest are not walked to."""
        rest = list(rest)
        evidence = self.week_check.evidence()
        # Leo 2026-12-16 「你要講清楚:已抽查兩位npc已偷竊過，判定本週已偷竊完，所以跳過」
        names = "、".join(target.label for target in rest)
        self.task.log_info(
            f"{LOG}：{week_check.skip_note(evidence, len(rest))}"
            + (f"：{names}。" if rest else "。")
        )
        week_record.mark_done_many(target.name for target in rest)
        return [NpcOutcome(target, done=True, week_done_elsewhere=True) for target in rest]

    def _visit(self, targets, *, in_field: bool = False) -> list[NpcOutcome]:
        """Cartridge by cartridge in list order; after an NPC whose week was
        already done, the last one of another cartridge next (week_check.py).

        ``in_field``: the map run ended in a cartridge just before.  A run of
        its own starts by 主页 as ever (Leo 2026-12-22: 「可能會有人單獨跑」)."""
        order = list(targets)
        outcomes: list[NpcOutcome] = []
        current = None
        stuck_cards: set[str] = set()
        while order:
            order = week_check.next_probe(order, self.week_check)
            target = order.pop(0)
            try:
                if target.card_id != current:
                    number = target.card_number
                    self.status(f"进入第{number}章")
                    if in_field or current is not None:
                        self._open_card_page_in_field()
                    entered = self.nav.select_card(target.card_id)
                    if not entered.success:
                        why = f"进不去第{number}章（{entered.message}）"
                        self.task.log_warning(f"{LOG}：{why}。")
                        group = [target, *(each for each in order if each.card_id == target.card_id)]
                        order = [each for each in order if each.card_id != target.card_id]
                        outcomes.extend(NpcOutcome(each, why=why) for each in group)
                        self._home()
                        current = None
                        continue
                    current = target.card_id
                outcome = self.steal_and_record(target)
            except RunOver:
                raise  # the whole run is over (its time, the connection)
            except FrozenScreen as exc:
                # One still screen (a load past 45 s, YES-BD2 #180) costs this
                # NPC, not the week's steal: 主页, the cartridge once more,
                # then the others.
                from src.tasks.BaseBD2Task import stuck_reason

                why = stuck_reason(self.task, exc)
                home = self._home_after_stuck(target, why)
                current, in_field = None, False
                if home and target.card_id not in stuck_cards:
                    stuck_cards.add(target.card_id)
                    order.insert(0, target)
                    continue
                outcomes.append(NpcOutcome(target, why=why))
                if not home:
                    outcomes.extend(NpcOutcome(each, why="前一个卡住后回不到主页，没去") for each in order)
                    break
                continue
            outcomes.append(outcome)
            self.task.log_info(f"{LOG}：{self.describe(outcome)}。")
            if self.week_check.note(outcome):
                outcomes.extend(self._week_done_elsewhere(order))
                break
        return outcomes

    def _home_after_stuck(self, target: StealTarget, why: str) -> bool:
        from src.tasks.recovery import recover_to_home

        watch_over_again(self.task)
        self.task.log_warning(f"{LOG}：{target.label}：{why}，回主页再继续。")
        return self._home() or bool(recover_to_home(self.task))

    def _home(self) -> bool:
        """The cartridge's own way home; a screen still on the way is "no"."""
        try:
            return bool(getattr(self.nav.return_home(), "success", False))
        except RunOver:
            raise
        except FrozenScreen as exc:
            from src.tasks.BaseBD2Task import stuck_reason

            self.task.log_warning(f"{LOG}：回主页时{stuck_reason(self.task, exc)}，改用通用退出。")
            watch_over_again(self.task)
            return False

    def _open_card_page_in_field(self) -> None:
        """Still in a cartridge: its own quick-switch button opens the card
        page, as the map run does.  select_card alone went 主页 -> recent
        card -> loading -> the same button, ~9 s per chapter (2K daily
        2026-12-21).  Anywhere else, or when the page does not open, nothing
        is lost: select_card then goes by 主页 as before."""
        try:
            if self.nav.classify() != ScreenState.SANDBOX:
                return
            opened = self.nav.open_story_quick_switcher_from_sandbox(
                sandbox_already_confirmed=True
            )
        except RunOver:
            raise
        except Exception as exc:
            reraise_if_stopping()
            watch_over_again(self.task)
            self.task.log_info(f"{LOG}：在卡带里直接换章出错（{exc}），改从主页进。")
            return
        if not opened.success:
            self.task.log_info(f"{LOG}：在卡带里没打开卡带选择页（{opened.message}），改从主页进。")

    def steal_and_record(self, target: StealTarget) -> NpcOutcome:
        outcome = self.steal_from(target)
        if outcome.done:
            week_record.mark_done(target.name)
        return outcome

    def steal_from(self, target: StealTarget) -> NpcOutcome:
        outcome = NpcOutcome(target)
        self._absent_frame = None
        self._reach_unconfirmed = False
        problem_report.forget_skip_frames(f"{target.label}：")
        self.status(f"走到{target.label}旁")
        if not self.reach(target):
            outcome.why = getattr(self, "_reach_why", "") or "没走到他旁边"
            self._keep_failure_frame(target, outcome.why)
            return outcome
        self.status(f"和{target.label}说话")
        if not self.open_panel(target):
            outcome.why = (
                f"没站到{target.name}旁边（读不到他的名字，按 F 也没打开天赋技能）"
                if getattr(self, "_reach_unconfirmed", False)
                else "按 F 后没出现天赋技能"
            )
            self._keep_failure_frame(target, outcome.why)
            self.close_panel()
            return outcome
        try:
            self.steal_all(target, outcome)
            if outcome.why:
                problem_report.keep_skip_frame(f"{target.label}：{outcome.why}", own=True)
        finally:
            if not self.close_panel():
                self.task.log_info(f"{LOG}：{target.label}的天赋技能关不掉，交给下一步回主页。")
        return outcome

    def _keep_failure_frame(self, target: StealTarget, why: str = "没偷到") -> None:
        """The screen of an NPC that was not stolen goes with the problem
        report (the run goes on, and its end screen is another place): the
        frame where the minimap was missing when that happened, else now.
        Player v0.5.33 2026-12-08: 坠入爱河的青年's report showed only the
        screen after the fallback walk, not what had covered the minimap."""
        frame = getattr(self, "_absent_frame", None)
        try:
            if frame is None:
                frame = self.vision.capture()
            problem_report.note_skip(self.task, frame, note=f"{target.label}：{why}")
        except Exception as exc:  # 只是附图：存不下也不能停掉偷窃
            reraise_if_stopping()
            self.task.log_info(f"{LOG}：存{target.name}没偷到时的画面出错（{exc}）。")

    # ------------------------------------------------------------ reach

    def reach(self, target: StealTarget) -> bool:
        self._reach_why = ""
        ensure = getattr(self.nav, "ensure_small_minimap", None)
        if callable(ensure):
            ensure()
        if self.prompt(target) is not None:
            return True
        if target.route in (ROUTE_SHOP, ROUTE_NAV) and not self._out_of_hunting_ground(target):
            return False
        if target.route == ROUTE_SHOP:
            return self._reach_shop(target)
        if target.route == ROUTE_NAV:
            return self._reach_by_nav(target)
        if target.route == ROUTE_TOWN_CIRCLE:
            return self._reach_by_town_circle(target)
        self._reach_why = "还不知道怎么走到他旁边"
        return False

    def _out_of_hunting_ground(self, target: StealTarget) -> bool:
        """In a hunting ground the ≡ menu is its own bar (自动狩猎/离开): no
        商店 or 告示板 there.  桌面分身 2026-12-06 round 2: left in 第8章's
        角斗士竞技场, the card put him back there and 罗戴夫征税官 was missed.
        Its circle to the town first, as the map run does."""
        inside = getattr(self.nav, "_in_hunting_ground", None)
        if not callable(inside) or not inside():
            return True
        self.status(f"先离开狩猎场回第{target.card_number}章主城")
        self.task.log_info(f"{LOG}：人在狩猎场，先从狩猎场的魔法阵回主城再去{target.name}那里。")
        main = self.nav.prepare_collection_main_area(target.card_id, via_hunting_ground=True)
        if getattr(main, "success", main):
            return True
        self._reach_why = f"人在狩猎场，回主城没成功（{getattr(main, 'message', '')}）"
        return False

    def _reach_shop(self, target: StealTarget) -> bool:
        self._reach_unconfirmed = False
        entry = None
        for trip in range(SHOP_TRIPS):
            if trip:
                # Not by him after the trip (2K 桌面分身 2026-12-09: a step
                # off 布伦's arrival spot, F opened nothing three times and the
                # NPC was missed; one more ≡商店 got him).  Refused because he
                # already stands in the shop's area: a step out first, as
                # 跑商 does for 洛兹.
                refused = getattr(self.nav, "_nav_refused", False)
                self.task.log_info(
                    f"{LOG}：≡商店后没站到{target.name}旁"
                    + ("（游戏说已在那里），先走开一步" if refused else "")
                    + "，再按≡商店一次。"
                )
                if refused and not self._hold(SHOP_STEP_OUT[0], SHOP_STEP_OUT[1]):
                    break
            entry = self.nav._travel_via_nav_menu(SHOP_NAV_ENTRY)
            if entry is not None and self.wait(PROMPT_WAIT, lambda: self.prompt(target)) is not None:
                return True
            if entry is not None and target.walk and self._walk_to(target):
                return True
            if entry is not None and not target.walk:
                # Beside the shopkeeper but his name unread (another name over
                # it, a passer-by): F and his panel's header decide, before any
                # area map (桌面分身 2026-12-07 cb6ebbd: 布伦商店主人 ×2 and
                # 丝路商团商人 ×1 opened the area map for a shop icon he already
                # stood in, then F worked; ~15 s more each; Leo 「不要一直頻繁打開
                # 大地圖」).
                if self._talk_confirms(target):  # 它自己写日志「走到了但没读到…按 F 看看」
                    return True
            if entry is None or target.walk:
                break
        # Second way (Leo 「每個辨識都要有備案」): the area map's shop icon, as 跑商.
        self.task.log_info(f"{LOG}：≡商店后没看到{target.name}的名字，改点地图上的商店图标。")
        walk = getattr(self.nav, "_walk_via_area_map", None)
        if callable(walk) and walk() and self.wait(PROMPT_WAIT, lambda: self.prompt(target)) is not None:
            return True
        if entry is not None and self._in_field():
            # Beside him but his name unread (another player's name over it):
            # F decides (跑商 does the same).
            self.task.log_info(f"{LOG}：到了商店但没读到{target.name}的名字，直接按 F 试试。")
            self._reach_unconfirmed = True
            return True
        why = getattr(self.nav, "_nav_failure", "") or "≡菜单和地图商店图标都没走到"
        self._reach_why = f"没走到{target.name}旁（{why}）"
        return False

    def _reach_by_nav(self, target: StealTarget) -> bool:
        """≡ → the entry that takes him near, then the walk."""
        wanted = "、".join(target.nav_entries)
        for attempt in range(NAV_TRIES):
            entry = self.nav._travel_via_nav_menu(*target.nav_entries)
            if entry is None:
                why = getattr(self.nav, "_nav_failure", "") or f"≡菜单没去成{wanted}"
                self._reach_why = f"没走到{target.name}旁（{why}）"
                return False
            if self.wait(PROMPT_WAIT, lambda: self.prompt(target)) is not None:
                return True
            if self._walk_to(target):
                return True
            if attempt < NAV_TRIES - 1:
                # Something on the way stopped the walk (a passer-by, a
                # follower): the ≡ trip puts him back on the anchor.
                self.task.log_info(f"{LOG}：从{entry}走过去没看到{target.name}的名字，再从{entry}走一次。")
        self._reach_why = f"从≡{wanted}走过去没看到{target.name}的名字"
        return False

    def _reach_by_town_circle(self, target: StealTarget) -> bool:
        main = self.nav.prepare_collection_main_area(target.card_id, via_hunting_ground=True)
        if not main.success:
            # Once more from the start of this step (桌面分身 2026-12-07
            # 5f2f5cd: right after ≡狩猎场 the circle's hand was not seen in
            # 3.4 s, F there opened nothing and 好奇青年 was left to the
            # catch-up; the catch-up's own trip got him).
            self.task.log_info(f"{LOG}：没回到主城魔法阵（{main.message}），从≡狩猎场再回一次。")
            self._back_to_field("回主城魔法阵没成功")
            main = self.nav.prepare_collection_main_area(target.card_id, via_hunting_ground=True)
        if not main.success:
            self._reach_why = f"没回到主城魔法阵（{main.message}）"
            return False
        self.task.sleep(CIRCLE_ARRIVAL_SETTLE)  # 自己等：传送刚到就按键，第一步只走一半（见 CIRCLE_ARRIVAL_SETTLE）
        if self._walk_to(target):
            return True
        # Not on the circle after all: walk to it on the area map, walk again.
        self.task.log_info(f"{LOG}：从魔法阵走过去没看到{target.name}，先走到魔法阵再试。")
        walk = getattr(self.nav, "_walk_to_sandbox_teleport_interaction", None)
        if callable(walk):
            walked = walk()
            # That walk ends by pressing the circle's hand: its 「移动魔法阵」
            # page opens, and _walk_to closes it before the first step.
            if getattr(walked, "success", walked) and self._walk_to(target):
                return True
        self._reach_why = f"在魔法阵旁没看到{target.name}的名字"
        return False

    def _hold(self, keys: str, seconds: float) -> bool:
        keys = keys.lower()
        if len(keys) == 1:
            return bool(self.task.hold_key(keys, seconds, after_sleep=0.4))
        hold_keys = getattr(self.task, "hold_keys", None)
        if callable(hold_keys):
            return bool(hold_keys([WalkStep(key, seconds) for key in keys], after_sleep=0.4))
        return all(self.task.hold_key(key, seconds / len(keys), after_sleep=0.1) for key in keys)

    def _walk_to(self, target: StealTarget) -> bool:
        """His ``walk`` from the anchor, looking for his name after each step.

        A ``(DOOR_STEP, s)`` step waits up to ``s`` for the map after a door
        (the step before walked into it).  When the walk ends without his
        name: F, and his panel's header decides (live 4K 2026-12-05: beside
        达雷普高利贷业主 his 「F <name>」 showed only facing him, the panel
        opened all the same).  Then one short step more the last way."""
        self._close_page_left_open(target)
        by_minimap = self._walk_by_minimap(target)
        if by_minimap is not None:
            return by_minimap
        if not target.walk:
            return False
        self.task.log_info(f"{LOG}：小地图没认出位置，按记下的走法走去{target.name}。")
        self.status(f"走到{target.label}旁")
        for keys, seconds in target.walk:
            if keys == DOOR_STEP:
                if not self._through_door(target, seconds):
                    return False
                continue
            if not set(keys.lower()) <= WALK_KEYS:
                raise ValueError(f"{target.label}的走法只能用 WASD：{keys}")
            if not self._hold(keys, seconds):
                self._reach_why = "游戏窗口不在最前面，没法走过去"
                return False
            if self.wait(WALK_PROMPT_WAIT, lambda: self.prompt(target)) is not None:
                return True
        if self._talk_confirms(target):
            return True
        last = next((keys for keys, _ in reversed(target.walk) if keys != DOOR_STEP), "")
        if not last or not self._hold(last, WALK_MORE_SECONDS):
            return False
        if self.wait(WALK_PROMPT_WAIT, lambda: self.prompt(target)) is not None:
            return True
        return self._talk_confirms(target)

    # ------------------------------------------------------- minimap walk

    def _walk_by_minimap(self, target: StealTarget) -> bool | None:
        """His legs (map_walk.LEGS), each by the minimap: True beside him,
        False when the walk failed on the way, None when it could not start
        (no legs for him, his maps missing, no look placed him): then the
        old timed walk is the fallback."""
        legs = map_walk.LEGS.get(target.name)
        if not legs:
            return None
        locators = self._leg_locators(target, legs)
        if locators is None:
            return None
        picked = self._pick_leg(target, legs, locators)
        if legs[0].steps_to_door and (picked is None or picked[0] == 0):
            # In the shop: its floor fills the minimap, the place found there
            # is not to be trusted (桌面分身 2026-12-06 round 3: 罗戴夫's shop
            # placed once, then nowhere).  The timed steps to its door, then
            # the street by the minimap.
            if not self._timed_to_first_door(target, legs):
                return False if picked is not None else None
            index, start = 1, None
        elif picked is None:
            return None
        else:
            index, start = picked
        for at in range(index, len(legs)):
            behind = (legs[at + 1], locators[at + 1]) if at + 1 < len(legs) else None
            self._door_arrival = None
            outcome = self._walk_leg(
                target, legs[at], locators[at], start=start if at == index else None, behind=behind
            )
            if outcome is not True:
                return outcome
            # Through a door: where the map behind it placed him, if it did.
            index, start = at + 1, self._door_arrival
        return True

    def _leg_locators(self, target: StealTarget, legs) -> list | None:
        locators = []
        for leg in legs:
            loaded = map_walk.load_map(leg.map_id)
            if loaded is None:
                self.task.log_warning(f"{LOG}：缺少底图 {leg.map_id}，{target.name}改用记下的走法。")
                return None
            locators.append(nav.MinimapLocator(loaded[0], map_walk.MAP_SCALES.get(leg.map_id)))
        return locators

    def _pick_leg(self, target: StealTarget, legs, locators):
        """Which of his maps he stands on, and where: (leg index, point).

        Each look tries every map of his way and keeps the best match (a
        wrong map can match well somewhere too: 桌面分身 2026-12-06 round 1,
        in 布伦's guild the street map gave 0.59-0.75 and the walk pushed him
        along the guild's wall), with the known arrival points
        (``Leg.start``) searched around as well.  None when no look placed
        him."""
        best_scores = [0.0] * len(legs)
        picked = self._pick_leg_looks(target, legs, locators, best_scores, MINIMAP_LOOKS)
        if picked is not None or max(best_scores) >= MINIMAP_ABSENT_SCORE:
            return picked if picked is not None else self._pick_leg_failed(target, legs, best_scores)
        # No minimap on any look (score 0.00): not a weak match but nothing
        # to match, no round frame or only the town circle by 丝路's stall
        # under a talk (2K 桌面分身 2026-12-08: rim 0.61, score 0).  Player
        # v0.5.33 1920x1080, 2026-12-08: 坠入爱河的青年 twice 「最像的分数
        # s05_1 0.00」, then the recorded walk from an unknown place ran into
        # the wall by 丝路's tent; the frame at the stop showed the minimap
        # and placed him (0.84).  What covered it is unknown (8 runs on the
        # clone never had it): clear what an F can leave over the HUD, give
        # the minimap a little longer, look again, and log what the frame was.
        self._log_minimap_absent(target)
        clear = getattr(self.nav, "_clear_over_hud", None)
        covered = clear(f"{LOG}：找{target.name}的小地图") if callable(clear) else None
        if covered:
            self.task.log_info(f"{LOG}：{target.name}：{covered}，小地图看不到。")
            return self._pick_leg_failed(target, legs, best_scores)
        picked = self._pick_leg_looks(target, legs, locators, best_scores, MINIMAP_ABSENT_LOOKS)
        if picked is not None:
            return picked
        if max(best_scores) < MINIMAP_ABSENT_SCORE:
            self._log_minimap_absent(target, again=True)
        return self._pick_leg_failed(target, legs, best_scores)

    def _pick_leg_failed(self, target: StealTarget, legs, best_scores):
        scores = "、".join(f"{leg.map_id} {score:.2f}" for leg, score in zip(legs, best_scores))
        self.task.log_info(f"{LOG}：{target.name}：小地图认不出位置（最像的分数 {scores}）。")
        return None

    def _log_minimap_absent(self, target: StealTarget, again: bool = False) -> None:
        """What the frame was when no minimap was found: its size, the HUD's
        key caps (a page or panel over the field hides both), so the next
        report says why."""
        frame = self.vision.capture()
        shape = getattr(frame, "shape", None)
        size = f"{shape[1]}×{shape[0]}" if shape is not None and len(shape) >= 2 else "没截到"
        caps = getattr(self.nav, "_field_keycap_count", None)
        count = caps(frame) if callable(caps) and shape is not None else None
        hud = "" if count is None else f"，地图按键提示看到 {count} 个"
        if not again:
            self._absent_frame = frame
        when = "再等了一下还是" if again else ""
        self.task.log_info(f"{LOG}：{target.name}：{when}画面上找不到小地图（画面 {size}{hud}）。")

    def _pick_leg_looks(self, target: StealTarget, legs, locators, best_scores, looks):
        for look in range(looks):
            frame = self.vision.capture()
            found = []
            for index, (leg, locator) in enumerate(zip(legs, locators)):
                fix = locator(frame, None)
                best_scores[index] = max(best_scores[index], locator.base.last_best)
                if fix is not None:
                    found.append((fix.score, -index, index, fix))
            # Around the arrival points too, even when a map matched: in a
            # corridor that looks alike all along, the right map has no clear
            # best place while a wrong one can (round 1 above).
            for index, (leg, locator) in enumerate(zip(legs, locators)):
                if leg.start is None:
                    continue
                kept = locator.last
                locator.last = None
                fix = locator(frame, leg.start)
                best_scores[index] = max(best_scores[index], locator.base.last_best)
                if (
                    fix is not None
                    and fix.score >= nav.LOCATE_MIN_SCORE
                    and hypot(fix.x - leg.start[0], fix.y - leg.start[1]) <= nav.TRACK_RADIUS
                ):
                    found.append((fix.score, -index, index, fix))
                else:
                    locator.last = kept
            if found:
                _score, _neg, index, fix = max(found, key=lambda item: item[:3])
                for other, locator in enumerate(locators):
                    locator.last = fix if other == index else None
                if len(legs) > 1 or legs[index].start is not None:
                    self.task.log_info(
                        f"{LOG}：{target.name}：认出在 {legs[index].map_id}（分数 {fix.score:.2f}）。"
                    )
                return index, fix.point
            if look < looks - 1:
                self.task.sleep(MINIMAP_LOOK_GAP)  # 自己等：读图/路人挡住小地图，下一帧再看
        return None

    def _timed_to_first_door(self, target: StealTarget, legs) -> bool:
        """His first map a door leg the minimap could not place him on (a
        shop's floor fills the whole minimap: 罗戴夫's 赃物商店, 桌面分身
        2026-12-06): the timed steps up to his door from where the ≡ trip
        put him, then through it.  False when that does not apply or fails."""
        if len(legs) < 2 or not legs[0].steps_to_door or not target.walk:
            return False
        if not any(keys == DOOR_STEP for keys, _ in target.walk):
            return False
        self.task.log_info(
            f"{LOG}：在 {legs[0].map_id} 商店里不按小地图走（店里地板占满小地图，位置不可靠），"
            "按记下的走法走到门口，出门后再看小地图。"
        )
        self.status(f"走到{target.label}那边的门口")
        for keys, seconds in target.walk:
            if keys == DOOR_STEP:
                return self._through_door(target, seconds)
            if not set(keys.lower()) <= WALK_KEYS:
                raise ValueError(f"{target.label}的走法只能用 WASD：{keys}")
            if not self._hold(keys, seconds):
                self._reach_why = "游戏窗口不在最前面，没法走过去"
                return False
        return False

    def _minimap_locate(self, locator: nav.MinimapLocator, looks: int = MINIMAP_LOOKS):
        """``locate(map_name, near)`` for walk_route: a few frames before None."""

        def locate(_name, near):
            for look in range(looks):
                fix = locator(self.vision.capture(), near)
                if fix is not None:
                    return fix.point
                if look < looks - 1:
                    self.task.sleep(MINIMAP_LOOK_GAP)  # 自己等：读图/路人挡住小地图，下一帧再看
            return None

        return locate

    def _hold_steps(self, steps) -> bool:
        if not steps:
            return True
        hold_keys = getattr(self.task, "hold_keys", None)
        if callable(hold_keys):
            return bool(hold_keys([WalkStep(key, seconds) for key, seconds in steps], after_sleep=0.05))
        return all(self.task.hold_key(key, seconds, after_sleep=0.05) for key, seconds in steps)

    def _leg_start(self, leg: map_walk.Leg, locator: nav.MinimapLocator):
        """Where he stands on a map he has just come into (behind a door):
        the minimap needs a moment after the loading screen, so more looks."""
        for look in range(AFTER_DOOR_LOOKS):
            point = self._placed_on(leg, locator, self.vision.capture())
            if point is not None:
                return point
            if look < AFTER_DOOR_LOOKS - 1:
                self.task.sleep(MINIMAP_LOOK_GAP)  # 自己等：读图后小地图过一下才画出来
        return None

    def _placed_on(self, leg: map_walk.Leg, locator: nav.MinimapLocator, frame, anywhere: bool = True):
        """His place on ``leg``'s map in ``frame`` when sure, else None:
        around the known arrival point first (a sure score still needed,
        not the tracking one: a wrong map scores 0.5 somewhere near any
        point), then the whole map unless ``anywhere`` is False."""
        fix = self._fix_on(leg, locator, frame, anywhere)
        return fix.point if fix is not None else None

    def _fix_on(self, leg: map_walk.Leg, locator: nav.MinimapLocator, frame, anywhere: bool = True):
        if leg.start is not None:
            locator.last = None
            fix = locator(frame, leg.start)
            if (
                fix is not None
                and fix.score >= nav.LOCATE_MIN_SCORE
                and hypot(fix.x - leg.start[0], fix.y - leg.start[1]) <= nav.TRACK_RADIUS
            ):
                return fix
            if not anywhere:
                locator.last = None
                return None
        locator.last = None
        return locator(frame, None)

    def _behind_door(self, leg, locator, behind, frame):
        """His place behind the door in ``frame`` when that map is sure and
        this map is not surer.  Only around the known arrival point: the
        whole guild map placed him at its far end while he still stood on
        the street (桌面分身 2026-12-06 @29bf70f, 4 of 4 佣兵 walks)."""
        behind_leg, behind_locator = behind
        fix = self._fix_on(behind_leg, behind_locator, frame, anywhere=behind_leg.start is None)
        if fix is None:
            return None
        near = locator.last.point if locator.last is not None else None
        kept_last, kept_misses = locator.last, locator.misses
        here = locator(frame, near)
        if here is not None and here.score >= fix.score:
            return None
        locator.last, locator.misses = kept_last, kept_misses
        return fix.point

    def _walk_leg(self, target: StealTarget, leg: map_walk.Leg, locator: nav.MinimapLocator, start, behind=None):
        """One map of his way from ``start`` (None: look first).  True there
        (beside him, or through the door), False when the walk failed.
        ``behind``: (leg, locator) of the map behind this leg's door."""
        locate = self._minimap_locate(locator)
        goal_x, goal_y = leg.goal
        what = "门口" if leg.door else f"{target.name}旁"
        for attempt in range(LEG_TRIES):
            if start is None:
                start = self._leg_start(leg, locator) if attempt == 0 else locate(leg.map_id, None)
            if start is None:
                self._reach_why = (
                    f"去{target.name}那里时小地图认不出位置（{leg.map_id}，最像的分数 {locator.base.last_best:.2f}）"
                )
                self.task.log_info(f"{LOG}：{self._reach_why}。")
                return False
            path = map_walk.plan_leg(leg, start)
            if not path:
                self._reach_why = f"在 {leg.map_id} 从 ({start[0]:.0f},{start[1]:.0f}) 找不到路去{what}"
                self.task.log_info(f"{LOG}：{self._reach_why}。")
                return False
            self.status(f"看小地图走去{target.label}{'的门口' if leg.door else '旁'}")
            self.task.log_info(
                f"{LOG}：{leg.map_id} 从 ({start[0]:.0f},{start[1]:.0f}) 走去{what} ({goal_x:.0f},{goal_y:.0f})，"
                f"转弯点 {len(path) - 1} 个，比例 {locator.scale:.2f}。"
            )
            if leg.door:
                if self._walk_into_door(target, leg, path, locate, locator, behind):
                    return True
                if self._reach_why.startswith(DOOR_GIVE_UP):
                    return False
            else:
                result = nav.walk_route(
                    [nav.Waypoint(x, y) for x, y in path],
                    locate,
                    self._hold_steps,
                    lambda: self._near_and_named(target, locator, leg.goal),
                    leg.map_id,
                )
                self.task.log_info(
                    f"{LOG}：{target.name}：{result.reason}（走了 {result.pulses} 段，看了 {len(result.looks)} 次）。"
                )
                if result.arrived or self._talk_confirms(target, locator):
                    return True
                self._reach_why = f"看小地图走去{target.name}旁：{result.reason}"
            start = None
            if attempt < LEG_TRIES - 1:
                self.task.log_info(f"{LOG}：从停下的地方重新看位置再走一次（{what}）。")
        return False

    def _near_and_named(self, target: StealTarget, locator: nav.MinimapLocator, goal) -> bool:
        last = locator.last
        if last is not None and ((last.x - goal[0]) ** 2 + (last.y - goal[1]) ** 2) ** 0.5 > NAME_LOOK_RADIUS:
            return False
        return self.prompt(target) is not None

    def _walk_into_door(self, target, leg, path, locate, locator, behind) -> bool:
        """To the door, then into it: True once the map behind it places him
        (``self._door_arrival``), or the loading screen came and went.

        Through is decided by the map behind the door, never by this map
        going blind (桌面分身 2026-12-06 round 3: inside 布伦's guild the
        street map placed him nowhere, the old pushes went on from his last
        street place, «走到门口但没进门»; in 罗戴夫's shop the minimap was
        lost, taken for the loading screen, and he was still in the shop)."""
        door = leg.goal
        route = [nav.Waypoint(x, y) for x, y in path[:-1]] + [nav.Waypoint(door[0], door[1], radius=DOOR_NEAR)]
        result = nav.walk_route(
            route, locate, self._hold_steps, lambda: self._door_passed(leg, locator, behind), leg.map_id
        )
        if result.arrived and self._door_arrival is not None:
            return True
        lost = 0
        for _push in range(DOOR_PUSHES):
            frame = self.vision.capture()
            if behind is not None:
                point = self._behind_door(leg, locator, behind, frame)
                if point is not None:
                    self._door_arrival = point
                    self.task.log_info(f"{LOG}：进门了，在 {behind[0].map_id} ({point[0]:.0f},{point[1]:.0f})。")
                    return True
            if nav.find_minimap(frame) is None:
                # The loading screen: the map behind the door checks after it.
                return self._through_door(target, 15.0)
            near = locator.last.point if locator.last is not None else None
            fix = locator(frame, near)
            if fix is None:
                lost += 1
                if lost >= DOOR_LOST_LOOKS:
                    break
                self.task.sleep(MINIMAP_LOOK_GAP)  # 自己等：路人挡住小地图，下一帧再看
                continue
            lost = 0
            dx, dy = door[0] - fix.x, door[1] - fix.y
            if abs(dx) + abs(dy) < 1.0 and len(path) > 1:
                dx, dy = door[0] - path[-2][0], door[1] - path[-2][1]
            if not self._hold_steps(nav.steps_toward(dx, dy, DOOR_PUSH_SECONDS)):
                self._reach_why = "游戏窗口不在最前面，没法走过去"
                return False
        where = f"走到 {leg.map_id} 的门口 ({door[0]:.0f},{door[1]:.0f}) 附近"
        if lost >= DOOR_LOST_LOOKS:
            self._reach_why = f"{DOOR_GIVE_UP}：{where}后两边的小地图都认不出位置"
        else:
            self._reach_why = f"{where}但没进门"
        self.task.log_info(f"{LOG}：{self._reach_why}。")
        return False

    def _door_passed(self, leg, locator, behind) -> bool:
        """On the way to the door: through it already?  Asked when this map
        just missed him or he is by the door (桌面分身 2026-12-06: in the
        guild already, the street map was looked at for 13.7 s more and the
        walk pushed him deeper in)."""
        if behind is None:
            return False
        last = locator.last
        by_door = last is not None and hypot(last.x - leg.goal[0], last.y - leg.goal[1]) <= DOOR_NEAR * 3
        if locator.misses == 0 and not by_door:
            return False
        point = self._behind_door(leg, locator, behind, self.vision.capture())
        if point is None:
            return False
        self._door_arrival = point
        self.task.log_info(f"{LOG}：进门了，在 {behind[0].map_id} ({point[0]:.0f},{point[1]:.0f})。")
        return True

    def _close_page_left_open(self, target: StealTarget) -> None:
        """A teleport page over the field takes every walk key: 4K 桌面分身
        2026-12-06, the retry after 「先走到魔法阵再试」 pressed the circle's
        hand, its 「移动魔法阵」 page opened and the whole walk went into the map
        (a/d even turned its area) while the character stood still."""
        close = getattr(self.nav, "_close_teleport_page_left_open", None)
        if callable(close) and close():
            self.task.log_info(f"{LOG}：走去{target.name}之前传送页还开着，先关掉再走。")

    def _through_door(self, target: StealTarget, seconds: float) -> bool:
        """After walking into a door: the loading screen, then the map."""
        self.status(f"进门去{target.label}那里")
        self.task.sleep(DOOR_SETTLE_SECONDS)  # 自己等：门的黑幕在走进去后约半秒才开始，下面等地图画面
        arrived = self.nav._wait_for_field_hud(
            timeout=seconds,
            interval=0.5,
            success_message="进门",
            failure_message=f"去{target.label}那里进门后没认出地图画面",
        )
        if getattr(arrived, "success", arrived):
            return True
        self._reach_why = f"去{target.label}那里进门后没认出地图画面（可能没走进门）"
        return False

    def _talk_confirms(self, target: StealTarget, locator: nav.MinimapLocator | None = None) -> bool:
        """F where the walk ended; True when a 天赋技能 panel opened.

        The place decides, not his name (Leo 2026-12-07 「只要位置有到 F可以
        按就好了吧」「還要認名子會增加失敗率」): the panel is taken as his
        unless its header clearly names another steal NPC.  Anything else F
        opened is closed and the walk goes on (「如果手 點下去不是想要的畫面
        就關掉 繼續」).

        F only on a field.  The HUD's key caps say so; after a minimap walk
        (``locator``) the minimap placing him on this map says so too
        (桌面分身 2026-12-07 eb3b486: beside 达雷普高利贷业主, 6 walks ended
        within 3 px of him, his name never showed, and F was never pressed:
        the key caps were not read, the minimap placed him every time)."""
        if not self._in_field():
            fix = locator(self.vision.capture()) if locator is not None else None
            if fix is None:
                self.task.log_info(
                    f"{LOG}：走到了但没读到{target.name}的名字；箱庭按键和小地图都没认出，不按 F。"
                )
                return False
            self.task.log_info(
                f"{LOG}：箱庭按键没认出，小地图认出在 ({fix.point[0]:.0f},{fix.point[1]:.0f})，还在箱庭里。"
            )
        self.task.log_info(f"{LOG}：走到{target.name}的位置了，按 F 看是不是他的天赋技能。")
        if not self.task.tap_key(TALK_KEY, after_sleep=0.3):
            return False
        if not self.wait(PANEL_WAIT, lambda: self.look_panel().shown):
            self._back_to_field(f"按 F 后没出现{target.name}的天赋技能")
            return False
        other = self._other_npc_on_header(target)
        if other is None:
            return True
        self.task.log_info(f"{LOG}：按 F 打开的是{other}的天赋技能，不是{target.name}，关掉继续。")
        if not self.close_panel():
            # The next ≡ press closes it once more before it gives up
            # (navigator_sandbox._npc_panel_over_hud); said here so the log
            # shows which panel was left over the map keys.
            self.task.log_info(f"{LOG}：{other}的天赋技能没关掉，下一步按≡前会再关一次。")
        return False

    def _other_npc_on_header(self, target: StealTarget) -> str | None:
        """Another steal NPC named on the open panel's header, else None
        (his own name, or none read in HEADER_WAIT: the place already said
        it is him)."""

        def named():
            boxes = self.boxes(screen.HEADER_RECT, "偷窃NPC抬头")
            if screen.prompt_names(boxes, target.regex) is not None:
                return target.name
            for other in known_targets():
                if other.name != target.name and screen.prompt_names(boxes, other.regex) is not None:
                    return other.name
            return None

        name = self.wait(HEADER_WAIT, named)
        return None if name in (None, target.name) else name

    def _back_to_field(self, why: str) -> bool:
        """After a key that opened nothing wanted: the field again.  Nothing
        changed (key caps or minimap still there): nothing to close.  Else
        Esc, with a look after each (two blind Esc on the field go to 主页),
        at most twice (Leo 「點下去不是想要的畫面 就關掉 繼續」)."""
        # A talk (对话) first: Esc does not close it and its scene keeps a
        # round shape where the minimap sits (第5章: the town circle by
        # 丝路商团商人's stall, rim 0.62-0.71), so the look below took it for
        # the field and pressed nothing (2K 桌面分身 2026-12-08 T4b: the next
        # ≡ then failed as in the player's 第5章 report).
        skip = getattr(self.nav, "_skip_talk_dialog", None)
        if callable(skip) and skip(f"{LOG}：{why}") == "stuck":
            return False
        for press in range(FIELD_BACK_ESC + 1):
            if self._field_back():
                return True
            if press == FIELD_BACK_ESC:
                break
            self.task.log_info(f"{LOG}：{why}，画面变了，按 Esc 关掉继续。")
            if not self.task.tap_escape(after_sleep=0.6):  # 不用确认：下一圈看回到箱庭没有
                return False
        self.task.log_info(f"{LOG}：{why}，按了 Esc 还没回到箱庭。")
        return False

    def _in_field(self) -> bool:
        shown = getattr(self.nav, "_field_keycaps_shown", None)
        return bool(shown()) if callable(shown) else False

    def _field_back(self) -> bool:
        """The field shows again: its key caps; else a minimap with no
        天赋技能 panel up.  The minimap alone is not enough: a panel left
        open hides it, but a talk's scene can pass for it (第5章's town
        circle by 丝路's stall) and the panel's own art could too (2K 桌面分身
        2026-12-08/09); the talk is skipped before this look."""
        if self._in_field():
            return True
        frame = self.vision.capture()
        if nav.find_minimap(frame) is None:  # 有备案：_back_to_field 按 Esc 后再看一次
            return False
        try:
            return not self.look_panel(frame).shown
        except Exception as exc:  # 读不了面板：照以前只看小地图
            reraise_if_stopping()
            self.task.log_info(f"{LOG}：看天赋技能面板时出错（{exc}），照小地图当作回到箱庭。")
            return True

    # ------------------------------------------------------------ panel

    def open_panel(self, target: StealTarget) -> bool:
        if self.look_panel().shown:
            return True
        for attempt in range(TALK_TRIES):
            if attempt == 1:
                # Second way: press his prompt instead of the key.
                box = self.prompt(target)
                if box is not None:
                    self.click((box.x, box.y), after_sleep=0.5)  # 不用确认：下面等天赋技能，没出来再按 F
                elif not self.task.tap_key(TALK_KEY, after_sleep=0.5):
                    return False
            elif not self.task.tap_key(TALK_KEY, after_sleep=0.5):
                return False
            if self.wait(PANEL_WAIT, lambda: self.look_panel().shown):
                return True
            self.task.log_info(f"{LOG}：和{target.name}说话后没看到天赋技能（第{attempt + 1}次）。")
        return False

    def close_panel(self) -> bool:
        """Esc, else the back arrow, else Esc again; True once the panel is
        gone.  Never two Esc in a row without a look between: two on the
        field go to 主页.

        Gone = no panel read AND the field's keys back (where that can be
        checked): player v0.5.29 2026-12-07, a look that read no panel let
        吹风的青年's panel stay open and ch5-8 all failed going home."""
        if self._panel_gone():
            return True
        for press in (
            lambda: self.task.tap_escape(after_sleep=0.6),  # 不用确认：下面看面板关了没，没关改按返回箭头
            lambda: self.click(PANEL_BACK_POINT, 0.6),  # 不用确认：下面看面板关了没
            lambda: self.task.tap_escape(after_sleep=0.6),  # 不用确认：下面看面板关了没
        ):
            press()  # 不用确认：下面看面板关了没
            if self.wait(CLOSE_WAIT, self._panel_gone):
                return True
        return False

    def _panel_gone(self) -> bool:
        if self.look_panel().shown:
            return False
        shown = getattr(self.nav, "_field_keycaps_shown", None)
        return bool(shown()) if callable(shown) else True

    # ------------------------------------------------------------ steal

    def steal_all(self, target: StealTarget, outcome: NpcOutcome) -> None:
        """Press steal cards until every one on him shows its time."""
        tries: dict[int, int] = {}
        not_steal: set[int] = set()  # unread cards whose popup was not a steal
        used: set[int] = set()  # the game said 「目前无法使用的技能」
        # 偷窃 pressed and the popup went, but neither the banner nor the
        # card's time was read yet: counted once the card shows its time
        # (player v0.5.29 2026-12-07 吹风的青年: 3 presses, 2 counted).
        unconfirmed: set[int] = set()

        def column(card: screen.Card) -> int:
            return round(card.x / 40)

        for _round in range(MAX_STEALS_PER_NPC + CARD_TRIES * 5):
            panel = self.look_panel()
            if not panel.shown:
                if not self.open_panel(target):
                    outcome.why = "天赋技能不见了，重开也没出现"
                    return
            panel = self.settled_panel()
            if not panel.cards:
                # Remedy: close and talk again (player v0.5.29 2026-12-07:
                # 吹风的青年 after his third steal read no card for ~5 s while
                # his three grey 「6天」 cards were there).
                self.task.log_info(f"{LOG}：{target.name}的天赋技能没读到卡，关掉重新说话再看一次。")
                if self.close_panel() and self.open_panel(target):
                    panel = self.settled_panel()
            if not panel.cards:
                outcome.why = "天赋技能出来了，但一张卡都没读到（画面太小或被挡住）"
                return
            if panel.usable:
                outcome.had_free = True
            for card in panel.cards:
                if card.used and column(card) in unconfirmed:
                    unconfirmed.discard(column(card))
                    outcome.stolen += 1
                    tries.pop(column(card), None)
            unread = [card for card in panel.unread if column(card) not in not_steal]
            if not panel.has_steal and not unread:
                outcome.why = "天赋技能里没有偷窃卡（没有会偷窃的角色，或这个 NPC 不能偷）"
                return
            left = [card for card in (*panel.usable, *unread) if column(card) not in used]
            waiting = [card for card in left if tries.get(column(card), 0) < CARD_TRIES]
            if not waiting:
                if left:
                    outcome.why = "有偷窃卡按了几次都没打开偷窃窗"
                else:
                    outcome.done = True
                return
            if outcome.stolen >= MAX_STEALS_PER_NPC:
                outcome.why = "偷的次数超过上限，先停下"
                return
            card = waiting[0]
            key = column(card)
            tries[key] = tries.get(key, 0) + 1
            result = self.steal_with(card)
            if result == "paid":
                outcome.why = "偷窃窗提到钻石或付费，没有按"
                return
            if result == "refused":
                # YES-BD2 #124: the 「结晶可能不够」 here was never seen; the
                # presses missed a popup still sliding in.  Say only what is known.
                outcome.why = "按了偷窃几次，偷窃窗都没有反应（当时的画面已存下）"
                return
            if result == "unconfirmed":
                unconfirmed.add(key)
            elif result == "other":
                not_steal.add(key)
            elif result == "used":
                used.add(key)
            elif isinstance(result, int):
                outcome.stolen += 1
                outcome.gold += result
                tries.pop(key, None)
        outcome.why = outcome.why or "偷窃次数没对上，先停下"

    def settled_panel(self) -> screen.Panel:
        """The panel once its card row stops changing.

        4K 桌面分身 1920x1080 2026-12-07 (diag steal-1080-1207/anim, 10 F
        presses at 50 ms): 「天赋技能」 shows 110-260 ms after F, the cards
        fade in from 290-460 ms and all read by 350-510 ms; every press had
        3-5 frames with the title and no card, and a half-faded 「偷窃」 read
        「愉窃」 4 times in 10.  A look in that gap took the row for 「no steal
        card」 (player 2026-12-07 魔塔见习魔法师, 渡船船夫).  So: cards read,
        and the same columns on two looks in a row."""
        previous = self.look_panel()

        def same_row():
            nonlocal previous
            seen = self.look_panel()
            settled = bool(seen.cards) and _columns(seen) == _columns(previous)
            previous = seen
            return seen if settled else None

        return self.wait(PANEL_WAIT, same_row) or previous

    def steal_with(self, card: screen.Card):
        """One card: its popup, 偷窃, the banner.

        Returns the gold (0 when the banner did not read but the card went
        grey), "unconfirmed" when 偷窃 closed the popup but neither the banner
        nor the card's time read, "used" when the game says the card is used, "none" when no
        popup came (a story line can take the press: 丝路商团商人's first
        talk), "other" when another popup came (closed with 取消), "paid", or
        "refused" when 偷窃 did nothing twice."""
        self.status("按偷窃卡")
        self.click(card.press_point, after_sleep=0.3)  # 不用确认：下面等偷窃窗，没出来这张卡再按（每张最多 CARD_TRIES 次）
        found: dict = {}

        def look():
            frame = self.vision.capture()
            popup = self.look_popup(frame)
            if popup.shown or popup.other:
                found["popup"] = popup
                return True
            if screen.unusable_toast(self.boxes(screen.TOAST_RECT, "偷窃提示", frame)):
                found["used"] = True
                return True
            return False

        self.wait(POPUP_WAIT, look)
        if found.get("used"):
            return "used"
        popup = found.get("popup")
        if popup is None:
            return "none"
        if popup.other:
            self.task.log_info(f"{LOG}：这张卡打开的不是偷窃窗（{popup.text[:30]}），按取消。")
            self.cancel_popup(popup)
            return "other"
        if popup.paid:
            self.cancel_popup(popup)
            return "paid"
        self.status("按偷窃")
        gained: dict = {}

        def press_steal():
            nonlocal popup
            popup = self._settled_popup(popup, cancel=False)
            if popup.shown and not popup.paid and popup.steal_button:
                self.click(popup.steal_button, after_sleep=0.2)  # 不用确认：press_and_confirm 下面看结果

        def still_free():
            nonlocal popup
            popup = self.look_popup()
            return popup.shown and not popup.paid

        def confirmed():
            if popup.paid or popup.other:
                return True
            gold = self._result_seen()
            if gold:
                gained["gold"] = gold
                return True
            return not still_free()

        pressed = press_and_confirm(
            "偷窃窗的偷窃",
            press_steal,
            confirmed,
            sleep=self.task.sleep,
            log=self.task.log_info,
            # Pressed again only while the popup is still up (a dropped press):
            # one that worked closes it.
            still_before=still_free,
            timeout=RESULT_WAIT,
            clock=lambda: monotonic(),
        )
        if popup.paid or popup.other:
            self.cancel_popup(popup)
            return "paid" if popup.paid else "other"
        if not pressed:
            save = getattr(self.task, "_save_flow_diagnostic", None)
            if save:
                save("steal_popup_failed")
            self.cancel_popup(popup)
            return "refused"
        if "gold" not in gained:
            # Popup gone before the banner read: a late banner, else the card's time.
            gold = self.wait(1.5, self._result_seen)
            if gold:
                gained["gold"] = gold
        if "gold" in gained:
            self.task.sleep(0.8)  # the banner and the card's time settle
            return int(gained["gold"])
        # No banner read (it shows ~0.8 s; a slow look misses it): the card's
        # time decides.  It greys a moment after the popup goes, so look a
        # little while, not once (player 2026-12-07 渡船船夫: one look, card
        # not seen used, a real steal counted as none).
        def card_used():
            after = self.look_panel()
            same = [other for other in after.cards if abs(other.x - card.x) < screen.COLUMN_HALF_WIDTH]
            return any(other.used for other in same)

        return 0 if self.wait(AFTER_STEAL_WAIT, card_used) else "unconfirmed"

    def _settled_popup(self, popup: screen.Popup, *, cancel: bool) -> screen.Popup:
        """The popup once its button stays put; re-read before every press.

        YES-BD2 #124 / #127 (player 12-14, v0.5.46 简中, 桌面分身 1920x1080):
        the popup slides up as it opens.  27 steals that worked pressed 偷窃
        at y 674-704; 12 that did nothing pressed y 714-729 (取消 the same),
        a button read while the popup was still low.  Contributor's fix
        (YES-BD2 PR #127, 954708775): two looks within 5 px before a press,
        at most four more looks; a 偷窃 that never holds still is not pressed
        blind, and a popup that turned 付费 is not pressed at all."""
        which = "cancel_button" if cancel else "steal_button"
        for _ in range(4):
            self.task.sleep(0.15)
            current = self.look_popup()
            if not current.shown and not (cancel and current.other):
                return current
            if not cancel and current.paid:
                return current
            before, now = getattr(popup, which), getattr(current, which)
            if before and now and max(abs(before[i] - now[i]) for i in (0, 1)) <= 5:
                return current
            popup = current
        return replace(popup, **{which: None})

    def cancel_popup(self, popup: screen.Popup) -> bool:
        """Its 取消 (read, else its usual place), confirmed by the popup going."""
        def press_cancel():
            nonlocal popup
            popup = self._settled_popup(popup, cancel=True)
            if popup.shown or popup.other:
                self.click(popup.cancel_button or screen.CANCEL_BUTTON_POINT, after_sleep=0.4)  # 不用确认：press_and_confirm 看窗关掉

        def visible():
            current = self.look_popup()
            return current.shown or current.other

        return bool(
            press_and_confirm(
                "偷窃窗的取消",
                press_cancel,
                lambda: not visible(),
                sleep=self.task.sleep,
                log=self.task.log_info,
                still_before=visible,
                clock=lambda: monotonic(),
            )
        )

    def _result_seen(self):
        """The gold banner's amount, or None while it is not up."""
        return screen.gold_gained(self.boxes(screen.BANNER_RECT, "偷窃金币"))

    # ---------------------------------------------------------- report

    @staticmethod
    def describe(outcome: NpcOutcome) -> str:
        name = outcome.target.label
        if outcome.week_done_elsewhere:
            return f"{name}跳过（判定本周已偷窃完）"
        if outcome.stolen:
            text = f"{name}偷了{outcome.stolen}次，金币+{outcome.gold:,}"
        elif outcome.done:
            text = f"{name}本周已经偷完"
        else:
            text = f"{name}没偷到"
        if outcome.why:
            text += f"（{outcome.why}）"
        return text

    def summarize(self, outcomes: list[NpcOutcome]) -> StealResult:
        stolen = sum(outcome.stolen for outcome in outcomes)
        gold = sum(outcome.gold for outcome in outcomes)
        failed = [outcome for outcome in outcomes if not outcome.ok]
        head = f"偷了{stolen}次，金币+{gold:,}" if stolen else "这次没有偷到（都偷过了或没走到）"
        skipped = [outcome for outcome in outcomes if outcome.week_done_elsewhere]
        if skipped:
            head += "；" + week_check.skip_note(self.week_check.evidence(), len(skipped))
        self.task.info_set("偷窃次数", str(stolen))
        self.task.info_set("偷到金币", f"{gold:,}")
        if failed:
            lines = "；".join(self.describe(outcome) for outcome in failed)
            return StealResult(False, f"{head}；没做完：{lines}", outcomes)
        return StealResult(True, head, outcomes)
