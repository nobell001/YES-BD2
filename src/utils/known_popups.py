"""Popups the game shows on top of any page, closed the same way everywhere.

Reward overlays, 获得道具 dialogs and season reward pages appear whenever the
game decides (after a battle, at the first visit of the day, at a season
change), not only at the step that expects them.  Each task used to close the
ones it had met itself, so a popup that showed up one step early or late
stopped a different task (赛季奖励 after a 镜中之战 battle, #238).  BetterGI
does it once for every task; this module is that one place (Leo 2026-10-12,
「共用彈窗處理」).

``pick`` only ever chooses a harmless press:

- a 「点击画面即可返回」 style line: tapping it closes an overlay;
- 「关闭」;
- 「确认」 only while an info-only title (获得道具, 奖励已发放至背包...) is on
  the same frame, never a purchase or spend confirm;
- 「取消」 only when the caller allows it (the way home), never mid-task,
  where it could cancel a dialog the task itself opened; except on a
  settings panel no task ever opens (战场角色设置), which only a stray press
  opens and whose 取消 changes nothing;
- a tap on the info line of an overlay that has no button (赛季奖励);
- a tap on the blank spot beside the game's 公告 list, whose ✕ has no text
  (Leo 2026-11-23 「公告基本都長一樣的 你可以不要一直esc嗎」「應該也要有點旁邊
  的操作吧」「交叉來回也可以」); a tap first, Esc in turn while it stays;
- a tap on the dark backdrop left of a paid pass's 签到 panel (no ✕, no
  关闭; the only button on it is 购买, never pressed);
- 「离开」 on a field battle's result (VICTORY / DEFEAT), where Esc does
  nothing (src/utils/field_battle);
- 「返回」 on a lost battle's DEFEAT screen, on the way home only;
- 「点击继续」 (繁中 「繼續」) on the battle's 暂停 menu, never its 「关闭」,
  which is the 技能过场动画 (繁中 技能詮釋動畫) setting;
- 「取消」 on the 镜中之战 「重复战斗中断」 dialog (it asks whether to stop
  the background battles; 取消 keeps them going), and a tap beside its
  「重复战斗结果」 popup, which has no text button (2K 桌面分身 2026-12-10,
  src/utils/pvp_repeat);
- 「确认」 on a server notice that carries an error code and has no other
  button (「当前并非赛季。，error:100019」 over a 镜中之战 battle when the
  season settles, player report 2026-11-01 23:00; 「与伺服器连接中断。重新开始
  游戏（-6）」 when the connection drops, live 2026-11-06), or that says the
  network timed out (「網路請求超時請檢查網路連接狀態。」, no code);
- 「确认」 on the 「是否前往大厅？」 dialog, on the way home only (allow_cancel):
  it leaves the 抽抽乐 result page for the 抽抽乐 大厅, one step nearer home
  (see LOBBY_WORDS).

The game's quit dialog (Esc pressed on a top page) is recognised so the way
home cancels it and stops pressing Esc (Leo 2026-10-12 「這遊戲按沒幾下就會變成
問你要不要關閉遊戲」).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.utils import field_battle, pvp_repeat
from src.utils.ocr_utils import normalize_ocr_text

OVERLAY_DISMISS_KEYWORDS = (
    "点击画面即可返回",
    "点击画面返回",
    "点击任意位置",
    "点击空白处",
    "点击屏幕",
    "轻触画面",
)
# A "确认" button is only pressed when one of these reward titles is on screen.
REWARD_DIALOG_TITLES = ("获得道具", "获得奖励", "领取奖励", "奖励领取", "领取成功", "获得物品")
# Info-only dialogs whose 确认 just closes them.
CONFIRM_ONLY_TITLES = REWARD_DIALOG_TITLES + (
    "恭喜晋级",
    "段位下滑",
    "奖励已发放至背包",
    "奖励已通过邮件发放",
)
CONFIRM_TEXT = "确认"
CLOSE_TEXT = "关闭"
CANCEL_TEXT = "取消"
LOBBY_LABEL = "确认（前往大厅）"
# The quit dialog: one of these verbs next to 游戏 (exact wording not yet
# captured; any of them with 游戏 on a dialog that has 取消 is the quit one).
QUIT_VERBS = ("退出", "结束", "关闭", "离开")
QUIT_OBJECT = "游戏"
# Overlays with no button at all: a tap anywhere closes them.  魔兽追踪者赛季
# 奖励 shows on the first cartridge entered after the season ends, with only
# 「奖励已发放至背包。」 under it (live 2K 2026-10-22, it stopped 一键日常).
TAP_ANYWHERE_LINES = ("奖励已发放至背包", "奖励已通过邮件发放")
TAP_ANYWHERE_TITLES = ("赛季奖励",)
# The game's notice list (公告事项) that opens by itself on 主页 after a
# maintenance: rows tagged 公告/更新/活动… each with a date, closed only by
# its ✕ icon, which has no text; Esc closes it (live 2K 2026-10-22).  The
# press is the blank spot beside it, like every login notice (Leo 2026-11-23:
# Esc on every look kept players on 「清理公告」 for good); Esc only takes turns
# with the tap while it stays (BaseBD2Task.close_notice_list).
NOTICE_LIST_TAGS = ("公告", "更新", "活动", "维护", "公告事项", "重要")
NOTICE_LIST_DATE = re.compile(r"20\d\d年\d{1,2}月\d{1,2}日")
NOTICE_LIST_MIN_ROWS = 2
NOTICE_BLANK_KEY = "notice_blank"
NOTICE_BLANK_LABEL = "公告旁边空白处"
# A paid pass's daily 签到 panel over 主页 at the first login of the day
# (「午夜装扮之选通行证」, live 4K 2026-10-22): three day cards, 「签到成功」,
# 「购买后可获得额外奖励！」 and a 「购买 JP¥1,140」 button, but no ✕ or 关闭.
# A tap outside the panel closes it (公会签到's blank tap at x 338 did, the
# panel text starting at x 688 of 3840).  Its lines:
PASS_SIGNIN_LINES = ("购买后可获得额外奖励", "各账号可购买")
PASS_SIGNIN_WORD = "签到"
# The tap: this share of the panel text's left x, on the text's row (the
# backdrop left of the panel; the panel starts just left of its text).
PASS_SIGNIN_TAP_X_SHARE = 0.45
PASS_SIGNIN_LABEL = "签到弹窗外的空白处"
# Settings panels no task opens: a stray press opened it (live 4K clone
# 2026-10-23: a second 确认 press on a fading 恭喜晋级 hit the PVP field's
# 战场角色设置 button), and it hides the page behind it.  取消 keeps the
# settings as they were.
STRAY_PANEL_TITLES = ("战场角色设置",)
# The menu Esc or ‖ opens in a battle: 暂停 over the fight, 离开 (逃跑 in a
# field battle), 重新挑战 and 点击继续 along the bottom, and the battle
# settings: 技能过场动画 with its choices 每次观看 / 1天观看1次 / 仅观看新技能 /
# 关闭, the volumes.  That 「关闭」 is a setting, not a close button: the way
# home pressed it 11 times in a 塔洛斯 fight (Leo's 4K 2026-10-28 16:02, 「判斷
# 完全不對」).  Only 「点击继续」 is pressed there; it closes the menu and changes
# nothing.  The 繁中 menu (Leo's 4K 2026-11-19 22:11) says only 「繼續」 and
# names the setting 「技能詮釋動畫」, so it was not known and its 「關閉」 was
# pressed again, 15 times: the lone word counts as the whole box only.
BATTLE_MENU_CONTINUE = ("点击继续", "點擊繼續")
BATTLE_MENU_CONTINUE_ALONE = ("继续", "繼續")
BATTLE_MENU_WORDS = (
    "离开", "離開", "逃跑", "重新挑战", "重新挑戰",
    "技能过场动画", "技能過場動畫", "技能诠释动画", "技能詮釋動畫", "整体音量", "整體音量",
)
# A server notice: a line carrying 「error:<code>」 (seen: 「当前并非赛季。，
# error:100019」, player report v0.2.26 2026-11-01 23:00, 1080p) and a lone
# 确认.  Its 确认 only closes the notice: there is no other button on it.
SERVER_ERROR_CODE = re.compile(r"error\s*[:：]?\s*(\d{3,})", re.IGNORECASE)
# Never pressed when these are on the same dialog (a spend or a choice).
SERVER_ERROR_BLOCKING_WORDS = ("购买", "钻石", "消耗", "支付", "是否")
# 镜中之战 season settling: every Sunday 23:00 the server drops the
# connection and a battle still running gets this notice (Leo 2026-11-02
# 「镜中之战每个周日23:00点结算时，服务器会主动断开链接」).
SEASON_OVER_WORDS = ("并非赛季", "並非賽季")
# The connection dropped: 「公告：與伺服器連接中斷。重新開始遊戲 (-6)」 with a
# lone 確認, which sends the game back to its title screen (live 2026-11-06,
# 15:38 / 15:42 / 15:53 / 16:17, the same account logged in elsewhere).  Its
# code has no 「error:」, only a bracketed negative number, so the notice was
# not known: a step failed on it, 商品邮箱 read 「没有可领」 and skipped, and it
# took about a minute to be closed.  The bracketed code counts only next to
# one of these words.
# The 简中 game's own words are 「与服务器断开连接。重新开始游戏(-6)」 (Leo's
# 4K 桌面分身 2026-12-10 18:18).
DISCONNECT_WORDS = (
    "连接中断", "連接中斷", "断开连接", "斷開連接", "重新开始游戏", "重新開始遊戲",
)
DISCONNECT_CODE = re.compile(r"[（(]\s*(-\d+)\s*[)）]")
# This PC's own network was gone for ~40 s: 「公告／網路請求超時請檢查網路連接狀態。
# ／確認」, no code, and its 確認 leads to the title screen too (2K 桌面分身
# 2027-01-02 20:21, 20:26, 20:30).  Not known, it stood for ~50 s each time
# until some other press happened to close it.  Any one of these is enough:
# 简中 has not been seen, and 網路 is read as 网路 after the 繁→简 step.
TIMEOUT_WORDS = (
    "请求超时", "請求超時", "检查网络连接", "检查网路连接", "檢查網路連接",
)
# 「是否前往大厅？」: back or Esc on the 特别无限抽抽乐 result page asks it
# (「前往大厅／即使离开本界面，也可以购买当前的抽抽乐结果。／是否前往大厅?／取消／
# 确认」, live 4K 桌面分身 2026-12-19, 简中).  Its 确认 goes to the 抽抽乐 大厅
# (not 主页; one more back reaches home); 取消 stays on the result page, so
# the way home pressed 取消, back, 取消 ... four rounds and failed after 38 s.
# With 确认: back → 确认 → back → 主页 in 9.2 s (same clone, PR #862).  Read after the 繁→简 step, so 繁中 「前往大廳」
# reads the same (繁中 dialog not seen yet).
LOBBY_WORDS = ("前往大厅",)
# Never pressed when these are on it: a spend.  「购买」 is on its info line.
LOBBY_BLOCKING_WORDS = ("钻石", "消耗", "支付")


@dataclass(frozen=True)
class ServerError:
    """A server notice on screen: its text, the error code and its 确认."""

    message: str
    code: str
    confirm: object

    @property
    def season_over(self) -> bool:
        text = normalize_ocr_text(self.message)
        return any(normalize_ocr_text(word) in text for word in SEASON_OVER_WORDS)

    @property
    def disconnected(self) -> bool:
        """The (-6) style notice or the network's timeout: its 确认 leads to
        the title.  An 「error:」 one keeps the game's own words."""
        return self.timed_out or (
            self.code.startswith("-") and _any_in(DISCONNECT_WORDS, normalize_ocr_text(self.message))
        )

    @property
    def timed_out(self) -> bool:
        """This PC's network was gone; no other login of the account."""
        return not self.code


