"""Look-alike pages (bug class A in docs/dev-notes/bug-prevention.md).

Every page check runs on every picture in tests/fixtures/pages.json and may
say yes only on the pages it is for.  The merchant's open 对话/商店 menu passed
for 「beside him」 (player summary v0.2.15 2026-10-28) because that check had
never been run on the menu.

With each fix, add the player's picture to pages.json; with each new page
check, add it to CHECKS (or a page to TRADE_STATES).
"""

import hashlib
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None

from src.tasks import recovery, story_answers, story_skip
from src.tasks.FreeDiamondTask import section_icon_ys
from src.tasks.glu_talk import screen as glu_talk
from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision
from src.tasks.soul_wager import screen as soul_wager
from src.utils import field_battle, known_popups, pvp_repeat, special_pages, terms_dialog, title_screen
from src.utils.game_text import to_tool_text

FIXTURES = Path(__file__).parent / "fixtures"
MANIFEST = FIXTURES / "pages.json"

# classify_trade's answer on each page; a page not listed is UNKNOWN.
TRADE_STATES = {
    "home": ScreenState.HOME,
    "field": ScreenState.SANDBOX,
    # Parts of the field's HUD on black: still named the field.
    "part_field": ScreenState.SANDBOX,
    # "part_quick_switch_button": the bottom button strip alone on black
    # (quick-switch button, no key cap) is UNKNOWN.  The button alone is no
    # proof of the field: the restaurant's business screen shows it too and
    # was taken for the field (3 player frames, screen library 2026-11-05).
    # The minimap's ≡ menu, open over the field.
    "field_nav_menu": ScreenState.SANDBOX,
    # The square beside 洛兹, his 「F 洛兹」 prompt up (YES-BD2 #168 player).
    "merchant_field": ScreenState.SANDBOX,
    # Its P and H key caps are the field's (going home from it: live 4K 2026-12-25).
    "soul_wager_lobby": ScreenState.SANDBOX,
    "arena_lobby": ScreenState.SANDBOX,
    "merchant_menu": ScreenState.MERCHANT_DIALOG,
    # The discount shop's 购买 page (a player's 1080p frame, 2026-11-02):
    # 跑商 presses its back once more, then Esc, only while it reads SHOP.
    "shop": ScreenState.SHOP,
    # The 价目表 opens over the shop's sell page.
    "price_list": ScreenState.SHOP,
    "teleport_map": ScreenState.AREA_MAP,
    "field_map": ScreenState.SANDBOX_MAP,
    # The area map with its 「自动移动」 travel dialog over it.
    "field_map_travel_dialog": ScreenState.SANDBOX_MAP,
    # The 珍藏集 page and the quick-switch bar both show the 剧情游戏卡 tab.
    "card_collection": ScreenState.CARD_MENU,
    "quick_switch_bar": ScreenState.CARD_MENU,
    # The BROWN DUST II logo after a login tap (live 2K 2026-11-09).
    "loading": ScreenState.LOADING,
}


def _words_in(nav, frame, roi):
    """The words in one area of a 1920x1080 picture, as the tool's own words."""
    x, y, w, h = roi
    return [
        SimpleNamespace(name=to_tool_text(box.name, True), x=box.x, y=box.y, width=box.width, height=box.height)
        for box in nav.task.ocr(frame=frame)
        if x <= box.x + box.width / 2 <= x + w and y <= box.y + box.height / 2 <= y + h
    ]


def _glu_talk_scene(nav, frame):
    """The dialog over the middle of the screen (its words, whole-frame read)."""
    x, y, w, h = glu_talk.DIALOG_ROI
    boxes = [
        SimpleNamespace(name=to_tool_text(box.name, True), x=box.x, y=box.y, width=box.width, height=box.height)
        for box in nav.task.ocr(frame=frame)
        if x <= box.x + box.width / 2 <= x + w and y <= box.y + box.height / 2 <= y + h
    ]
    return glu_talk.dialog_scene(boxes)


def _special(nav, frame) -> str:
    return special_pages.name(nav.task.ocr(frame=frame), frame.shape[0])


