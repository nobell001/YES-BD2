"""格鲁Talk (Leo 2026-12-22 「每日再多一個格魯talk 就是要點左上角對話那邊 每天
可以邀約三次 還沒有對話過的要去餐廳找 然後就可以聊天」, 「每天只能聊三次所有
角色共用」).

主页 → 格鲁Talk (top left) → the chats with a blue 「1」: every question has an
answer bar to press; an episode's event (「進行相遇事件」) spends one of the 3
free 相遇 of the day, shared by all characters, its story is skipped, its
reward and CG page closed.  「EPn. 对话结束」 ends an episode; the next one only
comes after the window is closed and opened again.  With 相遇 left and nothing
new to read, a contact not met yet is looked for in 格鲁菲餐厅 (「有緣之客」 with
the pink bubble); meeting her costs no 相遇 and starts her first chat.

The game keeps every character's progress itself (13 episodes each), so
nothing is remembered here: a character half way through has the new message,
and one not met yet is only fetched when nobody has.

After the chats the regulars are looked at too (Leo 2026-12-24 「格魯talk 的
時候剛好常客滿就領鑽石」): 餐厅 → 常客笔记, 「全部获得」 pressed when it is lit
(live 2K 繁中 2026-12-24: three full, 300 钻石, no 圣石).
Nothing outside 餐厅 is known to say a regular is full, so 餐厅 is entered once
per run for it.  A miss there is only noted, the talks stay done.

A character's gift is a card in her chat with 「领取礼物」 and no answer bar (a
player's 简中 picture 2026-12-25: MAX, still 「1」 unread; the run stood there
70 s, failed, and never reached the two unread rows under her).  It is pressed;
what comes up after it was never seen, so anything over the window is only
tapped on the title bar or closed with Esc.  A character whose chat stands
still twice, or whose event cannot be started any more, is left out and the
next unread one is opened.

「0 +3」 beside the count: 0 free ones and 3 bought with 钻石/装饰币 (the game's
own help).  Both are used (Leo 2026-12-25 「0+3也要去消耗」).  The game does not
take bought ones for a character of 「全新缘分」 (its help), so with only those
left nobody new is looked for.

Never pressed: 「主画面设定」 on the CG page (changes 主页's picture), 「重播相遇
事件」.  An event is only confirmed on a dialog that says how many times are
left (1 or more) and names no price.

「＋」 beside the count buys more 相遇, 3 a day at most.  Only when the player
turned 用装饰币补充次数 on (Leo 2026-12-28 「格魯talk加一個用家具幣補充次數的功能」
「讓玩家選擇要不要補充」「預設三次」), only with 装饰币 (「絕對不要按到鑽石」): the
game has two buttons of the same shape side by side, 钻石 left and 装饰币 right,
so the one to press is told by the picture on it, twice, never by its side
(refill.py).  One is bought at a time, and only while somebody can use it:
the game names the costume bought ones do not work for.

Whole flow recorded on the 繁中 2K clone 2026-12-22; reading in
glu_talk/screen.py.  Not seen live: the 简中 client's words, a question with
two answers (the first is pressed), the guest not being in.
"""

from __future__ import annotations

from qfluentwidgets import FluentIcon

from src.tasks import run_report
from src.tasks.BaseBD2Task import KEY_TAP_SECONDS
from src.tasks.claim_page import CLAIM_GREY, CLAIM_NO_BUTTON, ClaimButton
from src.tasks.glu_talk import screen
from src.tasks.glu_talk.refill import REFILL_COUNT_KEY, REFILL_ON_KEY, REFILL_OPTIONS, RefillMixin
from src.tasks.RewardClaimTasks import _ClaimTaskBase
from src.utils import cartridge_collection as collection
from src.utils import game_day_login
from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.utils.press_confirm import wait_for
from src.utils.wait_limits import STUCK_SECONDS

LABEL = "格鲁Talk"
DINER_LABEL = "格鲁菲餐厅"
REGULARS_LABEL = "常客笔记"
COLLECTION_LABEL = "游戏卡珍藏集"
HOME, DINER = "主页", "餐厅"
KEY_F2, KEY_ENTER = 0x71, 0x0D

# The window opens in about 1 s on 主页 and 2 s in 餐厅.
WINDOW_SECONDS = 6.0
OPEN_ATTEMPTS = 3
# Chats of one run: 3 events + the chat after a first meeting, twice that for
# chats that had to be opened again.
MAX_CHATS = 12
# With 相遇 left and nothing new: closed and opened again this many times
# (her next message came within 3 s of opening).
REOPEN_LOOKS = 2
NEW_MESSAGE_SECONDS = 4.0
MAX_MEETINGS = 2
# Characters whose chat stood still twice (about 70 s each) before giving up.
MAX_STUCK = 2
GIFT_CLOSE_ATTEMPTS = 4
LIST_SCROLLS = 6
# One chat: about 1 minute live, a question every 2-10 s.
CHAT_MAX_SECONDS = 300.0
# 「EPn. 对话结束」 still the last line this long: the episode is over.  Longer
# while a blue 「1」 is on the list: an old end line shows until her new
# message comes.
END_HOLD_SECONDS = 1.0
END_HOLD_UNREAD_SECONDS = 6.0
STORY_START_SECONDS = 10.0
STORY_MAX_SECONDS = 60.0
SKIP_ASK_SECONDS = 3.0
# F2 and 跳过 each pressed twice for nothing.
BACK_AFTER_ASKS = 4
GUEST_LOOK_SECONDS = 5.0
SHELF_SCROLLS = 3
BOOK_SECONDS = 5.0