def _any_in(words, text: str) -> bool:
    return any(normalize_ocr_text(word) in text for word in words)


def server_error(boxes) -> ServerError | None:
    """The server notice on screen (an 「error:<code>」 line and its lone
    确认), or None.  Two cues: the code (or TIMEOUT_WORDS) and the 确认; never with 取消 or a
    spend word on the same frame."""
    named = _named(boxes)
    # 確認: a 繁中 game read without the tool's 繁→简 step.
    confirm = _exact(named, CONFIRM_TEXT) or _exact(named, "確認")
    if confirm is None or _exact(named, CANCEL_TEXT) is not None or _exact(named, "取消") is not None:
        return None
    text = "".join(name for name, _box in named)
    if any(word in text for word in SERVER_ERROR_BLOCKING_WORDS):
        return None
    # The code may be read in the message's box or in a box of its own.
    raw = "".join(
        str(getattr(box, "name", "")) for box in boxes or () if box is not confirm
    ).replace(" ", "")
    found = SERVER_ERROR_CODE.search(raw)
    if found is None and _any_in(DISCONNECT_WORDS, text):
        found = DISCONNECT_CODE.search(raw)
    if found is None:
        line = next((box for name, box in named if _any_in(TIMEOUT_WORDS, name)), None)
        return None if line is None else ServerError(str(line.name).strip(), "", confirm)
    message = raw[: found.start()].strip("，,。.:：")
    return ServerError(message or raw, found.group(1), confirm)


