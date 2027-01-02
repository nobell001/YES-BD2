"""推主线: a state that moves the main story on by itself (Leo 2026-11-06).

「其實很簡單他不是一個任務 而是定義成一個狀態」: the player turns it on
wherever they are in the story; it looks at the screen again and again and
answers each look with one press (main_story/screen.py says which).  It is
not a 主页 task: it neither goes home first nor goes home when it ends.

- 「這是一個狀態 用戶按鍵盤滑鼠 都不會中斷操作」: the player's own keyboard and
  mouse never stop it (``player_plays_along``); 停止 on the game's status
  bar or in the tool does.  The bar shows while it is on, whatever 设置 says.
- 「戰鬥那邊我決定不要按自動戰鬥 讓玩家去操作」: nothing is pressed in a battle.
- DEFEAT waits for the player (Leo 2026-11-07, was 「打輸就停下來」): nothing is
  pressed; once they retry or leave and a known screen shows, it goes on.
- 「偵測回主頁 就自動暫停」「回主頁或進商店頁面 他只是暫停」: on 主页 or a page
  with buying or spending words it pauses itself (继续 goes on); only 停止
  ends it.
- 「這是一個狀態 不要自己進下一章」: it never opens another chapter.
- 「顯示移動中但是卡住了」: a walk that stands still gets E, ✕ then E, the
  quest line, 快速進行任務, one each 8 s; then it pauses and says so.
- 「我希望程式可以就算被蓋住也能繼續運行」: it goes on behind other windows; each
  press borrows the front for a moment (main_story/borrow.py) and waits for
  the player's mouse first.
- 「无法自动进行的探索」: the step is the player's.  Nothing is pressed until the
  quest line changes or a story, battle or step list shows; then it goes on
  by itself (Leo 「程式有顯示已暫停 但我操作到完」 had to press 继续 before).
- 「用戶要做的就是選卡帶 然後 放開雙手 接著讓程式推完同卡帶的三個難度」: a
  cleared difficulty's 冒險指南 book leads to the shelf, the cartridge marked
  遊戲中 is pressed (no other one); the book with all three 完成 ends it.
- Leo 2026-11-07: a battle still on TURN 1 sixty seconds after it was first
  seen gets the game's auto battle pressed, once (a second way only if that
  press did nothing).  Otherwise battles stay the player's.  Since 12-30 a
  lost battle fought again is all theirs (「輸過就讓玩家自己打」).
- Player 2026-12-03 「很久屏幕未变化时需求玩家介入提醒…提示音…弹窗提醒」: every
  wait for the player is a call (src/utils/player_call.py: toast + sound +
  card, also out of the 桌面分身), and a story that has not moved on for
  STALL_CALL (a battle BATTLE_STALL_CALL) calls the player too, whatever the
  picture does (fireflies and snow never stand still).  The state goes on
  looking and pressing meanwhile; once the story moves the card closes.

Every press has a second way when the game ignores it (another key, then
the mouse on the button the screen showed); a screen that stays the same
after all of them is left alone until it changes, with the reason on the
status bar.  「其他畫面就按 Enter」 is never pressed while the screen shows
buying or spending words.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from qfluentwidgets import FluentIcon

from src.tasks.BaseBD2Task import KEY_TAP_SECONDS, _set_foreground_attached
from src.tasks.main_story import borrow, options, preset, screen
from src.tasks.main_story.screen import Kind
from src.tasks.RewardClaimTasks import _ClaimTaskBase
from src.utils import card_insert, letterbox, player_call, player_fix
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.press_confirm import wait_for
from src.utils.wait_limits import HeldFor, is_loading_dark

LABEL = "推剧情"
LOOK_GAP = 0.6  # between looks (one whole-screen OCR each)
PRESS_GAP = 1.6  # the same screen gets its next press after this long
STILL_FOR_E = 1.2  # E only once the field stood still this long (not walking)
# 「Still walking?」 is asked of two new pictures this far apart:
# the looks themselves can be 5-6 s apart on a slow PC (whole-screen OCR), and
# two pictures that far apart told a standing party 「walking」 on every look,
# so E never came (YES-BD2 #143, v0.5.55, 主线引导 62 s with no press).
WALK_RECHECK_GAP = 0.3
# On 主线引导 / the F prompt this long held off as 「walking」 with no 自动移动中
# banner: E (or F) goes anyway; a real walk after E shows the banner.
GUIDE_HOLD_CAP = 30.0
BATTLE_HOLD = 10.0  # after a battle frame, its end animation gets no Enter
HOME_LOOK_EVERY = 3.0
ENTER, SPACE, ESC = 0x0D, 0x20, 0x1B
# 「其他畫面就按 Enter」 is held back on a screen with any of these (a shop or
# a spending dialog the player opened while the state is on).
SPEND_WORDS = (
    "購買", "购买", "消耗", "鑽石", "钻石", "付費", "付费", "支付", "花費", "花费",
    "確定購買", "确定购买", "結帳", "结账", "结帐", "儲值", "储值", "抽取", "分解", "出售",
    # Legal and terms dialogs are never pressed (product rule).
    "條款", "条款", "同意", "隱私", "隐私",
    # Leaving the game: never Enter there either.
    *screen.EXIT_WORDS,
)
# Test runs (env BD2_MAIN_STORY_SHOTS = a folder): a 1080p picture each time
# the screen kind changes, named by time and kind, to learn screens not met yet.
SHOTS_ENV = "BD2_MAIN_STORY_SHOTS"
# Test runs only (never a setting): prove the E route on a chapter that has
# 快速进行任务 (Leo 「雪地待會還要不用快速任務做一次」).
NO_QUICK_ENV = "BD2_MAIN_STORY_NO_QUICK"
AUTO_AFTER = 10.0  # 「60 秒沒開始就按一次自動」→ Leo 11-30 「過劇情1分鐘自動戰鬥改成10秒」
AUTO_RECHECK = 8.0  # the press gets this long before its second way
SP_SETTLE = 5.0  # a battle opens showing 15/20, then 0/20: that is no player (live 第13章)
TURN_GONE_LOOKS = 3  # 「TURN.1」 missing this many looks in a row: the turn ran
# 「你點畫面太快了 如果有人網路比較卡 可能你補點的時候他還在載入」: the first
# press on a screen goes at once, each further one waits longer, counted from
# the last press or the last loading look, whichever is later.
REMEDY_GAPS = (3.0, 5.0, 8.0)
DIALOG_GAP = 0.6  # story lines come fast, the next Enter does not wait 1.6 s
# Spending words that stay this long are a page, not a banner: 「消耗」 passed
# for 2 s on 2026-11-07 when 超困難 was cleared, a typing story line too.
SPEND_HOLD = 6.0
ARRIVED_E = 3
PLAIN_E = 6
# Fireflies keep a picture moving, so the ladder alone never runs out: this
# many presses on one kind of screen count as tried (not on dialog).
MANY_PRESSES = 8
ESC_WAIT = 8.0  # 「卡了一樣esc」: this long after the last-remedy Esc, then pause
WALK_STUCK = 8.0  # standing this long under 「自動移動中」: the next remedy
WALK_GONE = 4.0  # the banner away this long: a new walk (E brings it back in 1 s)
WALK_RUNGS = 4
STILL_PAUSE = 180.0  # the same picture this long, nothing it knows: pause and tell
# No progress this long (another known screen, another quest, a new dialog
# line) calls the player, the picture moving or not; a battle gets longer.
STALL_CALL = 60.0  # Leo 2026-12-03 「改成1分鐘 3分鐘」; the player sets 30–120 s (player_call)
BATTLE_STALL_CALL = 180.0
LOOK_BREAK = 30.0  # looks this far apart: a pause came between, start over
# Screens that come and go while nothing moves on: our own Esc's menu, a
# black moment, an unknown picture.
NOISE_KINDS = {Kind.OTHER, Kind.EXIT_MENU, Kind.LOADING}

# What each screen gets, press after press while it stays the same:
# ("key", code) / ("f2",) / ("e",) / ("click",) = the point the screen read gave.
LADDERS: dict[Kind, tuple[tuple, ...]] = {
    Kind.SKIP: (("f2",), ("f2",), ("click",)),
    Kind.SKIP_DIALOG: (("key", ENTER), ("key", SPACE), ("click",)),
    Kind.QUICK: (("click",), ("click",)),
    Kind.QUICK_ASK: (("click",), ("key", ENTER)),
    Kind.LIST_AUTO: (("click",), ("click",)),
    Kind.LIST_BATTLE: (("click",), ("click",)),
    Kind.REWARD: (("click",), ("key", ENTER)),
    # E, E again; a character that still stands: the quest line's text once.
    Kind.GUIDE: (("e",), ("e",), ("click",)),
    # F only with the prompt over the NPC showing; the last way is its pill.
    Kind.PROMPT: (("f",), ("f",), ("click",)),
    Kind.EXIT_MENU: (("key", ESC), ("key", ESC)),
    # A new line starts this over (see the look); only dialog repeats it.
    Kind.DIALOG: (("key", ENTER), ("key", SPACE), ("click",)),
    Kind.RESULT: (("key", ENTER), ("click",), ("key", SPACE)),
    Kind.BOOK: (("key", ENTER), ("key", SPACE), ("click",)),
    Kind.SHELF: (("click",), ("click",)),
    Kind.INSERT: (("taps",), ("taps",), ("taps",)),
    Kind.OTHER: (("key", ENTER), ("key", ENTER), ("key", SPACE)),
}
WAITS = {Kind.WALKING, Kind.LOADING, Kind.BATTLE, Kind.FIELD, Kind.MANUAL}
# Popups that a working press takes away, over a picture that moves by itself
# (REWARD's glowing band and sparkles, a dialog over a playing scene).  The
# picture moving there is no sign the press did something: it started the
# ladder over, so 奖励 got its first press only, eight times over 70 s, Enter
# never (player 2026-12-12 「推图经常停在奖励…必须得手动点一下」).
POPUP_KINDS = {Kind.REWARD, Kind.SKIP_DIALOG, Kind.QUICK_ASK, Kind.INSERT}


# While the player does a step by hand these screens say nothing yet: the
# field and whatever they open.
PLAYER_STEP_KINDS = {
    Kind.GUIDE, Kind.QUICK, Kind.MANUAL, Kind.PROMPT, Kind.WALKING, Kind.FIELD, Kind.OTHER, Kind.LOADING,
    Kind.EXIT_MENU,  # the step may be a talent, used from that very menu (「使用莎拉的炼金术」)
}


# YES-BD2 #119, the player's choice (options.book_stay): a two-button book's
# 「继续进行」, its ESC cap first, then the button itself.
BOOK_STAY_LADDER = (("key", ESC), ("click",))
# 「三个难度打完推下一张卡带」: a row that goes on past the right edge is scrolled
# this many times at most while looking for the next cartridge.
# 故事 has 20 cartridges, about two more come in per drag.
SHELF_SCROLLS = 10
# 1080p, about two cartridges, slowly: a fast drag (960 px in 0.5 s, 2K
# 12-10) flings the row on by five or six cartridges.
SHELF_DRAG_FROM_X, SHELF_DRAG_TO_X = 1500, 900
SHELF_DRAG_SECONDS = 1.0
SHELF_STILL = 20  # px: a drag that moved the row less moved nothing
SHELF_STILL_DRAGS = 2  # that many such drags in a row: the row's end
SHELF_STEADY = 2  # px between two looks: the row stands still
SHELF_SETTLE_LOOKS = 6  # looks waited for it, then it is read as it is


def new_quest(quest: str, at_start: str) -> bool:
    """Another quest, not the same line read cut short (it scrolls)."""
    return bool(quest and at_start and quest not in at_start and at_start not in quest)


class ArrivedWatch:
    """E presses that only said 「已完成自动移动」 on one quest: at the spot, nothing
    more for E to do, and the game does not call the step 无法自动进行."""

    def __init__(self):
        self.quest = ""
        self.count = 0  # E presses followed by the banner
        self.plain = 0  # E presses with nothing else on screen in between
        self.seen = False

    def look(self, kind: Kind, arrived: bool) -> None:
        """Each look: the banner stays 2 s, often gone by the next press."""
        self.seen = self.seen or arrived
        # Our own Esc's menu or an unknown screen is no progress: live 第5章 the
        # 「结束游戏」 menu started the count over every round.
        if kind not in (Kind.GUIDE, Kind.WALKING, Kind.QUICK, Kind.EXIT_MENU, Kind.OTHER):
            self.count = self.plain = 0  # something happened: a story, a load, a fight
            self.seen = False

    def pressed(self, quest: str) -> bool:
        """Tell one E press; True when the step is the player's."""
        if quest != self.quest:
            self.quest, self.count, self.plain = quest, 0, 0
        self.count += 1 if self.seen and quest else 0
        self.plain += 1 if quest else 0
        self.seen = False
        return self.count >= ARRIVED_E or self.plain >= PLAIN_E