def _regulars_book(nav, frame):
    """常客笔记 (繁中 熟客錄) as GluTalkTask knows it: its title, or a card's line."""
    from src.tasks.claim_page import PAGE_TITLE_ROI, ClaimPageMixin

    texts = []
    for x, y, w, h in (PAGE_TITLE_ROI, glu_talk.REGULARS_CARDS_ROI):
        texts.append(
            "".join(
                to_tool_text(box.name, True)
                for box in nav.task.ocr(frame=frame)
                if x <= box.x + box.width / 2 <= x + w and y <= box.y + box.height / 2 <= y + h
            )
        )
    return ClaimPageMixin._title_matches(texts[0], glu_talk.REGULARS_TITLE) or any(
        word in texts[1] for word in glu_talk.REGULARS_WORDS
    )


def _event_story_list(nav, frame):
    """The event's 剧情 page as 活动每日战斗 knows it, by its title."""
    from src.tasks.claim_page import PAGE_TITLE_ROI
    from src.tasks.event_story import is_list_title

    x, y, w, h = PAGE_TITLE_ROI
    sx, sy = 1920 / frame.shape[1], 1080 / frame.shape[0]
    return is_list_title(
        [
            SimpleNamespace(name=to_tool_text(box.name, True))
            for box in nav.task.ocr(frame=frame)
            if x <= (box.x + box.width / 2) * sx <= x + w and y <= (box.y + box.height / 2) * sy <= y + h
        ]
    )