def server_error_note(error: ServerError) -> str:
    """The notice in the player's words."""
    if error.season_over:
        return "镜中之战赛季结算中，无法进行镜中之战"
    if error.timed_out:
        return "网络断了一阵子（游戏提示「网络请求超时」），游戏要重新登录"
    if error.disconnected:
        return f"和游戏服务器的连接断了（{error.code}），游戏要重新登录，同一个账号在别处登录也会这样"
    return f"游戏提示「{error.message}」（error:{error.code}）"


@dataclass(frozen=True)
class _Spot:
    """A place to tap that no OCR box covers (shaped like one)."""

    name: str
    x: float
    y: float
    width: float = 0.0
    height: float = 0.0


@dataclass(frozen=True)
class PopupPress:
    label: str
    box: object
    # Not an OCR box: NOTICE_BLANK_KEY = the blank spot beside the notice
    # list (its ✕ has no text to find), tapped by close_notice_list.
    key: str = ""
    # 取消 on a panel no task opens (STRAY_PANEL_TITLES): allowed mid-task.
    stray: bool = False


def _named(boxes) -> list[tuple[str, object]]:
    return [(normalize_ocr_text(getattr(box, "name", "")), box) for box in boxes or ()]


def _exact(named, text: str):
    wanted = normalize_ocr_text(text)
    return next((box for name, box in named if name == wanted), None)