class ProgressWatch:
    """How long the story has not moved on (player 2026-12-03).

    Progress is another known screen, another quest line (read the same twice:
    one odd read is no new quest) or a new dialog line.  The picture alone is
    not: fireflies or snow keep it moving on a stuck screen.  ``look`` answers
    True once per stall, when the player is to be called; ``stalled`` stays
    until the story moves again."""

    def __init__(self):
        self.kind: Kind | None = None
        self.quest = ""
        self.candidate = ""
        self.since: float | None = None
        self.looked_at: float | None = None
        self.stalled = False

    def look(self, now: float, kind: Kind, quest: str = "", new_line: bool = False, waiting: bool = False) -> bool:
        gap = self.looked_at is not None and now - self.looked_at >= LOOK_BREAK
        self.looked_at = now
        moved = kind not in NOISE_KINDS and kind != self.kind
        if moved:
            self.kind = kind
        if quest and (not self.quest or new_quest(quest, self.quest)):
            if not self.quest or quest == self.candidate:
                self.quest, self.candidate = quest, ""
                moved = True
            else:
                self.candidate = quest
        if self.since is None or moved or new_line or waiting or gap:
            self.since = now
            self.stalled = False
            return False
        if self.stalled:
            return False
        waited = now - self.since
        if waited < player_call.STALL_MIN:
            return False
        limit = BATTLE_STALL_CALL if kind == Kind.BATTLE else float(player_call.stall_seconds())
        if waited >= limit:
            self.stalled = True
            return True
        return False

    def waited(self, now: float) -> str:
        """「30 秒」「1 分 30 秒」「3 分钟」: how long it has not moved on."""
        seconds = int(round(now - (now if self.since is None else self.since)))
        minutes, rest = divmod(seconds, 60)
        if not minutes:
            return f"{rest} 秒"
        return f"{minutes} 分 {rest} 秒" if rest else f"{minutes} 分钟"