# name -> (check, the pages it says yes on)
CHECKS = {
    "活动剧情页": (_event_story_list, {"event_story_list"}),
    # One of its pictures has no readable title (YES-BD2 #188): its buttons.
    "钓鱼码头": (lambda nav, frame: recovery.fishing_screen(nav.vision, frame) == "dock", {"fishing_dock"}),
    "魂之盘大厅": (
        lambda nav, frame: soul_wager.is_lobby(_words_in(nav, frame, soul_wager.LIST_ROI)),
        {"soul_wager_lobby"},
    ),
    # The special gameplay's pages by the words on the whole picture: the
    # login and the way home ask these (player 2026-12-29).
    "特殊玩法：魂之盘大厅": (lambda nav, frame: _special(nav, frame) == special_pages.SOUL_LOBBY, {"soul_wager_lobby"}),
    "特殊玩法：魂之盘战斗": (lambda nav, frame: _special(nav, frame) == special_pages.SOUL_FIGHT, {"soul_wager_fight"}),
    "特殊玩法：黄金竞技场": (lambda nav, frame: _special(nav, frame) == special_pages.ARENA_LOBBY, {"arena_lobby"}),
    # The paid shop by its column of section icons, whatever the title says
    # (YES-BD2 #211: a new event section with a new title).
    "付费商店的分区图示": (lambda nav, frame: bool(section_icon_ys(frame)), {"paid_shop", "paid_shop_event"}),
    # Its 确认 leaves the fight; the menu's 「离开」 opens it.
    "特殊玩法：离开战斗的确认": (
        lambda nav, frame: special_pages.leave_question(nav.task.ocr(frame=frame)) is not None,
        {"battle_leave_question"},
    ),
    "特殊玩法：战斗的暂停菜单": (
        lambda nav, frame: _special(nav, frame) == special_pages.FIGHT_MENU, {"battle_pause_menu"},
    ),
    "魂之盘商店": (
        lambda nav, frame: soul_wager.shop_stage(
            _words_in(nav, frame, soul_wager.SHOP_TITLE_ROI),
            _words_in(nav, frame, soul_wager.SHOP_BUTTONS_ROI),
        ),
        {"soul_wager_shop"},
    ),
    "魂之盘结果": (
        lambda nav, frame: soul_wager.read_result(
            _words_in(nav, frame, soul_wager.RESULT_ROI),
            _words_in(nav, frame, soul_wager.RESULT_BUTTONS_ROI),
        ),
        {"soul_wager_result"},
    ),
    "主页": (lambda nav, frame: nav._home_confirmation_signals(frame)[0], {"home"}),
    "商人菜单": (lambda nav, frame: nav._merchant_menu_in_frame(frame), {"merchant_menu"}),
    # Going home from the shop presses its back after only this look (and
    # the merchant menu above): Leo's 2K run 2026-12-04 spent 12 s on the
    # full classify, twice, before that press.
    "商店页": (
        lambda nav, frame: nav._shop_page_in_frame(frame),
        {"shop", "price_list"},
    ),
    # His 「洛兹 欢迎光临!」 on the open menu reads as the prompt too, so
    # 「beside him on the field」 is the prompt with the menu closed.
    "商人互动按钮": (
        lambda nav, frame: nav._merchant_prompt_box(frame) is not None,
        # Beside 洛兹, his prompt reads through the dimmed 立即前往 dialog.
        # Behind the network's notice too: there capture_frame ends the step
        # before any such check is asked (ConnectionLost).
        {"merchant_field", "merchant_menu", "travel_dialog_square", "server_error_merchant"},
    ),
    # 跑图 presses ≡ once more only while no menu row reads, and a tab once
    # more only while the bar's tab names show.
    "≡菜单": (
        lambda nav, frame: nav._nav_menu_shown(frame),
        # The 立即前往 dialog opens over the still-listed menu.
        # 「付费钻石特别商店」 reads as its 「商店」 row: only asked on the map.
        {"field_nav_menu", "travel_dialog_nav_menu", "travel_dialog_square", "paid_shop_event"},
    ),
    # 确认 is pressed again only while it reads (player v0.5.39 2026-12-13:
    # left up over the field, the field wait ran out after 45 s).
    "立即前往确认窗": (
        lambda nav, frame: nav._travel_dialog_shown(frame),
        {"travel_dialog_nav_menu", "travel_dialog_square", "field_map_travel_dialog"},
    ),
    "快速切换栏": (
        lambda nav, frame: nav._story_category_read(frame, "story")[1],
        {"quick_switch_bar"},
    ),
    # F, M and P are sent only on it: on 主页 F opens the recent cartridge.
    "场景按键": (
        lambda nav, frame: nav._field_keycaps_shown(frame),
        # The lobby's P and H keys; the way home from it works like the field's.
        {"field", "field_nav_menu", "merchant_field", "soul_wager_lobby", "arena_lobby"},
    ),
    # 跑商 presses the 价目表's ✕ again, then Esc, only while its title reads,
    # and the sale dialog's ✕ only while 拥有/可购买 read (no picture of the
    # dialog yet).  The paid shop's cards say 可购买 too: only asked at a merchant's.
    "价目表": (lambda nav, frame: _trader(nav)._price_list_open(frame), {"price_list"}),
    "出售弹窗": (lambda nav, frame: _trader(nav)._sale_dialog_shown(frame), {"paid_shop", "paid_shop_event"}),
    # Only 「点击继续」 is pressed on it, never its 「关闭」 setting (Leo's 4K
    # 2026-10-28 16:02).
    "战斗暂停菜单": (
        lambda nav, frame: known_popups.is_battle_menu(nav.task.ocr(frame=frame)),
        {"battle_pause_menu"},
    ),
    # A won stage battle's 「返回」 (beside 「重新挑战」) is pressed wherever a
    # popup is closed, the way home too (player summary v0.5.7 2026-12-05,
    # 繁中: back, H and Esc did nothing there for two minutes).  Never on a
    # DEFEAT screen.
    "战斗胜利结算的返回": (
        lambda nav, frame: _win_back(nav.task.ocr(frame=frame)),
        {"battle_result_win"},
    ),
    # Only its lone 确认 is pressed (「当前并非赛季。，error:100019」 over a
    # 镜中之战 battle, player report v0.2.26 2026-11-01 23:00).
    "服务器提示": (
        lambda nav, frame: known_popups.server_error(nav.task.ocr(frame=frame)) is not None,
        {"server_error", "server_error_merchant"},
    ),
    # 白嫖抽抽乐 presses back once more, then Esc, then the arrow, only while
    # the draw result reads (player 2026-11-02: one back press did nothing).
    # Recovery never presses its top-left back there: the field's 「Ch.<n>」
    # opens 选择频道 (player v0.2.29 2026-11-03, square buttons hidden).
    "频道按钮": (
        lambda nav, frame: _channel_button(nav, frame),
        # The square's 「Ch.<n>」 stays readable under the 立即前往 dialog.
        # On the square itself too: beside 洛兹 (YES-BD2 #168 player frame).
        {"field_nav_menu", "square_hud_hidden", "travel_dialog_square", "merchant_field"},
    ),
    # The dialog that button opens is the second cue: recovery never
    # presses the top-left spot again once it shows (player report
    # 2026-11-06, 桌面分身).
    "选择频道弹窗": (
        lambda nav, frame: _channel_dialog(nav, frame),
        {"square_hud_hidden"},
    ),
    # A notice over 主页 gets its blank spot tapped; a page drawn over the
    # dimmed 主页 (通行证) reads the same home signs through the dimming but
    # carries its title at the top left (player 4K v0.4.1 2026-11-19: 10
    # taps, never the back arrow).  No picture of a notice over 主页 that
    # reads the home signs yet: it may say yes on none of these.
    # The 3.5周年 「成长支援30日」 notice over 主页 (YES-BD2 #111, v0.5.7
    # 2026-12-04): the player's name 「生活老师」 read in the title box but is
    # dimmed with 主页, so it is no title and the notice is tapped away.
    # The 简中 「停止自动战斗」 dialog over 主页 (YES-BD2 #117) reads as one
    # too (the 主页 signs read through the dimming): recovery's dialog look
    # (_handle_dialog) comes first and presses its 取消.
    "主页上的公告": (
        lambda nav, frame: _notice_over_home(nav, frame),
        {"home_notice_dimmed", "pvp_repeat_interrupt_cn"},
    ),
    "抽卡结果页": (
        lambda nav, frame: _gacha_result(nav, frame),
        # 「付费 0」/「免费」 with counts: only asked after a draw, and only its
        # back arrow is pressed.
        {"gacha_result", "paid_shop", "paid_shop_event"},
    ),
    # The login's title, also with TOUCH TO START hidden (YES-BD2 #75): its
    # blank upper middle is tapped only there; recovery hands it to the login.
    "标题画面": (
        lambda nav, frame: title_screen.shown(nav.task.ocr(frame=frame), frame.shape),
        {"title", "title_starting"},
    ),
    # The game's 使用条款 dialog: nothing is pressed there, Esc least of all
    # (it closed the game, live 4K 桌面分身 2026-12-06); recovery stops on it.
    "使用条款弹窗": (
        lambda nav, frame: terms_dialog.shown(nav.task.ocr(frame=frame)),
        {"terms_dialog"},
    ),
    # While 「啟動遊戲中」 shows nothing is tapped.
    "启动游戏中": (
        lambda nav, frame: title_screen.still_starting(nav.task.ocr(frame=frame)),
        {"title_starting"},
    ),
    # 推剧情 presses F2 only on the story's F1/F2/F3 row, now told by its key
    # caps' letters too (a player 2026-11-09: bright maps were not known).
    "剧情跳过列": (
        lambda nav, frame: _story_row(frame),
        # 末日之书's fight has ⏭ ▶ ‖ there too: the way home tells it by its
        # words first (recovery._leave_story), nothing else looks in a fight.
        # A talk at its answers keeps the row, without F2: the way home answers
        # first (story_skip.leave_story, YES-BD2 #208).
        {"story_scene", "doom_fight", "talk_answers"},
    ),
    # Enter is pressed on the story's 「跳过对话」 box, on the way into a
    # cartridge and on every way home too (YES-BD2 #177).
    "跳过对话框": (
        lambda nav, frame: getattr(story_skip.reading_of(frame), "kind", None) == story_skip.SKIP_DIALOG,
        {"story_skip_box"},
    ),
    # Every way home answers these before anything else (YES-BD2 #208).
    "谈心选答案": (
        lambda nav, frame: bool(story_answers.buttons(frame)),
        {"talk_answers"},
    ),
    # 推剧情 keeps pressing Enter on black narration with no F1/F2/F3 row, by
    # its middle lines (player 2026-12-04 「黑色背景纯文字的画面…卡住不动」).
    "剧情黑底旁白": (
        lambda nav, frame: _story_narration(nav, frame),
        {"story_narration"},
    ),
    # 主页's recent card under a 镜中之战 重复战斗 (背景模式) opens these two
    # (2K 桌面分身 2026-12-10): 「重复战斗中断」 gets only its 取消 (确认 would
    # stop the battles), 「重复战斗结果」 the blank spot beside it.
    "镜中之战重复战斗中断": (
        lambda nav, frame: pvp_repeat.interrupt_cancel_box(nav.task.ocr(frame=frame)) is not None,
        {"pvp_repeat_interrupt", "pvp_repeat_interrupt_cn"},
    ),
    "镜中之战重复战斗结果": (
        lambda nav, frame: known_popups.repeat_result_spot(nav.task.ocr(frame=frame)) is not None,
        {"pvp_repeat_result"},
    ),
    # 快速狩猎 presses ☰ once more only while no 「XX 设置」 title reads, over
    # both window heights (player 1080p v0.5.0 2026-12-03: the short
    # 哥布林遗迹 window was taken for 「没看到」).
    "快速狩猎设置窗口": (
        lambda nav, frame: _settle_window(nav, frame),
        {"settle_hunt_menu"},
    ),
    # Its title not read (player v0.5.6 12-04): the window's grey edges with
    # two 难度 tab words inside.
    "快速狩猎设置窗口（边框和难度）": (
        lambda nav, frame: _settle_window(nav, frame, by_tabs=True),
        {"settle_hunt_menu"},
    ),
    # 格鲁Talk (繁中 2K 2026-12-22): its window is open with nothing over it,
    # an answer waits in the chat, someone new is in 格鲁菲餐厅; the dialogs
    # over it by their words.
    "格鲁Talk窗口": (
        lambda nav, frame: glu_talk.window_lit(frame),
        {"glu_talk_contacts", "glu_talk_chat_answer"},
    ),
    "格鲁Talk回答": (
        lambda nav, frame: bool(glu_talk.window_lit(frame) and glu_talk.answer_bars(frame)),
        {"glu_talk_chat_answer"},
    ),
    "格鲁菲餐厅有缘之客": (lambda nav, frame: glu_talk.guest_bubble(frame), {"part_diner_guest"}),
    "格鲁Talk相遇确认": (lambda nav, frame: _glu_talk_scene(nav, frame) == "event", {"glu_talk_event_dialog"}),
    "格鲁菲餐厅常客笔记": (_regulars_book, {"regulars_book"}),
    "格鲁Talk好感度奖励": (lambda nav, frame: _glu_talk_scene(nav, frame) == "reward", {"glu_talk_reward"}),
}