ENDED, NO_TIMES, STUCK = "ended", "no_times", "stuck"


class GluTalkTask(RefillMixin, _ClaimTaskBase):
    claim_log_name = "glu_talk"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "格鲁Talk"
        self.description = (
            "主页左上角的格鲁Talk：用完每天 3 次免费相遇（所有角色共用），自动回讯息、跳过剧情；"
            "先聊完聊到一半的角色，都没有新讯息时去格鲁菲餐厅找还没认识的角色。"
            "聊完再去餐厅看常客笔记，有常客来访满 3 次就领每位 100 钻石。不会花钻石买次数。"
        )
        self.default_config.update({REFILL_ON_KEY: False, REFILL_COUNT_KEY: REFILL_OPTIONS[-1]})
        self.config_type.update(
            {
                REFILL_ON_KEY: {"sub_configs": {True: [REFILL_COUNT_KEY]}},
                REFILL_COUNT_KEY: {"type": "drop_down", "options": list(REFILL_OPTIONS)},
            }
        )
        self.config_description.update(
            {
                REFILL_ON_KEY: (
                    "免费的 3 次用完后，还有角色能继续聊时，用装饰币补充相遇次数再接着聊。"
                    "只按装饰币的按钮，认不清楚就不补充，绝不花钻石。"
                ),
                REFILL_COUNT_KEY: "游戏每天最多补充 3 次，手动补充的也算在内。",
            }
        )
        self.icon = FluentIcon.CHAT

    # -- flow -----------------------------------------------------------------------

    def run_claim(self) -> bool:
        self._where = HOME
        self._events = 0
        self._met = 0
        self._free = None  # today's free 相遇 left, None: not read
        self._gifts = 0
        self._left_out: list[str] = []
        self._start_refills()
        if not self._open_window():
            return self._claim_fail(f"打开{LABEL}")
        done = self._talk_all()
        gifts = f"，领了 {self._gifts} 份礼物" if self._gifts else ""
        bought = f"，用装饰币补充 {self._refilled} 次" if self._refilled else ""
        self.info_set(f"{LABEL}结果", f"完成 {self._events} 次相遇事件，新认识 {self._met} 个角色{bought}{gifts}")
        self._claim_regulars()
        if not self._go_home():
            self._note_why("聊完后没回到主页")
            return self._claim_fail(f"{LABEL}返回主页")
        if not done:
            return self._claim_fail("聊天")
        return True

    def _talk_all(self) -> bool:
        """Until the day's 相遇 are used or nobody has anything to say."""
        reopened = 0
        stuck = 0  # characters given up
        stuck_name = None  # stood still once, tried again
        chats = 0
        fresh = False  # just closed and opened again: her message may be on its way
        while chats < MAX_CHATS:
            left = self._meetings_left()
            row = self._unread_row(wait=fresh and left != 0)
            if row is None and left == 0:
                refilled = self._refill()
                if refilled is False:
                    return False
                if refilled is None:
                    return self._used_up() and not stuck
                self._left_out = [name for name in self._left_out if name not in self._no_times]
                self._no_times = []
                reopened = 0
                if not self._reopen():
                    return False
                fresh = True
                continue
            if row is None and reopened < REOPEN_LOOKS:
                reopened += 1
                if not self._reopen():
                    return False
                fresh = True
                continue
            if row is None and left and self._free == 0:
                return self._finished(f"剩下的 {left} 次补充来的相遇，没有角色可以用") and not stuck
            if row is None:
                met = self._meet_new(left)
                if met is not True:
                    return met is None and not stuck
                reopened = 0
                continue
            reopened = 0
            chats += 1
            self.info_set("当前阶段", f"{LABEL}：聊天（第{chats}段）")
            name = self._row_name(self.capture_frame(), row)
            outcome = self._chat(row, name)
            if outcome == NO_TIMES:
                # Others may still have a gift or a chat that needs no 相遇.
                self.log_info(f"{LABEL}：「{name}」的相遇事件没有次数可用，看别的角色。")
                self._left_out.append(name)
                self._no_times.append(name)
            elif outcome == STUCK and stuck_name != name:
                stuck_name = name
                self.log_info(f"{LABEL}：聊天停住了，关掉重开再试一次。")
            elif outcome == STUCK:
                stuck += 1
                if stuck >= MAX_STUCK:
                    return False
                self.log_info(f"{LABEL}：「{name}」又停住了，换下一个有新讯息的角色。")
                self._left_out.append(name)
            if not self._reopen():
                return False
            fresh = True
        self.log_info(f"{LABEL}：已经聊了 {MAX_CHATS} 段，今天先到这里。")
        return not stuck

    def _finished(self, why: str, used_up: bool = False) -> bool:
        self.log_info(f"{LABEL}：{why}（这次做了 {self._events} 次相遇事件）。")
        if not self._events and used_up:
            run_report.add_current_note(why)
        elif not self._events:
            run_report.add_skip_note(why)
        return True

    def _used_up(self) -> bool:
        if not self._events and game_day_login.on_old_day():
            self._note_why(f"今日剩余相遇显示 0：{game_day_login.OLD_DAY_WHY}")
            return False
        return self._finished("今天的免费相遇已经用完", used_up=True)

    # -- window ---------------------------------------------------------------------

    def _window_open(self) -> bool:
        return screen.window_lit(self.capture_frame())

    def _wait(self, check, seconds: float):
        return wait_for(check, seconds, sleep=self.sleep, poll=0.4)

    def _entry_point(self) -> tuple[int, int]:
        if self._where == DINER:
            return screen.DINER_TALK_POINT
        boxes = self._reference_boxes(self.capture_frame(), screen.HOME_ENTRY_ROI, f"主页{LABEL}入口")
        point = screen.entry_point(boxes)
        if point is None:
            self.log_info(f"{LABEL}：主页左上角没读到「{LABEL}」，按量到的位置。")
            return screen.HOME_ENTRY_POINT
        return point

    def _open_window(self) -> bool:
        if self._window_open():
            return True
        if self._where == HOME and not self._ensure_home():
            return False
        for attempt in range(1, OPEN_ATTEMPTS + 1):
            self.info_set("当前阶段", f"打开{LABEL}（第{attempt}次点击）")
            point = self._entry_point()
            self._click_reference(*point, after_sleep=0.8)  # 不用确认：下一行看窗口，没开再点
            if self._wait(self._window_open, WINDOW_SECONDS):
                return True
            self.log_info(f"{LABEL}：点了没看到窗口。")
            if self._where == HOME:
                if not self._wait_for_home_confirmation(f"{LABEL}重试前主页确认", timeout=2.0):
                    break
                self._clear_home_popup(LABEL)
        if self._wait(self._window_open, WINDOW_SECONDS):
            return True
        self._note_why(f"点了{self._where}左上角的{LABEL}，没看到它的窗口")
        self._save_flow_diagnostic("glu_talk_open_failed")
        return False

    def _ensure_home(self) -> bool:
        if self._wait_for_home_confirmation(f"{LABEL}入口前主页确认", timeout=3.0):
            return True
        from src.tasks.recovery import recover_to_home

        self.log_info(f"{LABEL}：不在主页，先返回主页。")
        if recover_to_home(self) and self._wait_for_home_confirmation(f"{LABEL}入口前主页确认", timeout=3.0):
            return True
        self._note_why(f"不在主页，也没能回到主页，所以没点{LABEL}")
        return False

    def _close_window(self) -> bool:
        if not self._window_open():
            return True
        closed = self.press_and_confirm(
            f"关闭{LABEL}",
            lambda: self._click_reference(*screen.CLOSE_POINT, after_sleep=0.6),
            lambda: not self._window_open(),
            patient=False,
            second_at=0.0,
            still_before=self._window_open,
        )
        if not closed and self._window_open():
            self.tap_escape(after_sleep=1.0)
        return not self._window_open()

    def _reopen(self) -> bool:
        """The next episode only comes after closing and opening the window."""
        if not self._close_window():
            self._note_why(f"{LABEL}的窗口关不掉")
            self._save_flow_diagnostic("glu_talk_close_failed")
            return False
        return self._open_window()

    def _go_home(self) -> bool:
        self.info_set("当前阶段", f"{LABEL}：返回主页")
        self._close_window()
        if self._where == HOME and self._wait_for_home_confirmation(f"{LABEL}返回主页", timeout=5.0):
            return True
        from src.tasks.recovery import recover_to_home

        if not recover_to_home(self):
            return False
        self._where = HOME
        return True

    # -- lists ----------------------------------------------------------------------

    def _meetings_left(self) -> int | None:
        """The 相遇 left, bought ones included; ``_free``: the free ones."""

        def read():
            frame = self.capture_frame()
            bought_shown = screen.bought_shown(frame)
            digit = screen.joined(self._reference_boxes(frame, screen.COUNT_DIGIT_ROI, "剩余相遇数字"))
            header = screen.joined(self._reference_boxes(frame, screen.COUNT_ROI, "今日剩余相遇"))
            if bought_shown:
                free = screen.joined(self._reference_boxes(frame, screen.FREE_DIGIT_ROI, "免费相遇数字"))
                return screen.free_and_bought(free, digit, header)
            left = screen.meetings_left(digit, header)
            return None if left is None else (left, 0)

        found = self._wait(read, 2.0)
        self._free = found[0] if found else None
        left = sum(found) if found else None
        self.info_set("今日剩余相遇", "-" if left is None else f"{found[0]}+{found[1]}" if found[1] else left)
        if left is None:
            # Not a reason to stop: the event's own dialog says the number again.
            self.log_info(f"{LABEL}：没读到今日剩余相遇，继续看有没有新讯息。")
        return left

    def _chats_shown(self, frame=None) -> bool:
        frame = self.capture_frame() if frame is None else frame
        if screen.chats_tab_lit(frame):
            return True
        text = screen.joined(self._reference_boxes(frame, screen.UNREAD_ROI, "未读讯息"))
        return screen.UNREAD_WORD in text

    def _contacts_shown(self) -> bool:
        return screen.contacts_tab_lit(self.capture_frame())

    def _show_tab(self, name: str, point: tuple[int, int], shown) -> bool:
        if shown():
            return True
        return bool(
            self.press_and_confirm(
                f"{LABEL}{name}分页",
                lambda: self._click_reference(*point, after_sleep=0.6),
                shown,
                eager=True,
                still_before=self._window_open,
            )
        )

    def _unread_row(self, wait: bool = False) -> int | None:
        """The first chat row with a blue 「1」 whose character was not left out;
        ``wait``: her next message may still be on its way."""
        if not self._show_tab("对话", screen.CHATS_TAB_POINT, self._chats_shown):
            self.log_info(f"{LABEL}：没切到对话分页，照样看有没有新讯息。")
        rows = self._wait(
            lambda: self._rows_to_open(self.capture_frame()), NEW_MESSAGE_SECONDS if wait else 1.5
        )
        if rows:
            return rows[0]
        count = screen.unread_count(
            screen.joined(self._reference_boxes(self.capture_frame(), screen.UNREAD_ROI, "未读讯息"))
        )
        self.info_set("未读讯息", "-" if count is None else count)
        if not count or count <= len(self._left_out):
            return None
        for step in range(1, LIST_SCROLLS + 1):
            self.info_set("当前阶段", f"{LABEL}：往下找有新讯息的角色（第{step}次）")
            self.scroll_client(screen.LIST_SCROLL_POINT, -1, count=3, interval=0.05, after_sleep=0.8)
            rows = self._rows_to_open(self.capture_frame())
            if rows:
                return rows[0]
        self.log_info(f"{LABEL}：上面写着未读 {count}，列表里没找到有蓝色数字的角色。")
        return None

    def _row_name(self, frame, row: int) -> str:
        """The character's name on chat row ``row``; its place when unread."""
        text = screen.joined(self._reference_boxes(frame, screen.row_name_roi(row), "角色名字"))
        return text.removesuffix("max") or f"y{row}"

    def _rows_to_open(self, frame) -> list[int]:
        rows = screen.unread_rows(frame)
        if not self._left_out:
            return rows
        return [row for row in rows if not screen.name_in(self._row_name(frame, row), self._left_out)]

    # -- one chat -------------------------------------------------------------------

    def _chat(self, row: int, name: str = "") -> str:
        """Answer until the episode ends (ENDED), its event needs a 相遇 that is
        not left (NO_TIMES), or nothing moves any more (STUCK)."""

        def open_row():
            self._click_reference(screen.ROW_X, row, after_sleep=1.0)  # 不用确认：下面没看到讯息会再点

        open_row()
        started = monotonic()
        quiet = 0
        self._gift_taken = False
        while monotonic() - started < CHAT_MAX_SECONDS:  # 自己等：每轮看回答、相遇事件、结束，各自处理
            before = self._region_thumbs(self.capture_frame(), (screen.PANE_ROI,))
            step = self._wait(self._chat_step, STUCK_SECONDS)
            if step is None:
                if self._thumbs_changed(before, self._region_thumbs(self.capture_frame(), (screen.PANE_ROI,))):
                    continue  # still writing
                if self._gift_taken:
                    self.log_info(f"{LABEL}：礼物领完了，后面没有新讯息。")
                    return ENDED
                quiet += 1
                if quiet == 1:
                    self.scroll_client(screen.PANE_SCROLL_POINT, -1, count=5, interval=0.05, after_sleep=0.8)
                    continue
                if quiet == 2:
                    self.log_info(f"{LABEL}：对话没有动静，再点一次这个角色。")
                    open_row()
                    continue
                break
            kind, what = step
            if kind == "end":
                self.log_info(f"{LABEL}：这一段聊完了。")
                return ENDED
            if kind == "answer":
                if self._answer(what):
                    quiet = 0
                else:
                    quiet += 1
                    if quiet >= 3:
                        break
                continue
            if kind == "gift":
                if self._take_gift(what):
                    quiet = 0
                    continue
                break
            if kind == "event":
                if self._meetings_left() == 0:
                    return NO_TIMES  # pressing it now could only offer to buy more
                outcome = self._do_event(what)
                if outcome != ENDED:
                    return outcome
                quiet = 0
                continue
            # A story, its reward or the CG page came up on its own.
            if not self._pass_story(self._window_open, started=True):
                return STUCK
            quiet = 0
        who = f"「{name}」的" if name else ""
        self._note_why(f"{who}对话停住了，没有出现可以按的回答，也没有「对话结束」")
        self._save_flow_diagnostic("glu_talk_chat_failed")
        return STUCK

    def _pane(self, frame) -> list:
        return self._reference_boxes(frame, screen.PANE_ROI, f"{LABEL}对话")

    def _chat_step(self):
        """What the chat asks for now: ("answer", point), ("event", box),
        ("gift", box), ("end", None), ("story", kind) or None."""
        frame = self.capture_frame()
        if not screen.window_lit(frame):
            kind = self._scene(frame)
            return ("story", kind) if kind and kind != screen.SCENE_EVENT else None
        bars = screen.answer_bars(frame)
        if bars:
            return "answer", bars[0]
        boxes = self._pane(frame)
        button = screen.event_button(boxes)
        if button is not None:
            return "event", button
        point = screen.answer_point(frame, boxes)
        if point is not None:
            return "answer", point
        gift = None if self._gift_taken else screen.gift_button(boxes)
        if gift is not None:
            return "gift", gift
        if screen.chat_ended(boxes) and self._end_holds(frame):
            return "end", None
        return None

    def _end_holds(self, frame) -> bool:
        """The end line stays: no new message pushes it up."""
        hold = END_HOLD_UNREAD_SECONDS if screen.unread_rows(frame) else END_HOLD_SECONDS
        before = self._region_thumbs(frame, (screen.PANE_ROI,))
        moved = self._wait(
            lambda: self._thumbs_changed(before, self._region_thumbs(self.capture_frame(), (screen.PANE_ROI,))),
            hold,
        )
        return not moved

    def _answer(self, point: tuple[int, int]) -> bool:
        """Press the answer at ``point``.  Two answers in a row: the next one
        comes up in the same place at once (live 2K 2026-12-23), so the press
        counts when the chat above it moved on, not only when no answer is
        left."""
        above = (screen.above_answer(point[1]),)
        before = self._region_thumbs(self.capture_frame(), above)

        def same_question() -> bool:
            frame = self.capture_frame()
            if not screen.window_lit(frame):
                return False
            now = screen.answer_point(frame, self._pane(frame))
            return (
                now is not None
                and abs(now[1] - point[1]) <= screen.SAME_ANSWER_DY
                and not self._thumbs_changed(before, self._region_thumbs(frame, above))
            )

        return bool(
            self.press_and_confirm(
                f"{LABEL}回答",
                lambda: self._click_reference(*point, after_sleep=0.6),
                lambda: not same_question(),
                still_before=same_question,
            )
        )

    # -- a gift ------------------------------------------------------------------------

    def _take_gift(self, button) -> bool:
        """Press 「领取礼物」 and get back to the chat.  What the game shows then
        was not seen: with the window covered, only its title bar is tapped,
        then Esc; never a button of what came up."""

        def waiting() -> bool:
            frame = self.capture_frame()
            return screen.window_lit(frame) and screen.gift_button(self._pane(frame)) is not None

        self.info_set("当前阶段", f"{LABEL}：领取礼物")
        self.log_info(f"{LABEL}：对话里有礼物，按「领取礼物」。")
        pressed = self.press_and_confirm(
            "领取礼物",
            lambda: self._click_reference_box(button, after_sleep=0.8),
            lambda: not waiting(),
            still_before=waiting,
        )
        if not pressed:
            self._note_why("按了「领取礼物」没有反应")
            self._save_flow_diagnostic("glu_talk_gift_failed")
            return False
        self._gift_taken = True
        self._gifts += 1
        for attempt in range(GIFT_CLOSE_ATTEMPTS):
            # The reward can come a moment after the press.
            if not self._wait(lambda: not self._window_open(), 1.5):
                return True
            if self._scene() in (screen.SCENE_SKIP, screen.SCENE_CG):
                return True  # the chat's own loop passes these
            boxes = self._dialog_boxes()
            if attempt == GIFT_CLOSE_ATTEMPTS - 1 or screen.has_buttons(boxes) or screen.costs_something(boxes):
                self.tap_escape(after_sleep=1.0)
            else:
                self._click_reference(*screen.REWARD_TAP_POINT, after_sleep=1.0)  # 不用确认：下一轮看窗口还盖着没有
        if self._window_open():
            return True
        self._note_why("按了「领取礼物」，后面的画面关不掉")
        self._save_flow_diagnostic("glu_talk_gift_failed")
        return False

    # -- the event ------------------------------------------------------------------

    def _dialog_boxes(self, frame=None) -> list:
        frame = self.capture_frame() if frame is None else frame
        return self._reference_boxes(frame, screen.DIALOG_ROI, f"{LABEL}弹窗")

    def _scene(self, frame=None) -> str:
        frame = self.capture_frame() if frame is None else frame
        if screen.window_lit(frame):
            return screen.SCENE_WINDOW
        kind = screen.dialog_scene(self._dialog_boxes(frame))
        if kind:
            return kind
        banner = screen.joined(self._reference_boxes(frame, screen.CG_BANNER_ROI, "好感度动画"))
        kind = screen.dialog_scene([], banner)
        if kind:
            return kind
        # A page whose banner is not known: its button is the same on all of them.
        button = screen.joined(self._reference_boxes(frame, screen.CG_BUTTON_ROI, "好感度动画按钮"))
        return screen.dialog_scene([], "", button)

    def _event_dialog(self) -> list | None:
        """The open event dialog's text boxes, None when it is not open."""
        frame = self.capture_frame()
        if screen.window_lit(frame):
            return None
        boxes = self._dialog_boxes(frame)
        return boxes if screen.dialog_scene(boxes) == screen.SCENE_EVENT else None

    def _do_event(self, button) -> str:
        self.info_set("当前阶段", f"{LABEL}：进行相遇事件")
        self.press_and_confirm(
            "进行相遇事件",
            lambda: self._click_reference_box(button, after_sleep=0.6),
            lambda: not self._window_open(),
            patient=False,
            still_before=self._window_open,
        )
        boxes = self._wait(self._event_dialog, 3.0)
        if not boxes and self._free == 0:
            # 「全新缘分」 does not take the bought ones; how the game says so was not seen.
            text = self._boxes_text(self._dialog_boxes())
            self.log_info(f"{LABEL}：只剩补充来的次数，没有出现相遇的确认框（{text[:80] or '没读到字'}）。")
            self._save_flow_diagnostic("glu_talk_bought_refused")
            if not self._window_open():
                self.tap_escape(after_sleep=0.8)
            return NO_TIMES
        if not boxes:
            return self._refuse_dialog()
        times = screen.event_times(boxes)
        self.info_set("可进行次数", times)
        if screen.costs_something(boxes):
            return self._refuse_dialog()
        if not times:
            self._cancel_dialog()
            return NO_TIMES
        confirm = next((box for box in boxes if screen.text_of(box) in ("确认", "确定")), None)
        point = screen.centre(confirm) if confirm is not None else screen.EVENT_CONFIRM_POINT
        started = self.press_and_confirm(
            "相遇事件确认",
            lambda: self._click_reference(*point, after_sleep=0.6),
            lambda: self._event_dialog() is None and not self._window_open(),
            still_before=lambda: self._event_dialog() is not None,
        )
        if not started or not self._pass_story(self._window_open):
            self._note_why("按了「进行相遇事件」，没有回到对话")
            self._save_flow_diagnostic("glu_talk_event_failed")
            return STUCK
        self._events += 1
        self.log_info(f"{LABEL}：完成第 {self._events} 次相遇事件。")
        return ENDED

    def _cancel_dialog(self) -> None:
        self._click_reference(*screen.EVENT_CANCEL_POINT, after_sleep=0.8)  # 不用确认：下面没关掉再按 Esc
        if not self._window_open():
            self.tap_escape(after_sleep=0.8)

    def _refuse_dialog(self) -> str:
        """Not the dialog that was expected, or one that names a price: only
        Esc, never its buttons (one of them may be the paid one)."""
        text = self._boxes_text(self._dialog_boxes())
        self._note_why("按了「进行相遇事件」，出现的不是免费相遇的确认框，没有按确认")
        self.log_info(f"{LABEL}：确认框认不出或带价格（{text[:80] or '没读到字'}），不按，关掉。")
        self._save_flow_diagnostic("glu_talk_dialog_failed")
        if not self._window_open():
            self.tap_escape(after_sleep=0.8)
        return STUCK

    # -- story, reward, CG ------------------------------------------------------------

    def _pass_story(self, back, started: bool = False) -> bool:
        """Skip the story, close its reward and the CG page, until ``back()``
        (the window, or 餐厅 after a first meeting).  ``back`` only counts
        once something of the story was seen (``started``)."""
        begin = monotonic()
        asked_at = None
        asks = 0
        cg_presses = 0
        while monotonic() - begin < STORY_MAX_SECONDS:  # 自己等：每轮看跳过框、奖励、动画、回到原画面
            frame = self.capture_frame()
            kind = self._scene(frame)
            if kind == screen.SCENE_SKIP:
                started = True
                self._confirm_skip()
                continue
            if kind == screen.SCENE_REWARD:
                started = True
                self._close_reward_popup()
                continue
            if kind == screen.SCENE_CG:
                started = True
                self._leave_cg(cg_presses)
                cg_presses += 1
                continue
            if kind == screen.SCENE_WINDOW or back():
                if started and back():
                    # The reward can come a moment after the page is back.
                    self.sleep(1.2)
                    if self._scene() in ("", screen.SCENE_WINDOW) and back():
                        return True
                    continue
                if monotonic() - begin >= STORY_START_SECONDS:
                    self.log_info(f"{LABEL}：等了 {STORY_START_SECONDS:.0f} 秒剧情没有开始。")
                    return False
                self.sleep(0.4)
                continue
            if asked_at is not None and monotonic() - asked_at < SKIP_ASK_SECONDS:
                self.sleep(0.4)
                continue
            if monotonic() - begin < 1.0:
                self.sleep(0.4)  # the screen is still turning to the story
                continue
            # Neither moved it: a page of its own with a back arrow (#187: 60 s
            # on 「获得心契之约！」, one press of the arrow left it).
            if asks >= BACK_AFTER_ASKS and asks % 2 == 0 and self._back_arrow_shown(frame):
                self.log_info(f"{LABEL}：跳过没有用，画面左上有返回箭头，点它。")
                self._click_reference(*screen.CG_BACK_POINT, after_sleep=1.0)  # 不用确认：下一轮看画面
                asks += 1
                asked_at = monotonic()
                continue
            # The story (or its fade): F2, then the button it stands for.
            if asks % 2 == 0 and self._send_game_key(KEY_F2, KEY_TAP_SECONDS):
                self.log_info(f"{LABEL}：剧情播放中，按 F2 跳过。")
            else:
                self.log_info(f"{LABEL}：点右上的跳过。")
                self._click_reference(*screen.SKIP_BUTTON_POINT, after_sleep=0.4)  # 不用确认：下一轮看跳过框
            asks += 1
            asked_at = monotonic()
        self.log_info(f"{LABEL}：剧情 {STORY_MAX_SECONDS:.0f} 秒没跳过。")
        return False

    def _back_arrow_shown(self, frame) -> bool:
        from src.tasks.map_trade.vision import Vision
        from src.tasks.recovery import back_arrow_shown

        return back_arrow_shown(Vision(self), frame)

    def _confirm_skip(self) -> None:
        def shown() -> bool:
            return screen.dialog_scene(self._dialog_boxes()) == screen.SCENE_SKIP

        if self._send_game_key(KEY_ENTER, KEY_TAP_SECONDS) and self._wait(lambda: not shown(), 2.0):
            return
        self.log_info(f"{LABEL}：Enter 没按掉跳过框，改点确认。")
        self._click_reference(*screen.SKIP_CONFIRM_POINT, after_sleep=1.0)  # 不用确认：下一轮看跳过框还在不在

    def _close_reward_popup(self) -> None:
        def shown() -> bool:
            return screen.dialog_scene(self._dialog_boxes()) == screen.SCENE_REWARD

        self.log_info(f"{LABEL}：关闭好感度奖励。")
        closed = self.press_and_confirm(
            "好感度奖励",
            lambda: self._click_reference(*screen.REWARD_TAP_POINT, after_sleep=0.8),
            lambda: not shown(),
            patient=False,
            second_at=0.0,
            still_before=shown,
        )
        if not closed and shown():
            self.tap_escape(after_sleep=0.8)

    def _leave_cg(self, presses: int) -> None:
        """The CG page's own back arrow, top left (it comes about 3 s after
        the page); a tap on the picture does nothing."""
        self.sleep(1.0)
        if presses and presses % 3 == 0:
            self.log_info(f"{LABEL}：返回箭头没关掉好感度动画，按 Esc。")
            self.tap_escape(after_sleep=1.0)
            return
        self.log_info(f"{LABEL}：离开好感度动画。")
        self._click_reference(*screen.CG_BACK_POINT, after_sleep=1.0)  # 不用确认：_pass_story 下一轮还是动画就再按

    # -- someone new, in 格鲁菲餐厅 ------------------------------------------------------

    def _meet_new(self, left: int | None) -> bool | None:
        """True: met someone, the window is open again; None: nobody to meet
        (a normal end); False: failed."""
        names = self._unmet_names()
        rest = "" if left is None else f"（今天还剩 {left} 次）"
        if not names:
            self._finished(f"没有角色有新讯息，也没有还没认识的角色{rest}")
            return None
        if self._met >= MAX_MEETINGS:
            self._finished(f"今天已经新认识 {self._met} 个角色{rest}")
            return None
        self.log_info(f"{LABEL}：还没认识 {'、'.join(names[:3])}，去格鲁菲餐厅找。")
        if self._where != DINER and not self._enter_diner():
            return False
        if not self._close_window():
            self._note_why(f"{LABEL}的窗口关不掉")
            return False
        if not self._wait(lambda: screen.guest_bubble(self.capture_frame()), GUEST_LOOK_SECONDS):
            self._finished(f"还没认识的「{names[0]}」现在不在格鲁菲餐厅，要等角色来访{rest}")
            return None
        self.info_set("当前阶段", f"{LABEL}：认识新角色")
        self._sleep_after_recognition()
        went = self.press_and_confirm(
            "有缘之客",
            lambda: self._click_reference(*screen.GUEST_POINT, after_sleep=1.0),
            lambda: not self._in_diner() or not screen.guest_bubble(self.capture_frame()),
            still_before=lambda: self._in_diner() and screen.guest_bubble(self.capture_frame()),
        )
        if not went or not self._pass_story(self._in_diner):
            self._note_why("点了格鲁菲餐厅左上角的「有缘之客」，没看完初次相遇的剧情")
            self._save_flow_diagnostic("glu_talk_meeting_failed")
            return False
        self._met += 1
        self.log_info(f"{LABEL}：新认识了 1 个角色。")
        self._release_camera()
        return self._open_window()

    def _unmet_names(self) -> list[str]:
        """Contacts not met yet, from the list's top (「全新缘分」 comes first)."""
        if not self._show_tab("联络人", screen.CONTACTS_TAB_POINT, self._contacts_shown):
            self.log_info(f"{LABEL}：没切到联络人分页，看不到有没有还没认识的角色。")
            return []
        self.scroll_client(screen.LIST_SCROLL_POINT, 1, count=12, interval=0.05, after_sleep=0.8)

        def look() -> list[str]:
            frame = self.capture_frame()
            return screen.unmet_names(frame, self._reference_boxes(frame, screen.CONTACTS_ROI, "有缘列表"))

        first = look()
        if not first:
            return []
        self.sleep(0.5)
        return look()  # a list still being drawn has no hearts yet

    def _in_diner(self) -> bool:
        frame = self.capture_frame()
        return self._title_visible(frame, screen.DINER_TITLE, DINER_LABEL) and not screen.window_lit(frame)

    def _enter_diner(self) -> bool:
        """主页 → 卡带机 → 游戏卡珍藏集 → 生活游戏卡带's GLUPY DINER → 餐厅."""
        if not self._go_home():
            self._note_why("去格鲁菲餐厅前没回到主页")
            return False
        titles = collection.COLLECTION_TITLE_PATTERNS
        if not self._open_page_from_home(COLLECTION_LABEL, collection.HOME_CARTRIDGE_MACHINE_POINT, titles):
            self.log_info(f"{LABEL}：点了主页卡带机没看到{COLLECTION_LABEL}，改按快捷键 P。")
            at_home = self._wait_for_home_confirmation(f"{LABEL}按 P 前主页确认", timeout=3.0)
            if not (
                at_home
                and self.tap_key(collection.COLLECTION_KEY)
                and self._wait_for_title(COLLECTION_LABEL, titles)
            ):
                return False
            self._why = ""  # the key did it: the click's miss is no reason any more
        point = self._diner_card()
        if point is None:
            self._note_why(f"{COLLECTION_LABEL}里没找到「生活游戏卡带」那一排的格鲁菲餐厅")
            self._save_flow_diagnostic("glu_talk_diner_card_failed")
            return False
        self.info_set("当前阶段", f"{LABEL}：进格鲁菲餐厅")
        entered = self.press_and_confirm(
            "格鲁菲餐厅卡带",
            lambda: self._click_reference(*point, after_sleep=1.0),
            lambda: not self._title_visible(self.capture_frame(), titles, COLLECTION_LABEL),
            still_before=lambda: self._title_visible(self.capture_frame(), titles, COLLECTION_LABEL),
        )
        if not entered or not self._wait_for_title(DINER_LABEL, screen.DINER_TITLE):
            self._note_why("点了格鲁菲餐厅的卡带，没进到餐厅")
            return False
        self._where = DINER
        return True

    # -- the regulars' rewards, in 格鲁菲餐厅 ------------------------------------------

    def _claim_regulars(self) -> None:
        """常客笔记: take what the regulars at 3/3 visits left.  Never fails the
        task: a miss is noted with its reason, the talks are done."""
        talk_why, self._why = self._why, ""
        result = self._regulars_rewards()
        why, self._why = self._why, talk_why
        self.info_set(f"{REGULARS_LABEL}奖励", result or "没领到")
        if result:
            self.log_info(f"{REGULARS_LABEL}：{result}。")
            return
        why = why or f"没看到{REGULARS_LABEL}"
        self.log_warning(f"{REGULARS_LABEL}：这次没领到常客的奖励，{why}。")
        run_report.add_skip_note(f"没领到常客笔记的奖励：{why}")

    def _regulars_rewards(self) -> str:
        """What was done, or "" when it did not work (reason in ``_why``)."""
        self.info_set("当前阶段", f"去{DINER_LABEL}看{REGULARS_LABEL}")
        if self._where != DINER and not self._enter_diner():
            return ""
        if not self._close_window():
            self._note_why(f"{LABEL}的窗口关不掉")
            return ""
        self._sleep_after_recognition()
        opened = self.press_and_confirm(
            REGULARS_LABEL,
            lambda: self._click_reference(*screen.REGULARS_POINT, after_sleep=1.0),
            self._in_regulars_book,
            still_before=self._in_diner,
            timeout=BOOK_SECONDS,
        )
        if not opened:
            self._note_why(f"点了{DINER_LABEL}左上角的{REGULARS_LABEL}，没看到它的页面")
            self._save_flow_diagnostic("glu_talk_regulars_not_open")
            return ""
        button = ClaimButton(screen.REGULARS_CLAIM_ROI, screen.REGULARS_CLAIM_WORDS)
        done = self._claim_all(REGULARS_LABEL, button, screen.REGULARS_TITLE)
        outcome = self._claim_outcome
        self._leave_regulars_book()
        if not done:
            return ""
        if outcome == CLAIM_GREY:
            return "没有来访满 3 次的常客"
        if outcome == CLAIM_NO_BUTTON:
            self._note_why(f"{REGULARS_LABEL}页面上没读到「全部获得」")
            self._save_flow_diagnostic("glu_talk_regulars_no_button")
            return ""
        run_report.add_current_note("有常客来访满 3 次，钻石已领取（每位 100）")
        return "来访满 3 次的常客，钻石已领取"

    def _in_regulars_book(self) -> bool:
        frame = self.capture_frame()
        if self._title_visible(frame, screen.REGULARS_TITLE, REGULARS_LABEL):
            return True
        cards = screen.joined(self._reference_boxes(frame, screen.REGULARS_CARDS_ROI, f"{REGULARS_LABEL}卡片"))
        return any(word in cards for word in screen.REGULARS_WORDS)

    def _leave_regulars_book(self) -> None:
        """Back to 餐厅; whatever else is up is left to _go_home."""
        if self._in_regulars_book():
            self.press_and_confirm(
                f"{REGULARS_LABEL}返回",
                lambda: self._click_reference(*screen.REGULARS_BACK_POINT, after_sleep=0.8),
                lambda: not self._in_regulars_book(),
                still_before=self._in_regulars_book,
            )

    def _life_row(self):
        boxes = self._reference_boxes(self.capture_frame(), (0, 0, 1920, 1080), COLLECTION_LABEL)
        header = collection.find_row_header(boxes, collection.LIFE_ROW_PATTERNS, (1920, 1080))
        return None if header is None else (header, boxes)

    def _diner_card(self) -> tuple[int, int] | None:
        """GLUPY DINER on the shelf's last row: by its word, else the first card."""
        for step in range(SHELF_SCROLLS + 1):
            if step:
                self.scroll_client(
                    collection.COLLECTION_SCROLL_POINT, -collection.COLLECTION_SCROLL_NOTCHES, after_sleep=0.6
                )
            first = self._life_row()
            if first is None:
                continue
            self.sleep(0.3)
            second = self._life_row()
            if second is None or not collection.headers_agree(first[0], second[0]):
                continue
            header, boxes = second
            point = collection.row_card_point(header)
            if point is None:
                continue
            for box in boxes:
                x, y = screen.centre(box)
                word = screen.text_of(box).upper()
                if header.middle + 40 <= y <= header.middle + 260 and any(
                    name in word for name in screen.DINER_CARD_WORDS
                ):
                    return x, point[1]
            return point
        return None

    def _release_camera(self) -> None:
        """After a meeting the camera stays on her (「查看有缘之客」 with a ✕)."""

        def locked() -> bool:
            boxes = self._reference_boxes(self.capture_frame(), screen.GUEST_LOCK_ROI, "查看有缘之客")
            return screen.GUEST_LOCK_WORD in screen.joined(boxes)

        if locked():
            self.press_and_confirm(
                "放开镜头",
                lambda: self._click_reference(*screen.GUEST_LOCK_CLOSE_POINT, after_sleep=0.6),
                lambda: not locked(),
                eager=True,
                still_before=locked,
            )


__all__ = ["GluTalkTask"]