def _y(box) -> float:
    return float(getattr(box, "y", 0) or 0)


def is_quit_dialog(boxes) -> bool:
    """The game asks whether to quit: 游戏 with a quit verb, and a 取消 button."""
    named = _named(boxes)
    if _exact(named, CANCEL_TEXT) is None:
        return False
    for name, _box in named:
        if QUIT_OBJECT in name and any(verb in name for verb in QUIT_VERBS):
            return True
    return False


def lobby_confirm(boxes):
    """The 确认 of the 「是否前往大厅？」 dialog, or None.  Three cues: the
    question, 确认 and 取消, and no spend word on it."""
    named = _named(boxes)
    cancel = _exact(named, CANCEL_TEXT)
    # The one beside 取消: the English result page behind it has a 「Confirm」
    # of its own, which pays (game_text_en._paid_confirm).
    confirms = [box for name, box in named if name == normalize_ocr_text(CONFIRM_TEXT)]
    if cancel is None or not confirms:
        return None
    confirm = min(confirms, key=lambda box: abs(_y(box) - _y(cancel)))
    text = "".join(name for name, _box in named)
    if not any(normalize_ocr_text(word) in text for word in LOBBY_WORDS):
        return None
    if any(word in text for word in LOBBY_BLOCKING_WORDS):
        return None
    return confirm


def battle_menu_continue(boxes):
    """The 「点击继续」 box of a battle's 暂停 menu, or None when that menu is
    not on screen (two cues: 点击继续 and a button or setting of the menu)."""
    named = _named(boxes)
    words = tuple(normalize_ocr_text(word) for word in BATTLE_MENU_CONTINUE)
    alone = tuple(normalize_ocr_text(word) for word in BATTLE_MENU_CONTINUE_ALONE)
    box = next(
        (box for name, box in named if any(word in name for word in words) or name in alone), None
    )
    if box is None:
        return None
    text = "".join(name for name, _box in named)
    if not any(normalize_ocr_text(word) in text for word in BATTLE_MENU_WORDS):
        return None
    return box


def is_battle_menu(boxes) -> bool:
    return battle_menu_continue(boxes) is not None