def _settle_window(nav, frame, by_tabs=False):
    from src.tasks import settle_quick_hunt as sqh

    height, width = frame.shape[:2]
    sx, sy = 1920 / width, 1080 / height
    x0, y0, w, h = sqh.SETTINGS_TITLE_ROI
    boxes = []
    for box in nav.task.ocr(frame=frame):
        x, y = float(box.x) * sx, float(box.y) * sy
        if x0 <= x and x + float(box.width) * sx <= x0 + w and y0 <= y and y + float(box.height) * sy <= y0 + h:
            boxes.append(SimpleNamespace(name=box.name, x=x, y=y, width=box.width * sx, height=box.height * sy))
    if by_tabs:
        return sqh.settings_window_by_tabs(frame, boxes) is not None
    return sqh.settings_title(boxes) is not None


def _notice_over_home(nav, frame):
    from src.utils.home_confirmation import (
        HOME_LEFT_COLUMN_REQUIRED_HITS,
        PAGE_TITLE_RELATIVE_ROI,
        home_temporary_announcement_detected,
        page_title_over_home,
    )
    from src.tasks.map_trade.navigator import HOME_DIMMED_P95_THRESHOLD

    _confirmed, left_hits, p95, gacha = nav._home_confirmation_signals(frame)
    if not home_temporary_announcement_detected(
        left_hits=left_hits,
        required_left_hits=HOME_LEFT_COLUMN_REQUIRED_HITS,
        brightness=p95,
        brightness_threshold=HOME_DIMMED_P95_THRESHOLD,
        gacha_ocr_text=gacha,
    ):
        return False
    title = nav.vision.ocr_text(frame, "页面标题", relative_roi=PAGE_TITLE_RELATIVE_ROI)
    return not page_title_over_home(frame, title)


