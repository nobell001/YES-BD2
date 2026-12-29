"""Player 2026-12-29: 「有的时候停留在特殊玩法，启动后会卡住，就比如昨天用完自动
魂之盘就下线后，今天上线就卡住了，貌似不会返回主页」.

Two causes, both on real pictures here:
1. After 魂之盘 the recent card on 主页 is 魂之盘.  Every task that switches
   cards through it landed in the 魂之盘 lobby, whose C / H key caps passed for
   a field, so the way round through 游戏卡珍藏集 was never taken; its own
   quick-switch button sits further left than the tool looked.
2. A fight, its 暂停 menu or its result has no page title: a tool opened there
   waited for a login that never came."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.map_trade.navigator_constants import QUICK_SWITCH_TEMPLATE
from src.tasks.trigger import AutoLoginTask as login_module
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, MatchResult
from src.utils import special_pages
from tests import test_page_lookalikes as lookalikes

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PAGES = {
    # 简中 and 繁中 client, as the game showed them.
    "soul_wager/lobby_run_under_way_cn.jpg": special_pages.SOUL_LOBBY,
    "soul_wager/lobby_board4_cleared_tw.jpg": special_pages.SOUL_LOBBY,
    "soul_wager/fight_stage1_cn.jpg": special_pages.SOUL_FIGHT,
    "soul_wager/fight_stage5_cn.jpg": special_pages.SOUL_FIGHT,
    "soul_wager/result_won_cn.jpg": special_pages.SOUL_RESULT,
    "soul_wager/result_won_tw.jpg": special_pages.SOUL_RESULT,
    "talos/pause_menu_leo_4k_as_1080.jpg": special_pages.FIGHT_MENU,
    "talos/pause_menu_tw_4k_as_1080.jpg": special_pages.FIGHT_MENU,
    "talos/leave_confirm_tw_4k_720p_as_1080.jpg": special_pages.FIGHT_LEAVE,
    "fiend_hunt/battle_end.png": special_pages.FIGHT_RESULT,
    "fiend_hunt/shots_2k_a_t07.png": special_pages.FIGHT,
    "infinite_gacha/result_michaela_cn_1080.jpg": special_pages.GACHA_RESULT,
    "infinite_gacha/result_a_tw_1080.jpg": special_pages.GACHA_RESULT,
    "redemption_tower/result_screen_2k.jpg": special_pages.TAP_RESULT,
    "doom/new_record_2k.jpg": special_pages.TAP_RESULT,
    # 2K clone 2026-12-29: a tool opened on these stayed there.
    "doom/fight_cn_720.jpg": special_pages.DOOM_FIGHT,
    "doom/fight_tw_720.jpg": special_pages.DOOM_FIGHT,
    "doom/result_tw_720.jpg": special_pages.DOOM_RESULT,
    "fiend_hunt/practice_auto_fight_tw_720.jpg": special_pages.FIGHT,
    "fiend_hunt/practice_pause_menu_tw_720.jpg": special_pages.FIGHT_MENU,
    "fiend_hunt/practice_victory_tw_720.jpg": special_pages.FIGHT_RESULT,
    "fiend_hunt/practice_battle_end_tw_720.jpg": special_pages.FIGHT_RESULT,
}
_CACHE = {}


def picture(name):
    if name not in _CACHE:
        image = cv2.imread(str(FIXTURES / name))
        if image.shape[1] != 1920:
            image = cv2.resize(image, (1920, 1080), interpolation=cv2.INTER_AREA)
        _CACHE[name] = image
    return _CACHE[name]


def box(name, x, y, width=80, height=30):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height)


@unittest.skipIf(lookalikes.ONNXPaddleOcr is None, "onnxocr not installed")
class RealPicturesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.navigator = lookalikes.navigator_with_real_ocr()

    def test_each_page_by_its_words(self):
        for name, page in PAGES.items():
            with self.subTest(picture=name):
                frame = picture(name)
                boxes = self.navigator.task.ocr(frame=frame)
                self.assertEqual(page, special_pages.name(boxes, frame.shape[0]))

    def test_each_page_counts_as_in_the_game(self):
        for name in PAGES:
            with self.subTest(picture=name):
                task = self.navigator.task
                task.capture_frame = lambda name=name: picture(name)
                self.assertTrue(recovery.in_game_page(task))

    def test_the_lobby_shows_its_quick_switch_on_both_clients(self):
        # Lower left corner (144, 997), left of where the fields have it.
        vision = self.navigator.vision
        for name in ("lobby_run_under_way_cn.jpg", "lobby_board4_cleared_tw.jpg", "lobby_board1_open_cn.jpg"):
            with self.subTest(picture=name):
                match = vision.match(picture(f"soul_wager/{name}"), QUICK_SWITCH_TEMPLATE)
                self.assertTrue(vision.passes(match, QUICK_SWITCH_TEMPLATE))
                self.assertAlmostEqual(144, match.position[0] + match.size[0] / 2, delta=6)

    def test_a_lobby_is_no_field_for_the_recent_card(self):
        for name in ("soul_wager/lobby_run_under_way_cn.jpg", "soul_wager/lobby_board4_cleared_tw.jpg",
                     "pvp/arena_lobby_cn_1080.jpg"):
            with self.subTest(picture=name):
                task = self.navigator.task
                task.capture_frame = lambda name=name: picture(name)
                self.assertTrue(recovery.field_shown(task))  # why it was taken for one
                self.assertTrue(BaseBD2Task._recent_cartridge_left_no_field(task, lambda: False))

    def test_a_real_field_still_is_one(self):
        task = self.navigator.task
        fields = [path for path, page in lookalikes.load_pages().items() if page == "field"]
        self.assertTrue(fields)
        task.capture_frame = lambda: picture(fields[0])
        self.assertFalse(BaseBD2Task._recent_cartridge_left_no_field(task, lambda: False))

    def _way_home(self, screens, moves, over_by_itself=()):
        """recover_to_home over real pictures; ``moves`` says which press
        leads on: (from, x range, y range, to)."""
        state = SimpleNamespace(at=screens[0], clicks=[], keys=[], looks=0)
        task = self.navigator.task

        def click(x, y, after_sleep=0.0, **_k):
            point = (round(x * 1920), round(y * 1080))
            state.clicks.append((state.at, point))
            for source, xs, ys, target in moves:
                if source == state.at and xs[0] <= point[0] <= xs[1] and ys[0] <= point[1] <= ys[1]:
                    state.at = target
                    return

        def capture():
            state.looks += 1
            if state.at in over_by_itself and state.looks > 12:
                state.at = over_by_itself[state.at]
            return np.full((1080, 1920, 3), 120, np.uint8) if state.at == "home" else picture(state.at)

        clock = iter(np.arange(0.0, 100000.0, 0.5))
        walker = SimpleNamespace(
            **vars(task),
        )
        walker.capture_frame = capture
        walker.operate_click = click
        walker.tap_key = lambda key, **_k: state.keys.append(key) or True
        walker.tap_escape = lambda **_k: state.keys.append("Esc") or True
        walker.release_move_keys = lambda **_k: True
        walker._ocr_box_center = lambda b: (b.x + b.width / 2, b.y + b.height / 2)
        navigator = recovery.Navigator(walker, recovery.Vision(walker))
        navigator._status = lambda *_a: None
        real_home = navigator._home_confirmation_signals
        navigator._home_confirmation_signals = lambda frame: (
            (True, 9, 200.0, "") if state.at == "home" else real_home(frame)
        )
        with (
            mock.patch.object(recovery, "Navigator", lambda *_a: navigator),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "_note_leaving_step", lambda *_a: None),
            mock.patch.object(recovery, "monotonic", lambda: float(next(clock))),
        ):
            return recovery.recover_to_home(walker), state

    def test_a_fight_left_in_its_pause_menu_is_left_not_resumed(self):
        # Every task but 塔洛斯 pressed 「继续」 here and went back into the fight.
        for menu in ("talos/pause_menu_tw_4k_as_1080.jpg", "talos/pause_menu_leo_4k_as_1080.jpg"):
            with self.subTest(picture=menu):
                question = "talos/leave_confirm_tw_4k_720p_as_1080.jpg"
                home, state = self._way_home(
                    [menu],
                    [
                        (menu, (690, 910), (975, 1035), question),
                        (question, (970, 1160), (580, 640), "home"),
                    ],
                )
                self.assertTrue(home)
                self.assertEqual([menu, question], [at for at, _point in state.clicks])

    def test_a_running_soul_wager_fight_is_waited_out(self):
        fight, result = "soul_wager/fight_stage5_cn.jpg", "soul_wager/result_won_tw.jpg"
        home, state = self._way_home([fight], [(result, (820, 960), (965, 1025), "home")], {fight: result})
        self.assertTrue(home)
        self.assertEqual([result], [at for at, _point in state.clicks])  # nothing pressed in the fight
        self.assertEqual([], state.keys)

    def test_a_result_page_is_left_by_its_own_button(self):
        for result, xs in (
            ("doom/result_tw_720.jpg", (1650, 1830)),
            ("fiend_hunt/practice_victory_tw_720.jpg", (1660, 1870)),
            ("fiend_hunt/practice_battle_end_tw_720.jpg", (1610, 1810)),
            ("fiend_hunt/battle_end.png", (1610, 1810)),
        ):
            with self.subTest(picture=result):
                home, state = self._way_home([result], [(result, xs, (980, 1040), "home")])
                self.assertTrue(home)
                self.assertEqual(1, len(state.clicks))
                self.assertEqual([], state.keys)

    def test_the_doom_fight_is_skipped_then_left(self):
        for fight in ("doom/fight_cn_720.jpg", "doom/fight_tw_720.jpg"):
            with self.subTest(picture=fight):
                result = "doom/result_tw_720.jpg"
                home, state = self._way_home(
                    [fight],
                    [(fight, (1570, 1615), (30, 75), result), (result, (1650, 1830), (980, 1040), "home")],
                )
                self.assertTrue(home)
                self.assertEqual([fight, result], [at for at, _point in state.clicks])
                self.assertEqual([], state.keys)

    def test_an_auto_fight_is_waited_out(self):
        # Back and H did nothing, Esc only switched the game's auto battle off.
        fight, result = "fiend_hunt/practice_auto_fight_tw_720.jpg", "fiend_hunt/practice_battle_end_tw_720.jpg"
        home, state = self._way_home([fight], [(result, (1610, 1810), (980, 1040), "home")], {fight: result})
        self.assertTrue(home)
        self.assertEqual([result], [at for at, _point in state.clicks])
        self.assertEqual([], state.keys)

    def test_an_auto_fight_that_never_ends_is_left_by_its_menu(self):
        fight, menu = "fiend_hunt/practice_auto_fight_tw_720.jpg", "fiend_hunt/practice_pause_menu_tw_720.jpg"
        question = "talos/leave_confirm_tw_4k_720p_as_1080.jpg"
        home, state = self._way_home(
            [fight],
            [
                (fight, (1770, 1810), (35, 75), menu),
                (menu, (690, 910), (975, 1035), question),
                (question, (970, 1160), (580, 640), "home"),
            ],
        )
        self.assertTrue(home)
        self.assertEqual([fight, menu, question], [at for at, _point in state.clicks])


class NoticeOverAFightTest(unittest.TestCase):
    def test_its_own_button_comes_before_leaving_the_fight(self):
        # 「当前并非赛季。，error:100019」 over a fight: ‖ does nothing under it.
        clicks = []
        task = SimpleNamespace(
            log_info=lambda *_a, **_k: None, sleep=lambda *_a: None,
            operate_click=lambda x, y, **_k: clicks.append((x, y)),
        )
        frame = np.zeros((1080, 1920, 3), np.uint8)
        fight = [box("TURN.7", 1618, 963), box("BATTLE", 1724, 963)]
        notice = [box("当前并非赛季。，error:100019", 760, 500, 400), box("确认", 920, 600)]
        self.assertFalse(recovery._leave_special_page(task, None, frame, fight + notice))
        self.assertEqual([], clicks)
        for _ in range(4):  # ‖ twice at most, then the usual ways
            recovery._leave_special_page(task, None, frame, fight)
        self.assertEqual(recovery.FIGHT_PAUSE_PRESSES_MAX, len(clicks))


class WordsTest(unittest.TestCase):
    def test_leave_question_on_both_clients(self):
        for title, ok in (("是否中断当前进行中的战斗？", "确认"), ("確定要停止當前戰鬥嗎？", "確認")):
            with self.subTest(title=title):
                boxes = [box(title, 800, 510, 320), box("取消", 850, 600), box(ok, 1020, 602)]
                self.assertIs(boxes[2], special_pages.leave_question(boxes))
                self.assertEqual(special_pages.FIGHT_LEAVE, special_pages.name(boxes, 1080))

    def test_another_question_is_not_answered_with_yes(self):
        for title in ("是否使用钻石购买？", "是否退出游戏？", "重置通关记录"):
            with self.subTest(title=title):
                boxes = [box(title, 800, 510, 320), box("取消", 850, 600), box("确认", 1020, 602)]
                self.assertIsNone(special_pages.leave_question(boxes))

    def test_a_field_battles_run_away_menu_is_not_left(self):
        # 撞怪逃跑 is for 跑图 and 偷窃 only (Leo 2026-10-23).
        boxes = [box("暂停", 920, 200), box("逃跑", 770, 990), box("重新挑战", 960, 990), box("点击继续", 1180, 990)]
        self.assertIsNone(special_pages.menu_leave(boxes))

    def test_the_practice_menu_and_the_results_on_both_clients(self):
        for end, go_on, damage, leave in (
            ("练习结束", "点击继续", "最终伤害", "离开"), ("練習結束", "繼續", "最終傷害", "離開"),
        ):
            with self.subTest(client=leave):
                menu = [box("暂停", 920, 200), box(end, 750, 990), box("重新挑战", 960, 990), box(go_on, 1180, 990)]
                self.assertIs(menu[1], special_pages.menu_leave(menu))
                result = [box("RESULT", 1400, 50), box(damage, 1370, 130), box(leave, 1690, 993)]
                self.assertEqual(special_pages.DOOM_RESULT, special_pages.name(result, 1080))
                self.assertIs(result[2], special_pages.result_leave(result, 1080))

    def test_the_result_leave_is_its_bottom_button_only(self):
        # A page's 「返回」 further up, or a sentence with the word, is not it.
        boxes = [box("返回", 100, 40), box("离开后不会保存战斗记录", 900, 990, 400), box("重新挑战", 1480, 1000)]
        self.assertIsNone(special_pages.result_leave(boxes, 1080))

    def test_an_events_fight_count_is_not_dooms(self):
        for words in (["目前於5次之中進行3次"], ["进行5次中的3次"], ["TOTAL DAMAGE", "120,000"]):
            with self.subTest(words=words):
                boxes = [box(word, 900, 40 + 60 * i) for i, word in enumerate(words)]
                self.assertEqual("", special_pages.name(boxes, 1080))

    def test_login_words_are_no_special_page(self):
        for words in (["TOUCH TO START"], ["正在下载", "35%"], ["使用条款", "同意"], ["CONFIRM", "BrownDustX"], []):
            with self.subTest(words=words):
                boxes = [box(word, 900, 40 + 60 * i) for i, word in enumerate(words)]
                self.assertEqual("", special_pages.name(boxes, 1080))


class QuickSwitchFromLobbyTest(unittest.TestCase):
    def _task(self, events, *, key_opens):
        state = SimpleNamespace(open=False)

        def tap(key, after_sleep=0.0):
            events.append(key)
            state.open = key_opens
            return True

        task = SimpleNamespace(
            info_set=lambda *_a: None, log_info=lambda *_a, **_k: None, tap_key=tap,
            _quick_switch_from_collection=lambda *_a: events.append("collection") or True,
        )
        return task, lambda: state.open

    def test_the_key_first_then_the_collection(self):
        for key_opens, expected in ((True, ["P"]), (False, ["P", "collection"])):
            with self.subTest(key_opens=key_opens):
                events = []
                task, shown = self._task(events, key_opens=key_opens)
                self.assertTrue(BaseBD2Task._quick_switch_from_lobby(task, lambda: False, lambda: False, shown))
                self.assertEqual(expected, events)


class LoginTest(unittest.TestCase):
    """The tool opened while the game stands in a fight."""

    BOXES = {
        "简中": [box("关卡阶段 1/5", 880, 490), box("挑战次数 4/5", 880, 600), box("离开", 838, 980)],
        "繁中": [box("關卡階段 1/5", 880, 490), box("挑戰次數 4/5", 880, 600), box("離開", 838, 980)],
    }

    def _task(self, *, waiting, state="waiting"):
        task = AutoLoginTask.__new__(AutoLoginTask)
        task._finished, task._state = False, state
        task.home_trips, task.logged_in = 0, False
        task.log_info = lambda *_a, **_k: None
        task._gated_batch_waiting = lambda: waiting
        task._release_login_gated_batch = lambda: None
        task._set_stage = task._set_action = lambda *_a: None
        task.mark_logged_in = lambda: setattr(task, "logged_in", True)

        def home():
            task.home_trips += 1
            return False

        task._finish_by_recovery = home
        return task

    def test_second_look_ends_the_wait(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        for client, boxes in self.BOXES.items():
            with self.subTest(client=client):
                task = self._task(waiting=False)
                self.assertFalse(task._already_in_special_page(frame, boxes))  # one read is not enough
                self.assertFalse(task.logged_in)
                self.assertTrue(task._already_in_special_page(frame, boxes))
                self.assertTrue(task.logged_in and task._finished)

    def test_a_waiting_run_is_taken_home_not_every_round(self):
        now = [1000.0]
        frame = np.zeros((1080, 1920, 3), np.uint8)
        with mock.patch.object(login_module, "monotonic", lambda: now[0]):
            task = self._task(waiting=True)
            for _ in range(5):
                task._already_in_special_page(frame, self.BOXES["繁中"])
            self.assertEqual(1, task.home_trips)
            now[0] += login_module.SPECIAL_PAGE_RETRY_SECONDS
            task._already_in_special_page(frame, self.BOXES["繁中"])
            self.assertEqual(2, task.home_trips)

    def test_a_dark_fight_taken_for_the_browndustx_panel_is_looked_at_too(self):
        miss = MatchResult(-1.0, (0, 0), (0, 0), pixel_score=-1.0)
        task = self._task(waiting=True)
        task.config, task._no_login_signal_since = {}, None
        task.info_set = lambda *_a: None
        task.log_warning = lambda *_a, **_k: None
        task._login_page_ocr = lambda _frame: (self.BOXES["简中"], "")
        for name in ("_maintenance_blocks", "_terms_dialog_blocks", "_server_notice_blocks",
                     "_is_browndustx_confirm", "_title_without_touch", "_already_fishing",
                     "_quiet_prelogin_recovery", "_rest_when_nobody_waits"):
            setattr(task, name, lambda *_a: False)
        task._find_update_download_button = task._find_browndustx_confirm_ocr_box = lambda *_a: None
        task._download_progress_text = lambda *_a: ""
        task._match = lambda *_a: miss
        task._is_browndustx_present = lambda *_a: True
        frame = np.zeros((1080, 1920, 3), np.uint8)
        task._wait_browndustx_then_login(frame)
        task._wait_browndustx_then_login(frame)
        self.assertEqual("browndustx", task._state)
        self.assertEqual(1, task.home_trips)


if __name__ == "__main__":
    unittest.main()