def is_notice_list(boxes) -> bool:
    """The game's 公告 list: at least two tagged rows and two dated rows."""
    named = _named(boxes)
    tags = sum(1 for name, _box in named if name in NOTICE_LIST_TAGS)
    dates = sum(1 for name, _box in named if NOTICE_LIST_DATE.search(name))
    return tags >= NOTICE_LIST_MIN_ROWS and dates >= NOTICE_LIST_MIN_ROWS


def pass_signin_spot(boxes):
    """The backdrop left of a paid pass's 签到 panel, or None when no such
    panel is on screen.  Never on or near its 购买 button: the tap is left of
    the panel's text, which starts left of the button."""
    named = _named(boxes)
    lines = tuple(normalize_ocr_text(line) for line in PASS_SIGNIN_LINES)
    anchor = next((box for name, box in named if any(k in name for k in lines)), None)
    if anchor is None or not any(PASS_SIGNIN_WORD in name for name, _box in named):
        return None
    left = min(
        float(getattr(box, "x", 0) or 0) for name, box in named if any(k in name for k in lines)
    )
    x = left * PASS_SIGNIN_TAP_X_SHARE
    if x <= 0:
        return None
    y = float(getattr(anchor, "y", 0) or 0) + float(getattr(anchor, "height", 0) or 0) / 2
    return _Spot(PASS_SIGNIN_LABEL, x, y)


REPEAT_INTERRUPT_LABEL = "取消（不中止后台的自动战斗）"
REPEAT_RESULT_LABEL = "后台战斗结果旁边的空白处"
# The blank tap beside the result: this share of the popup text's left x, at
# the popup's middle (the backdrop; 2K 桌面分身 2026-12-10 a tap at 1080p
# (169, 615) closed it and opened nothing).
REPEAT_RESULT_TAP_X_SHARE = 0.2


def repeat_result_spot(boxes):
    """The backdrop left of the 「重复战斗结果」 popup, or None when it is not up."""
    if not pvp_repeat.result_popup_shown(boxes):  # 有备案：标题或两行结果字任一读到都算（result_popup_read）
        return None
    # Only the popup's own lines: the rest of 主页 reads through its backdrop.
    placed = [
        box
        for box in boxes or ()
        if getattr(box, "x", None) is not None and pvp_repeat.result_popup_line(getattr(box, "name", ""))
    ]
    if not placed:
        return None
    left = min(float(getattr(box, "x", 0) or 0) for box in placed)
    x = left * REPEAT_RESULT_TAP_X_SHARE
    if x <= 0:
        return None
    middles = [
        float(getattr(box, "y", 0) or 0) + float(getattr(box, "height", 0) or 0) / 2 for box in placed
    ]
    return _Spot(REPEAT_RESULT_LABEL, x, sum(middles) / len(middles))


# A page that only tells something: a few lines and one 确认 at the bottom
# centre, nothing else to press.  镜中之战's rank-down page was in the game's
# English words, which the tool did not know: it stood 5 minutes on it and
# 一键日常 stopped with 16 items left (2K 桌面分身 2026-12-29).  Of 1381 saved
# full screens only the rank pages look like this.
INFO_PAGE_MAX_LINES = 8
INFO_PAGE_CONFIRM_MIN_Y = 0.85
INFO_PAGE_CONFIRM_MAX_OFF_CENTRE = 0.03
INFO_PAGE_BLOCKING_WORDS = (
    "购买", "購買", "钻石", "鑽石", "消耗", "支付", "是否", "Purchase", "Buy", "?", "？", "¥", "$",
)


def info_page_confirm(boxes, width: int, height: int):
    """The only button of a page that just tells something, or None.  For the
    way home only.  Off the centre it could be one of two buttons whose other
    one was not read."""
    lines = [box for box in boxes or () if str(getattr(box, "name", "")).strip()]
    if len(lines) > INFO_PAGE_MAX_LINES or _exact(_named(lines), CANCEL_TEXT) is not None:
        return None
    text = "".join(f"{getattr(box, 'name', '')}{getattr(box, 'game_raw', '')}" for box in lines)
    if any(word.lower() in text.lower() for word in INFO_PAGE_BLOCKING_WORDS):
        return None
    wanted = normalize_ocr_text(CONFIRM_TEXT)
    confirms = [box for name, box in _named(lines) if name == wanted]
    if len(confirms) != 1:
        return None
    x = (confirms[0].x + confirms[0].width / 2) / max(1, width)
    y = (confirms[0].y + confirms[0].height / 2) / max(1, height)
    if y < INFO_PAGE_CONFIRM_MIN_Y or abs(x - 0.5) > INFO_PAGE_CONFIRM_MAX_OFF_CENTRE:
        return None
    return confirms[0]