def player_step_over(kind: Kind, quest: str, at_start: str, last_new: str = "") -> bool:
    """Whether the step the game would not do by itself is done.  The banner
    means it is not, and a new quest counts when read the same twice: live
    10:59 one odd read ended the wait with Leo still doing the step."""
    if kind == Kind.MANUAL:
        return False
    if kind not in PLAYER_STEP_KINDS:
        return True
    return new_quest(quest, at_start) and quest == last_new


def without_quick(reading: screen.Reading, boxes) -> screen.Reading:
    """The test run's reading: quick is seen but the E route goes on."""
    if os.environ.get(NO_QUICK_ENV) != "1":
        return reading
    if reading.kind == Kind.QUICK:
        no_auto = screen._find(boxes, screen.NO_AUTO_WORDS)
        if no_auto is not None:
            return screen.Reading(Kind.MANUAL, None, no_auto.name)
        return screen.Reading(Kind.GUIDE, screen.QUEST_LINE_POINT, "测试：不按快速")
    if reading.kind == Kind.QUICK_ASK:
        # Esc: Enter on this dialog is its 立刻前往.
        return screen.Reading(Kind.EXIT_MENU, None, "测试：取消")
    return reading


def remedy_gap(kind: Kind, presses: int) -> float:
    """How long after ``presses`` on this screen the next press may go.  Not
    on dialog: there a new line means the last press worked."""
    if kind == Kind.DIALOG or presses <= 0:
        return 0.0
    return REMEDY_GAPS[min(presses, len(REMEDY_GAPS)) - 1]


class WalkWatch:
    """How many remedies a stuck walk has had.  ``look`` hears each look at
    「自動移動中」 and answers the next remedy (1..WALK_RUNGS, then WALK_RUNGS + 1
    for giving up) or 0; real walking or a long time without the banner
    starts it over."""

    def __init__(self):
        self.still_since: float | None = None
        self.seen_at = 0.0
        self.rung = 0

    def look(self, now: float, walking: bool) -> int:
        if self.still_since is None or now - self.seen_at >= WALK_GONE or walking:
            self.still_since = now
            self.rung = 0
        self.seen_at = now
        if now - self.still_since < WALK_STUCK:
            return 0
        self.still_since = now
        self.rung += 1
        return self.rung


class BattleWait:
    """Whether a battle still waits on TURN 1 (Leo's auto-battle rule, AUTO_AFTER).

    ``look`` hears each look at a battle and answers True when the auto
    toggle is to be pressed now.  The turn ran (「TURN.1」 gone for some looks
    after it was seen) or the player acted (SP moved): never again this battle.
    """

    def __init__(self, first_seen: float):
        self.first_seen = first_seen
        self.turn_seen = False
        self.gone = 0
        self.over = False
        self.sp = ""
        self.presses = 0
        self.pressed_at = 0.0
        self.preset_tried = False  # options.battle_preset: once per battle, on TURN 1

    def look(self, now: float, turn_one: bool, sp: str) -> bool:
        if self.over:
            return False
        if now - self.first_seen < SP_SETTLE:
            self.sp = sp or self.sp
        elif self.sp and sp and sp != self.sp:
            self.over = True  # the player is playing
            return False
        self.sp = self.sp or sp
        if turn_one:
            self.turn_seen = True
            self.gone = 0
        elif self.turn_seen:
            self.gone += 1
            self.over = self.gone >= TURN_GONE_LOOKS
        if not turn_one or now - self.first_seen < AUTO_AFTER:
            return False
        if self.presses >= 2 or (self.presses and now - self.pressed_at < AUTO_RECHECK):
            return False
        self.presses += 1
        self.pressed_at = now
        return True


def spend_words_on(boxes) -> str:
    text = "".join(normalize_ocr_text(getattr(box, "name", "")) for box in boxes or ())
    return next((word for word in SPEND_WORDS if normalize_ocr_text(word) in text), "")


class _PresetPort:
    """preset.Port on the running task: 1080p looks, posted clicks."""

    def __init__(self, task: "MainStoryTask"):
        self.task = task

    def look(self, roi, name: str):
        frame = self.task._game_part(self.task.capture_frame())
        return screen.to_1080(frame), self.task._reference_boxes(frame, roi, name)

    def click(self, x: int, y: int) -> None:
        self.task._click_reference(x, y)  # 不用确认：preset.use_preset 每一下之后都读画面

    def scroll(self, notches: int) -> None:
        self.task.scroll_client(preset.LIST_SCROLL_POINT, notches)

    def sleep(self, seconds: float) -> None:
        self.task.sleep(seconds)

    def log(self, message: str) -> None:
        self.task.log_info(f"{LABEL}：{message}")