def _story_row(frame):
    from src.tasks.main_story import screen

    return screen.skip_row(screen.to_1080(frame))[0]


def _story_narration(nav, frame):
    from src.tasks.main_story import screen

    # Its two cues as 推剧情 reads them on black: the ◇ or the middle lines.
    small = screen.to_1080(frame)
    if not screen.dark(small):
        return False
    if screen.picture_seen(small, screen.Kind.DIALOG)[0]:
        return True
    return screen.read(small, nav.task.ocr(frame=small)).why.startswith(screen.NARRATION_WHY)


def _channel_button(nav, frame):
    from src.tasks.recovery import channel_button_at_back

    return channel_button_at_back(nav.vision, frame)


def _channel_dialog(nav, frame):
    from src.tasks.recovery import _channel_dialog

    return _channel_dialog(nav.task.ocr(frame=frame))


def _gacha_result(nav, frame):
    from src.tasks.FreeGachaTask import gacha_result_page

    return gacha_result_page(" ".join(box.name for box in nav.task.ocr(frame=frame)))


def _trader(nav):
    """The trade side's page checks, on the navigator's vision."""
    from src.tasks.map_trade.trader import Trader

    trader = object.__new__(Trader)
    trader.task, trader.vision = nav.task, nav.vision
    return trader