def pick(boxes, *, allow_cancel: bool = False) -> PopupPress | None:
    """The harmless press that closes the popup on screen, or None."""
    named = _named(boxes)
    if not named:
        return None
    box = pvp_repeat.interrupt_cancel_box(boxes)
    if box is not None:
        # Never 确认 (it stops the battles); 取消 changes nothing, mid-task too.
        return PopupPress(REPEAT_INTERRUPT_LABEL, box, stray=True)
    spot = repeat_result_spot(boxes)
    if spot is not None:
        return PopupPress(REPEAT_RESULT_LABEL, spot)
    box = lobby_confirm(boxes) if allow_cancel else None
    if box is not None:
        # The way home only: 取消 here stays where the way home started
        # (first, so its 「离开本界面」 line is never taken for the quit dialog).
        return PopupPress(LOBBY_LABEL, box)
    if is_quit_dialog(boxes):
        # Never 确认 here; 取消 keeps the game open (allowed even mid-task).
        return PopupPress(CANCEL_TEXT, _exact(named, CANCEL_TEXT))
    box = battle_menu_continue(boxes)
    if box is not None:
        return PopupPress(BATTLE_MENU_CONTINUE[0], box)
    error = server_error(boxes)
    if error is not None:
        return PopupPress(CONFIRM_TEXT, error.confirm)
    box = _exact(named, OVERLAY_DISMISS_KEYWORDS[0])
    if box is not None:
        return PopupPress(OVERLAY_DISMISS_KEYWORDS[0], box)
    if any(_exact(named, title) is not None for title in STRAY_PANEL_TITLES):
        box = _exact(named, CANCEL_TEXT)
        if box is not None:
            return PopupPress(CANCEL_TEXT, box, stray=True)
    if allow_cancel:
        box = _exact(named, CANCEL_TEXT)
        if box is not None:
            return PopupPress(CANCEL_TEXT, box)
    box = _exact(named, CLOSE_TEXT)
    if box is not None:
        return PopupPress(CLOSE_TEXT, box)
    overlays = tuple(normalize_ocr_text(keyword) for keyword in OVERLAY_DISMISS_KEYWORDS)
    box = next((box for name, box in named if any(k in name for k in overlays)), None)
    if box is not None:
        return PopupPress("点击画面返回", box)
    text = "".join(name for name, _box in named)
    if any(normalize_ocr_text(title) in text for title in CONFIRM_ONLY_TITLES):
        box = _exact(named, CONFIRM_TEXT)
        if box is not None:
            return PopupPress(CONFIRM_TEXT, box)
    lines = tuple(normalize_ocr_text(line) for line in TAP_ANYWHERE_LINES)
    titles = tuple(normalize_ocr_text(title) for title in TAP_ANYWHERE_TITLES)
    if _exact(named, CONFIRM_TEXT) is None and any(t in text for t in lines + titles):
        # No button on it: tap its own info line (any spot closes it).
        box = next((box for name, box in named if any(k in name for k in lines)), None)
        if box is None:
            box = next((box for name, box in named if any(k in name for k in titles)), None)
        if box is not None:
            return PopupPress("点击画面返回", box)
    spot = pass_signin_spot(boxes)
    if spot is not None:
        return PopupPress(PASS_SIGNIN_LABEL, spot)
    # A lost battle's 「返回」 on the way home only: 推主线 waits there.
    box = field_battle.end_button(boxes) if allow_cancel else field_battle.leave_button(boxes)
    if box is not None:
        name = str(getattr(box, "name", ""))
        label = "返回" if "返回" in name else field_battle.LEAVE_TEXTS[0]
        return PopupPress(label, box)
    if is_notice_list(boxes):
        return PopupPress(NOTICE_BLANK_LABEL, None, key=NOTICE_BLANK_KEY)
    return None