class MainStoryTask(_ClaimTaskBase):
    claim_log_name = "main_story"
    # A state, not a 主页 task (see the module note).
    recover_home_on_failure = False
    start_from_home = False
    frozen_retry = False
    failure_retry = False
    goes_on_after_login = True  # as after the clone's drop below
    # The game's status bar shows while this runs, even with it off in 设置.
    status_bar_always = True
    # Start leaves the player's window in front: it runs behind it.
    stays_behind = True
    # The clone's connection dropped and the game was opened again
    # (clone_flow._open_after_frozen_game): started over it just goes on.
    starts_again_after_freeze = True
    # Leo 2026-11-07 「頂部欄不用顯示那麼多資訊 不要重複資訊 不要顯示參數」: the bar
    # says only which screen it is on; scores and points stay in the log.
    status_bar_plain = True
    # (rect, window size) of the game's picture inside black bars; None: no bars.
    _bars = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = LABEL
        self.description = (
            "在剧情里打开：自动跳过对话、按 E 寻路、优先快速进行任务、按自动进行；"
            "战斗由你自己打，打完自动继续。按键盘鼠标不会停，按停止才停。"
        )
        self.icon = FluentIcon.PLAY
        self.group_name = "剧情"
        self.group_icon = FluentIcon.PLAY
        self.player_plays_along = False
        self.waiting_for_player = False  # the status bar lights up on this
        # The team column right after the chosen preset went in (preset.py).
        self._preset_team = None

    # -- presses ---------------------------------------------------------

    def _mouse_button_held(self) -> bool:
        import win32api

        return any(win32api.GetAsyncKeyState(button) & 0x8000 for button in borrow.VK_BUTTONS)

    def _mouse_quiet(self) -> None:
        waited = borrow.wait_mouse_quiet(self._cursor_position, self._mouse_button_held, self._mouse_wait)
        if waited > 2 * borrow.MOUSE_QUIET:
            self.log_info(f"{LABEL}：等鼠标停下 {waited:.1f} 秒。")

    def _borrowing(self, action) -> bool:
        """``action`` with the game taking keys for a moment, once the player's
        mouse is still; the window in front before gets the front back.  Keys
        only: pinned on top, that window would be under a real click."""
        import win32gui

        interaction = getattr(self.executor, "interaction", None)
        window = getattr(interaction, "hwnd_window", None)
        game = getattr(window, "top_hwnd", None) or getattr(window, "hwnd", None)
        if not game:
            return False
        self._mouse_quiet()
        ran, returned = borrow.borrow_foreground(
            game, action, win32gui.GetForegroundWindow, _set_foreground_attached, time.sleep, borrow.pin_on_top
        )
        if not ran:
            self.log_info(f"{LABEL}：游戏窗口没能到最前面，这一下没按。")
        elif not returned:
            self.log_warning(f"{LABEL}：按完没能把原来的窗口换回前面。")
        return ran

    def _mouse_wait(self, seconds: float) -> None:
        self.sleep(seconds)  # 「不要跳等鼠標停下」: the bar keeps its step

    def _send_game_key(self, code: int, seconds: float) -> bool:
        """The base one raises the game and leaves it in front."""
        self._wait_unlocked()  # a locked PC takes no key: wait for the player

        def action():
            import win32api
            import win32con

            scan = win32api.MapVirtualKey(code, 0)
            win32api.keybd_event(code, scan, 0, 0)
            try:
                time.sleep(max(0.0, float(seconds)))
            finally:
                win32api.keybd_event(code, scan, win32con.KEYEVENTF_KEYUP, 0)

        return self._borrowing(lambda: self.operate(action, block=False, restore_cursor=False))

    def _click_reference(self, x: int, y: int, after_sleep: float = 0.0) -> None:
        """A click is posted to the game's window, so it needs no front and
        can land nowhere else; only the cursor moves for a moment, so the
        player's mouse is waited for and the cursor put back.

        Every point here is on the game's own picture (``_game_part``); a
        window with black bars gets it moved inside them."""
        self._mouse_quiet()
        bars = self._bars
        if bars is not None:
            rect, size = bars
            fx, fy = letterbox.to_frame(x, y, rect, size)
            x, y = int(round(fx)), int(round(fy))
        super()._click_reference(x, y, after_sleep=after_sleep)  # 不用确认：helper 本身，调用处检查

    def _scroll_shelf_row(self, y: int, frame_size) -> None:
        """Drag one shelf row to the left (shows the cartridges right of the
        edge); ``y`` is the row's cartridge point on the 1080p picture,
        ``frame_size`` the window picture's (height, width)."""
        self._mouse_quiet()
        height, width = frame_size
        if self._bars is not None:
            width, height = self._bars[1]  # the whole window, bars and all
        points = []
        for x in (SHELF_DRAG_FROM_X, SHELF_DRAG_TO_X):
            if self._bars is not None:
                rect, size = self._bars
                x, y_ref = letterbox.to_frame(x, y, rect, size)
            else:
                y_ref = y
            points.append((int(round(x / screen.REF_W * width)), int(round(y_ref / screen.REF_H * height))))
        self.drag_client(points[0], points[1], duration=SHELF_DRAG_SECONDS, after_sleep=0.8)  # 不用确认：下一次看收藏集就是确认

    def _game_part(self, frame):
        """The game's 16:9 picture: a window of another shape has black bars
        around it (player 2026-12-09 「点的地方太高了，点不到自动战斗」, the
        auto toggle point landed in the top bar).  Read and pressed on the
        picture alone; ``_click_reference`` moves the points back."""
        rect = letterbox.content_rect(frame)
        height, width = frame.shape[:2] if hasattr(frame, "shape") else (0, 0)
        bars = (rect, (width, height)) if rect is not None else None
        if bars != self._bars:
            if rect is not None:
                x, y, inner_w, inner_h = rect
                self.log_info(
                    f"{LABEL}：游戏窗口 {width}x{height} 不是 16:9，画面"
                    f"{'上下' if y else '左右'}有黑边，按黑边里面的 {inner_w}x{inner_h} 画面来认和点。"
                )
            elif self._bars is not None:
                self.log_info(f"{LABEL}：游戏窗口 {width}x{height} 没有黑边了，按整个画面来认和点。")
            self._bars = bars
        return letterbox.crop(frame, rect)

    def _key(self, code: int, label: str) -> bool:
        if not self._send_game_key(code, KEY_TAP_SECONDS):
            self.info_set("快捷键", f"{label} 未发送：游戏窗口不在最前面")
            return False
        self.info_set("快捷键", label)
        return True

    def _press_step(self, step: tuple, reading: screen.Reading, frame_size) -> str:
        """Press one ``step`` of a ladder; returns what was pressed ("" none)."""
        kind = step[0]
        if kind == "f2":
            return "F2" if self.tap_key("F2") else ""
        if kind == "e":
            return "E" if self.tap_key("E") else ""
        if kind == "f":
            return "F" if self.tap_key("F") else ""
        if kind == "key":
            code = step[1]
            label = {ENTER: "Enter", SPACE: "Space", ESC: "Esc"}.get(code, hex(code))
            return label if self._key(code, label) else ""
        if kind == "click" and reading.point is not None:
            x, y = reading.point
            self._click_reference(x, y)  # 不用确认：下一次看画面就是确认，没变会换下一招
            return f"点 {reading.kind.value} ({x},{y})"
        if kind == "taps" and reading.point is not None:
            for _ in range(card_insert.TAPS):
                self._click_reference(*reading.point, after_sleep=card_insert.TAP_GAP)  # 不用确认：连点，下一次看画面就是确认
            return f"连点 {card_insert.TAPS} 下"
        return ""

    # -- the state -------------------------------------------------------

    def run(self):
        self.info_set("状态", "开始")
        return self.run_state()

    def run_state(self) -> bool:
        self.player_plays_along = True
        # Leo 2026-12-17 「按下推劇情後，切換到指定的隊伍後再檢查…後續只要檢查，不用再
        # 切換，除非隊伍跑掉」: each start puts the preset in at its first battle.
        self._preset_team = None
        self._preset_told = set()
        self.log_info(f"{LABEL}：已开启。按键盘鼠标不会停，按停止才停；战斗请自己打。")
        last_small = None
        last_change = time.monotonic()
        last_kind: Kind | None = None
        step = 0  # presses so far on this screen
        last_press_at = 0.0
        battle_at = -BATTLE_HOLD
        home_look_at = 0.0
        idle_noted = ""
        battle_wait: BattleWait | None = None
        last_line = None
        # One misread look does not start the hold over (HeldFor).
        spend_held = HeldFor()
        walk_watch = WalkWatch()
        walked_at = 0.0
        held_since: float | None = None  # 主线引导 / F held off as 「walking」 since
        player_step: str | None = None  # the quest line while the player does a step
        player_new = ""  # the last other quest read during it
        lost = False  # on the DEFEAT screen, or what follows until a known screen
        by_hand = False  # a lost battle being fought again: the player's own
        in_story = False  # a screen of the story was seen since the start or the last 继续
        quest_seen = ""  # the quest line as last read outside a battle
        lost_quest = ""  # and before the lost battle
        arrived_watch = ArrivedWatch()
        presses = 0  # on this kind of screen; a moving picture does not reset it
        esc_at: float | None = None  # the last-remedy Esc on this screen
        loading_at = -BATTLE_HOLD
        progress = ProgressWatch()
        seeking_next = False  # the book said all three done; the shelf is next (options.next_cartridge)
        picked_at: tuple[int, int] | None = None
        shelf_scrolls = 0
        shelf_anchor: tuple[int, int] | None = None  # 遊戲中 (done) on the shelf, maybe scrolled out of sight
        shelf_scrolled = None  # (picture before the drag, row y, anchor x) after a drag
        shelf_still_drags = 0  # drags in a row that moved nothing
        shelf_prev = None  # the shelf at the last look (does the row still slide?)
        shelf_settle = 0  # looks waited for the row to stand still
        try:
            while True:
                frame = self._game_part(self.capture_frame())
                small = screen.to_1080(frame)
                # Pictures first (cheap, Leo 「最好是連 圖像的一起要可以辨識」),
                # the whole-screen OCR only when they do not tell.
                reading = screen.read_pictures(small)
                boxes = []
                if reading is None:
                    boxes = self._reference_boxes(frame, None, "推剧情画面")
                    reading = without_quick(screen.read(small, boxes), boxes)
                now = time.monotonic()
                before = last_small
                changed = screen.moved(last_small, small)
                if changed and reading.kind in (Kind.GUIDE, Kind.PROMPT):
                    # Fireflies or snow move the picture, only the party counts here.
                    changed = screen.party_walking(last_small, small)
                if changed:
                    last_change = now
                    # A popup's own glow and sparkles are no progress: its
                    # ladder goes on until the popup itself goes away.
                    if reading.kind not in POPUP_KINDS:
                        step = 0
                        esc_at = None
                last_small = small
                new_line = False
                if reading.kind == Kind.DIALOG:
                    line = screen.dialog_line(small, reading.point)
                    if screen.new_line(last_line, line):
                        last_change = now  # a new line, though the picture stands still
                        step = 0
                        new_line = True
                    last_line = line
                else:
                    last_line = None
                # A black picture is loading only when nothing on it is known
                # and nothing is written on it: black narration (with or
                # without the F2 row) is a screen to answer.  Counted as
                # loading, it got one Enter and no second way (player
                # 2026-12-04 「黑色背景纯文字的画面…卡住不动」).
                if reading.kind == Kind.LOADING or (
                    reading.kind == Kind.OTHER and is_loading_dark(frame) and not screen.has_words(boxes)
                ):
                    loading_at = now
                if reading.kind != last_kind:
                    step = 0
                    presses = 0
                    esc_at = None
                    last_kind = reading.kind
                    self.info_set("当前画面", reading.kind.value)
                    self._test_shot(small, reading)
                kind = reading.kind
                in_story = in_story or kind not in (Kind.OTHER, Kind.FIELD, Kind.LOADING)
                if kind == Kind.BATTLE:
                    battle_at = now
                    if battle_wait is None:
                        battle_wait = BattleWait(now)
                        battle_wait.over = by_hand  # no auto, no preset team (YES-BD2 #209)
                    turn_one = screen.turn_one(small, boxes)
                    if (
                        not turn_one
                        and not battle_wait.preset_tried
                        and not battle_wait.over
                        and screen.auto_running(reading, boxes)
                    ):
                        battle_wait.preset_tried = True
                        if self._preset_in_auto():
                            # Auto stopped, preset in: auto again at once.
                            battle_wait = BattleWait(time.monotonic() - AUTO_AFTER)
                            battle_wait.preset_tried = True
                            last_small = None
                            continue
                    if turn_one and not battle_wait.preset_tried and not battle_wait.over:
                        battle_wait.preset_tried = True
                        if self._battle_preset(small):
                            # The preset list came and went: the 10 s before
                            # auto count from the board being back.
                            battle_wait = BattleWait(time.monotonic())
                            battle_wait.preset_tried = True
                            last_small = None
                            continue
                    if battle_wait.look(now, turn_one, screen.sp_text(boxes)):
                        self._press_auto(battle_wait.presses)  # 不用确认：BattleWait 再看 TURN 和 SP，没开始才按第二次
                elif kind not in (Kind.OTHER, Kind.LOADING):
                    battle_wait = None
                    # Until it is won or the story is at another quest: a line of
                    # story or the field may come before the retry.
                    quest = screen.quest_text(boxes) if kind in (Kind.GUIDE, Kind.FIELD, Kind.PROMPT) else ""
                    if kind == Kind.DEFEAT:
                        by_hand, lost_quest = True, lost_quest if by_hand else quest_seen
                    elif by_hand and (kind == Kind.RESULT or (quest == quest_seen and new_quest(quest, lost_quest))):
                        by_hand = False
                    quest_seen = quest or quest_seen
                arrived_watch.look(kind, screen.arrived(boxes))
                if kind == Kind.MANUAL and player_step is None:
                    player_step = screen.quest_text(boxes)
                    self._call_player(f"{LABEL}：游戏说这一步无法自动进行，要你自己做。做完会自动接着推。")
                waiting = player_step is not None or lost
                if progress.look(now, kind, screen.quest_text(boxes), new_line, waiting):
                    self._call_stalled(kind, progress.waited(now))
                self.waiting_for_player = waiting or progress.stalled
                if player_step is not None:
                    quest = screen.quest_text(boxes)
                    player_step = player_step or quest
                    # A test run has the tester pass this step in the step list.
                    tester = os.environ.get(NO_QUICK_ENV) == "1" and kind in (Kind.LIST_AUTO, Kind.LIST_BATTLE)
                    if tester or not player_step_over(kind, quest, player_step, player_new):
                        player_new = quest if new_quest(quest, player_step) else ""
                        self.info_set("状态", "等你做完这一步")
                        self.sleep(1.0)
                        continue
                    self.log_info(f"{LABEL}：这一步做完了（{kind.value}，{player_step} → {quest}），接着推。")
                    player_step = None
                    player_new = ""
                    self.waiting_for_player = False
                    last_change = now
                    step = 0
                if kind == Kind.CHAPTER_DONE:
                    self.info_set("状态", "这一章打完了")
                    self.log_info(f"{LABEL}：这一章打完了（{reading.why}），推剧情结束。", notify=True)
                    return True
                if kind == Kind.BOOK and reading.why == screen.ALL_DONE:
                    if not options.next_cartridge():
                        self.info_set("状态", "三个难度都完成了")
                        self.log_info(f"{LABEL}：这张卡带的三个难度都完成了，推剧情结束。", notify=True)
                        return True
                    if not seeking_next:
                        seeking_next = True
                        self.log_info(f"{LABEL}：这张卡带的三个难度都完成了，去收藏集推下一张卡带（设置）。")
                if kind in (Kind.GUIDE, Kind.FIELD, Kind.PROMPT) and screen.replay_quest(boxes):
                    # E here plays the done cartridge again from 普通: never (Leo 「不要重打」).
                    # 繁中's 「重新進行主線任務」; without this E opened and closed its
                    # dialog for a minute (2K 2026-12-24).
                    self.info_set("状态", "这张卡带已经打完了")
                    self.log_info(
                        f"{LABEL}：这张卡带三个难度都打完了（任务写着「重新进行主线任务」），不重打，推剧情结束。",
                        notify=True,
                    )
                    return True
                if kind == Kind.SHELF and options.next_cartridge():
                    playing = reading.point
                    row_y = shelf_anchor[1] if shelf_anchor is not None else (playing[1] if playing else None)
                    # The shelf slides after it opens and after each drag (it glides on
                    # for a moment): nothing is measured or pressed until the row stands
                    # still from one look to the next (2K 12-10: a drag's glide read as
                    # the next drag's -19 px and ended the row seven cartridges early).
                    if row_y is not None and shelf_settle < SHELF_SETTLE_LOOKS:
                        moved = screen.row_shift(shelf_prev, small, row_y) if shelf_prev is not None else None
                        shelf_prev = small
                        if moved is None or abs(moved) > SHELF_STEADY:
                            shelf_settle += 1
                            self.info_set("状态", "等收藏集停稳")
                            self.sleep(LOOK_GAP)
                            continue
                    shelf_prev, shelf_settle = small, 0
                    if shelf_scrolled is not None:
                        # The row was dragged: 遊戲中 may be out of sight now.
                        before_drag, drag_y, anchor_x = shelf_scrolled
                        shift = screen.row_shift(before_drag, small, drag_y)
                        shelf_scrolled = None
                        shelf_anchor = (anchor_x + shift, drag_y) if shift is not None else None
                        self.log_info(f"{LABEL}：这一排移动了 {shift if shift is not None else '?'} 像素。")
                        # Dragged twice and nothing moved: the row's last cartridge is in
                        # sight (故事 20 stands at the right edge).  Once is not enough:
                        # the game let one drag of three pass by (2K 12-10).
                        shelf_still_drags = shelf_still_drags + 1 if shift is not None and abs(shift) < SHELF_STILL else 0
                        if shift is None and playing is None:
                            # Which cartridges came in is unknown now: none is pressed by guess.
                            self.info_set("状态", "认不出下一张卡带")
                            self.log_info(f"{LABEL}：收藏集这一排捲动后对不上原来的位置，不乱点卡带，推剧情结束。", notify=True)
                            return True
                    if playing is not None and (shelf_anchor is None or abs(playing[1] - shelf_anchor[1]) > 40):
                        done, score = screen.cartridge_done(small, playing)
                        shelf_anchor = playing if done else None
                    elif shelf_anchor is not None:
                        score = 1.0  # 遊戲中 was done before the drag
                    if shelf_anchor is not None:
                        pick = screen.next_cartridge(small, shelf_anchor)
                        if pick.point is None and pick.past_edge and shelf_still_drags >= SHELF_STILL_DRAGS:
                            pick = screen.NextCartridge(None, f"已经捲到这一排最后，后面没有没打完的卡带（跳过 {pick.skipped} 张打完的）")
                        if pick.point is None and pick.past_edge and shelf_scrolls < SHELF_SCROLLS:
                            shelf_scrolls += 1
                            shelf_scrolled = (small, shelf_anchor[1], shelf_anchor[0])
                            self._scroll_shelf_row(shelf_anchor[1], frame.shape[:2])
                            self.log_info(f"{LABEL}：遊戲中的卡带打完了，{pick.why}，往右捲这一排（第 {shelf_scrolls} 次）。")
                            last_small, step = None, 0
                            self.sleep(LOOK_GAP)
                            continue
                        if pick.point is None:
                            self.info_set("状态", "没有下一张卡带")
                            self.log_info(f"{LABEL}：遊戲中的卡带三个难度都完成了，{pick.why}，推剧情结束。", notify=True)
                            return True
                        if pick.point != picked_at:
                            picked_at = pick.point
                            self.log_info(f"{LABEL}：遊戲中的卡带打完了（Ⅲ {score:.2f}），推下一张：{pick.why}。")
                        reading = screen.Reading(kind, pick.point, f"下一张卡带（{pick.why}）")
                elif kind != Kind.SHELF:
                    shelf_anchor = shelf_scrolled = shelf_prev = None
                    shelf_scrolls = shelf_still_drags = shelf_settle = 0
                if kind == Kind.SHELF and reading.point is None:
                    note = "收藏集上没认出「遊戲中」的卡带，不按别的卡带，等画面变化"
                    if note != idle_noted:
                        self.log_info(f"{LABEL}：{note}。")
                        idle_noted = note
                    self.info_set("状态", "等画面变化")
                    self.sleep(LOOK_GAP)
                    continue
                if kind == Kind.DEFEAT or (lost and kind == Kind.OTHER):
                    # 重新挑战 may ask first: an unknown screen is theirs too.
                    if not lost:
                        lost = True
                        self._call_player(f"{LABEL}：战斗输了，请自己重新挑战。工具不会再按自动战斗，打赢会自动接着推。")
                    self.waiting_for_player = True
                    self.info_set("状态", "战斗失败")
                    last_change = battle_at = now
                    step = 0
                    self.sleep(1.0)
                    continue
                if lost:
                    lost = False
                    self.waiting_for_player = False
                    self.log_info(f"{LABEL}：看到{kind.value}，接着推。")
                if kind in (Kind.OTHER, Kind.FIELD):
                    home = screen.home_seen(boxes)
                    if not home and now - home_look_at >= HOME_LOOK_EVERY:
                        home_look_at = now
                        home = self._home_confirmation_ok(frame, LABEL)
                    if home:
                        self._pause_on_home(from_story=in_story)
                        last_small, step, in_story = None, 0, False
                        continue
                if kind not in (Kind.BATTLE, Kind.LOADING) and now - last_change >= STILL_PAUSE:
                    if esc_at is None:
                        esc_at = now
                        self._key(ESC, "Esc")
                        self.log_info(f"{LABEL}：{kind.value}一直没变化，按 Esc。")
                        self.sleep(LOOK_GAP)
                        continue
                    if now - esc_at >= ESC_WAIT:
                        self._pause_stuck(kind)
                        last_small, step, last_change, esc_at = None, 0, time.monotonic(), None
                        continue
                if kind in (Kind.GUIDE, Kind.PROMPT) and screen.party_walking(before, small):
                    cues = screen.walk_cues(before, small)
                    if self._walking_now():
                        walked_at = now
                    else:
                        self.info_set("走动判定", f"隔一轮像在走（{cues}），隔 {WALK_RECHECK_GAP} 秒再看没在走")
                if kind in (Kind.GUIDE, Kind.PROMPT) and now - walked_at < STILL_FOR_E:
                    if held_since is None:
                        held_since = now
                    elif now - held_since >= GUIDE_HOLD_CAP:
                        cues = screen.walk_cues(before, small)
                        self.log_info(
                            f"{LABEL}：{kind.value}看起来一直在走（{cues}），{int(GUIDE_HOLD_CAP)} 秒都没出现自动移动，照样按。"
                        )
                        walked_at = -STILL_FOR_E
                        held_since = None
                else:
                    held_since = None
                if kind == Kind.WALKING:
                    rung = walk_watch.look(now, screen.party_walking(before, small))
                    if rung > WALK_RUNGS:
                        self._pause_walk_stuck()
                        last_small, step, walk_watch = None, 0, WalkWatch()
                        continue
                    if rung:
                        self._walk_remedy(rung, reading, small, boxes)
                if kind in WAITS or (kind == Kind.OTHER and now - battle_at < BATTLE_HOLD):
                    self.info_set("状态", kind.value)
                    self.sleep(LOOK_GAP)
                    continue
                # The party, not the picture: falling snow never stands still.
                if kind in (Kind.GUIDE, Kind.PROMPT) and now - walked_at < STILL_FOR_E:
                    self.sleep(LOOK_GAP)  # still walking (the camera moves)
                    continue
                if kind == Kind.OTHER:
                    word = spend_words_on(boxes)
                    spend_for = spend_held.look(bool(word), now)
                    if word:
                        if spend_for >= SPEND_HOLD:
                            self._pause_on_spend(word)
                            last_small, step = None, 0
                            spend_held.reset()
                            continue
                        self.info_set("状态", "等画面变化")
                        self.sleep(LOOK_GAP)
                        continue
                ladder = LADDERS.get(kind, ())
                if kind == Kind.BOOK and reading.stay is not None and reading.why != screen.ALL_DONE and options.book_stay():
                    ladder = BOOK_STAY_LADDER
                    reading = screen.Reading(kind, reading.stay, f"继续进行（设置）{reading.why}", reading.stay)
                if now - last_press_at < (DIALOG_GAP if kind == Kind.DIALOG else PRESS_GAP) and step:
                    self.sleep(LOOK_GAP)
                    continue
                if now - max(last_press_at, loading_at) < remedy_gap(kind, presses):
                    self.sleep(LOOK_GAP)
                    continue
                if step >= len(ladder) and kind == Kind.DIALOG:
                    step = 0  # 「對話的時候」 the presses go on as long as it does
                if kind == Kind.GUIDE and step >= len(ladder):
                    # E, E and the quest line changed nothing: the player's step
                    # (第5章 「找来东西塞住凹槽」).  Esc on the field only opens 结束游戏.
                    player_step = screen.quest_text(boxes) or arrived_watch.quest
                    arrived_watch = ArrivedWatch()
                    self._call_player(f"{LABEL}：「{player_step}」E 走不下去了，要你自己做。做完会自动接着推。")
                    continue
                if step >= len(ladder) or (kind != Kind.DIALOG and presses >= MANY_PRESSES):
                    if esc_at is None:
                        esc_at = now
                        self._key(ESC, "Esc")
                        tried = f"{len(ladder)} 种方法" if step >= len(ladder) else f"{presses} 下"
                        self.log_info(f"{LABEL}：{kind.value}按了 {tried}都没变化，按 Esc。")
                    elif now - esc_at >= ESC_WAIT:
                        self._pause_stuck(kind)
                        last_small, step, esc_at = None, 0, None
                        continue
                    self.info_set("状态", "等画面变化")
                    self.sleep(LOOK_GAP)
                    continue
                if ladder[step][0] == "e" and arrived_watch.pressed(screen.quest_text(boxes)):
                    player_step = arrived_watch.quest
                    arrived_watch = ArrivedWatch()
                    self._call_player(f"{LABEL}：「{player_step}」E 走不下去了，要你自己做。做完会自动接着推。")
                    continue
                pressed = self._press_step(ladder[step], reading, frame.shape[:2])  # 不用确认：下一次看画面就是确认，没变按下一招
                step += 1
                presses += 1
                last_press_at = time.monotonic()
                idle_noted = ""
                if pressed:
                    self.info_set("状态", kind.value)
                    self.log_info(
                        f"{LABEL}：{kind.value}（{reading.why or '-'}）→ {pressed}"
                        + (f"（第 {step} 次）" if step > 1 else "")
                    )
                self.sleep(LOOK_GAP)
        finally:
            self.player_plays_along = False
            self.waiting_for_player = False

    def _battle_preset(self, small) -> bool:
        """options.battle_preset (preset.py): the first battle after 推剧情 is
        started gets the player's preset; every later one is only checked, and
        gets it again only when the team on the board is another one (Leo
        2026-12-17).  The check reads the five faces, not HP: a member at 1 HP
        or fallen, or a battle lost, is no other team and raises nothing.  It
        reads once the opening's portraits are gone (preset.settled_team: 2K
        live 12-17 switched again every battle when it read at once).
        True when the preset list was opened (the screen changed under the look)."""
        if not options.battle_preset_on():
            return False
        if self._preset_team is not None:
            now_team = preset.settled_team(self._team_now, self.sleep, self._clock)
            if preset.same_team(self._preset_team, now_team):
                self.log_info(f"{LABEL}：队伍还是换好的那组，这场不用换。")
                return False
            self.log_info(
                f"{LABEL}：队伍和换好的那组不一样了（差 {preset.team_difference(self._preset_team, now_team)}），"
                "换回预设。"
            )
        name = options.battle_preset_name()
        icon, color = options.battle_preset_icon()
        self.info_set("状态", "换预设队伍")
        self.sleep(0.8)  # 「BATTLE READY」 over the board for under a second
        outcome = preset.use_preset(_PresetPort(self), name, icon, color)
        if outcome.done:
            self._preset_team = preset.settled_team(self._team_now, self.sleep, self._clock)
            self.log_info(f"{LABEL}：战斗开始前{outcome.why}，记下这组队员，之后每场只检查。")
            return True
        told = self._preset_told
        first = outcome.why not in told
        told.add(outcome.why)
        if "没找到" in outcome.why:
            # The one thing the player must fix: the name.  Told once.
            self.log_warning(
                f"{LABEL}：战斗开始前换预设队伍：{outcome.why}。"
                "到推剧情页「战斗前换回预设队伍」照游戏里的名字填（或填第几组的数字），"
                "选了图示的话也要和游戏里那组名字前面的图示一样。",
                notify=first,
            )
        else:
            # A fixed party, a list that did not read: this battle keeps its
            # team, nothing pops up (Leo 「不要跳錯誤」).
            self.log_info(f"{LABEL}：战斗开始前没换预设队伍：{outcome.why}。")
        return True

    def _preset_in_auto(self) -> bool:
        """A battle that starts in auto (the game keeps auto on after 推剧情
        pressed it once, so no TURN 1 board): Leo 2026-12-17 picked 「自動中先比
        頭像，不對才停自動換」.  The faces are read while auto runs; only a team
        that is plainly another one gets Esc (「已取消自動戰鬥」, back to the TURN 1
        board), the preset, and auto again.  True when Esc was pressed.

        In auto a member who used a skill shows another picture in the column
        (2K live 12-17: one battle went 0, 10, 21, 30, 38), and SP reads 1/20
        from the start of auto, so neither tells a new team for sure.  A slot
        that looks other is only the reason to stop auto: the TURN 1 board
        Esc brings back (live 0.4 s, SP 0/20) is compared again the strict
        way (_battle_preset), and the same team is left as it is."""
        if not options.battle_preset_on():
            return False
        now_team = preset.settled_team(self._team_now, self.sleep, self._clock)
        if self._preset_team is not None:
            diff = preset.team_difference(self._preset_team, now_team)
            if now_team is None or not preset.plainly_other_team(self._preset_team, now_team):
                self.log_info(f"{LABEL}：自动战斗中看队伍（差 {diff}），还是换好的那组或看不清，不停自动。")
                return False
            self.log_info(f"{LABEL}：自动战斗中队伍看起来不一样（差 {diff}），停自动回 TURN 1 再确认。")
        elif now_team is None:
            self.log_info(f"{LABEL}：自动战斗中看不清队伍，这场不换。")
            return False
        else:
            self.log_info(f"{LABEL}：这场一开始就是自动战斗，停自动换上预设。")
        self.info_set("状态", "停自动换预设队伍")
        self._key(ESC, "Esc")  # 不用确认：下面等 TURN 1 棋盘，没回来就把自动按回去

        x1, y1, x2, y2 = screen.TURN_BOX
        turn_roi = (x1, y1, x2 - x1, y2 - y1)

        def board_back() -> bool:
            game = self._game_part(self.capture_frame())
            boxes = self._reference_boxes(game, turn_roi, "TURN 1")
            return screen.turn_one(screen.to_1080(game), boxes)

        if not wait_for(board_back, 4.0, sleep=self.sleep, poll=0.4, clock=self._clock):
            # Not the TURN 1 board (a later turn, or Esc did something else):
            # put auto back on and leave this battle as it is.
            self._click_reference(*screen.AUTO_POINT)  # 不用确认：下一次看画面会再认战斗，这场不再试
            self.log_info(f"{LABEL}：按 Esc 后没回到 TURN 1 棋盘，把自动战斗按回去，这场不换。")
            return True
        # The remembered team stays: on the board _battle_preset compares it
        # again and switches only when it is really another team.
        small = screen.to_1080(self._game_part(self.capture_frame()))
        self._battle_preset(small)
        return True

    def _clock(self) -> float:
        """The waits' clock (a test steps it with its sleep)."""
        return time.monotonic()

    def _team_now(self):
        """The five faces of the team column now (preset.team_signature)."""
        return preset.team_signature(screen.to_1080(self._game_part(self.capture_frame())))

    def _walking_now(self) -> bool:
        """Whether the party walks right now: two new pictures
        :data:`WALK_RECHECK_GAP` apart.  Not this look's picture, which can be
        seconds old by now (the look's OCR, YES-BD2 #143).  No picture: walking,
        as before."""
        first = self.capture_frame()
        self.sleep(WALK_RECHECK_GAP)
        second = self.capture_frame()
        if first is None or second is None:
            return True
        return screen.party_walking(
            screen.to_1080(self._game_part(first)), screen.to_1080(self._game_part(second))
        )

    def _press_auto(self, nth: int) -> None:
        """Leo's auto-battle rule (AUTO_AFTER): the top auto toggle; the second press is the second
        way, the same button a little to its side."""
        x, y = screen.AUTO_POINT
        self._click_reference(x + (0 if nth == 1 else 8), y)  # 不用确认：下一次看画面就是确认，TURN.1 还在才有第二次
        self.info_set("状态", "按了自动战斗")
        self.log_info(f"{LABEL}：TURN 1 过了 {int(AUTO_AFTER)} 秒没开始，按自动战斗（第 {nth} 次）。")

    def _test_shot(self, small, reading: screen.Reading) -> None:
        folder = os.environ.get(SHOTS_ENV, "")
        if not folder:
            return
        try:
            import cv2

            from src.utils import image_io

            Path(folder).mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
            image_io.write(Path(folder) / f"{stamp}-{reading.kind.name}.jpg", small, (cv2.IMWRITE_JPEG_QUALITY, 85))
        except Exception as exc:  # a test aid: never stops the state
            self.log_info(f"{LABEL}：测试截图没存下（{exc!r}）。")

    def _pause_stuck(self, kind: Kind) -> None:
        """Everything tried, Esc last: pause and say where."""
        self.info_set("状态", f"卡住了，停在：{kind.value}")
        self._call_player(f"{LABEL}：卡住了，停在：{kind.value}。已暂停，按继续接着推。")
        self.pause()

    def _walk_remedy(self, rung: int, reading: screen.Reading, small, boxes) -> None:
        """One way out of a stuck walk; the next look says whether it worked."""
        point = None
        if rung == 2:
            x, y = reading.point or screen.WALK_CANCEL_POINT
            self._click_reference(x, y)  # 不用确认：下一步紧接着按 E，还卡着就换下一招
            self.sleep(0.5)
        if rung in (1, 2):
            self.tap_key("E")
        elif rung == 3:
            point = screen.QUEST_LINE_POINT
        else:
            point = screen.quick_point(small, boxes)
        if point is not None:
            self._click_reference(*point)  # 不用确认：还卡着就换下一招，全试过就暂停
        self.info_set("状态", "自动寻路卡住了，换一招")
        self.log_info(f"{LABEL}：自动寻路卡住了，第 {rung} 招。")

    def _pause_walk_stuck(self) -> None:
        self.info_set("状态", "自动寻路卡住了")
        self._call_player(f"{LABEL}：自动寻路卡住了，试过都不动，已暂停。按继续接着推。")
        self.pause()

    def _call_player(self, message: str) -> None:
        """The state waits for the player: toast, sound and card (player_call)."""
        player_call.call(self, message)

    def _call_stalled(self, kind: Kind, waited: str) -> None:
        """Nothing moved on for long: call, press on (a change goes on by itself)."""
        self.info_set("状态", f"{waited}没有进展，等你看看")
        where = "请到桌面分身窗口里看看" if self._in_clone() else "请看一下游戏"
        self._call_player(
            f"{LABEL}：画面停在「{kind.value}」{waited}没有进展，{where}。有变化会自动接着推。"
        )

    def _in_clone(self) -> bool:
        """In the 桌面分身 nobody is at the game: every pause needs the player."""
        try:
            from src.utils import clone_desktop

            return clone_desktop.in_clone()
        except Exception:
            return False

    def _pause_on_spend(self, word: str) -> None:
        """「進商店頁面 他只是暫停」: nothing is pressed; 继续 goes on."""
        self.info_set("状态", "商店或花费页面，已暂停")
        if self._in_clone():
            # Player 2026-12-03: paused in the clone with nothing said.
            self._call_player(f"{LABEL}：画面上有「{word}」，自动暂停。请在桌面分身窗口里处理，再按继续接着推。")
        else:
            self.log_info(f"{LABEL}：画面上有「{word}」，自动暂停。按继续接着推。")
        self.pause()

    def _pause_on_home(self, from_story: bool = False) -> None:
        """「偵測回主頁 就自動暫停」: nothing is pressed on 主页; 继续 goes on.
        Started (or 继续 pressed) on 主页 itself: call the player and say that
        the story comes first.  YES-BD2 #226: 开始 and 继续 eight times there in
        12 minutes, 「按继续接着推」 was all it said."""
        in_clone = self._in_clone()
        self.info_set("状态", "回到主页，已暂停" if from_story else "还在主页，请先进到剧情，再按继续")
        if from_story and not in_clone:
            self.log_info(f"{LABEL}：看到主页，自动暂停。进到剧情后，按继续接着推。")
        elif from_story:
            # The clone's game always opens on 主页 (player 2026-12-03: it sat
            # there unannounced); the player goes into the story there.
            self._call_player(f"{LABEL}：看到主页，自动暂停。请在桌面分身窗口里进到剧情，再按继续接着推。")
        else:
            player_fix.say(self, "还在主页，推剧情不会自己选卡带", "请先在游戏里进到要推的剧情，再按「继续」")
            where = "在桌面分身窗口里" if in_clone else "在游戏里"
            self._call_player(f"{LABEL}：还在主页，已暂停。请先{where}进到要推的剧情，再按「继续」。")
        self.pause()