def _win_back(boxes) -> bool:
    button = field_battle.leave_button(boxes)
    return button is not None and "返回" in str(getattr(button, "name", ""))


# Pages that are past the login and have no page title (special_pages.name).
SPECIAL_GAMEPLAY_PAGES = {
    "soul_wager_lobby", "soul_wager_fight", "soul_wager_result", "arena_lobby",
    "battle_leave_question", "battle_pause_menu", "battle_result", "battle_result_win",
    "fiend_hunt", "doom", "doom_fight", "doom_result", "gacha_result", "gacha_redraw_dialog", "field_battle",
    "server_error",  # its picture is a notice over a fight
    "server_error_merchant",  # the same over 洛兹
}


def navigator_with_real_ocr():
    engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
    cache = {}

    def ocr(*, frame, threshold=0.2, **_kwargs):
        # The checks read the same areas again; one OCR per area and picture.
        key = (hashlib.md5(frame.tobytes()).hexdigest(), frame.shape, threshold)
        if key not in cache:
            boxes = []
            for points, (text, score) in engine.ocr(frame)[0] or []:
                if score < threshold:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                boxes.append(
                    SimpleNamespace(
                        name=text, x=min(xs), y=min(ys),
                        width=max(xs) - min(xs), height=max(ys) - min(ys), confidence=score,
                    )
                )
            cache[key] = boxes
        return list(cache[key])

    task = SimpleNamespace(
        config={},
        vision_threshold_key="跑图跑商识图阈值",
        info_set=lambda *_a, **_k: None,
        log_info=lambda *_a, **_k: None,
        log_warning=lambda *_a, **_k: None,
        sleep=lambda *_a: None,
        ocr=ocr,
    )
    navigator = Navigator(task, Vision(task))
    navigator._status = lambda *_a: None
    return navigator


def load_pages():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["pages"]


class ManifestTest(unittest.TestCase):
    def test_every_listed_picture_exists(self):
        for path in load_pages():
            with self.subTest(picture=path):
                self.assertTrue((FIXTURES / path).is_file())

    def test_every_page_a_check_names_is_known(self):
        named = set(TRADE_STATES)
        for _check, pages in CHECKS.values():
            named |= pages
        listed = set(load_pages().values())
        self.assertEqual(set(), named - listed)


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PageLookalikeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = load_pages()
        cls.navigator = navigator_with_real_ocr()
        cls.frames = {}

    def frame(self, path):
        if path not in self.frames:
            image = cv2.imread(str(FIXTURES / path))
            self.assertIsNotNone(image, path)
            if image.shape[1] != 1920:
                # The checks were written on 1920x1080 game pictures.
                shrink = image.shape[1] > 1920
                image = cv2.resize(
                    image, (1920, 1080),
                    interpolation=cv2.INTER_AREA if shrink else cv2.INTER_CUBIC,
                )
            self.frames[path] = image
        return self.frames[path]

    def test_each_check_says_yes_only_on_its_pages(self):
        for name, (check, pages) in CHECKS.items():
            for path, page in self.pages.items():
                with self.subTest(check=name, picture=path):
                    said = bool(check(self.navigator, self.frame(path)))
                    self.assertEqual(page in pages, said, f"「{name}」 on a {page} picture")

    def test_no_other_page_is_taken_for_special_gameplay(self):
        # A login, title, download or loading page taken for one would end
        # the login before it was made.
        for path, page in self.pages.items():
            with self.subTest(picture=path):
                if _special(self.navigator, self.frame(path)):
                    self.assertIn(page, SPECIAL_GAMEPLAY_PAGES, path)

    def test_trade_screen_names_each_page(self):
        for path, page in self.pages.items():
            with self.subTest(picture=path):
                self.assertEqual(
                    TRADE_STATES.get(page, ScreenState.UNKNOWN),
                    self.navigator.classify_trade(self.frame(path)),
                    f"a {page} picture",
                )


if __name__ == "__main__":
    unittest.main()
