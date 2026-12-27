"""镜中之战 背景模式 (game update 2026-12-05, Leo 「現在鏡中之戰要用這個背景模式」).

Frame facts from Leo's 4K 繁中 screenshots of 2026-12-05 (see
src/utils/pvp_repeat.py).  繁中 text goes through the tool's 繁→简 step the
way OCR results do (game_text.to_tool_text); the 简中 client's word for
重复战斗 is 反复战斗 (its result popup reads 反复战斗结果).
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.utils.game_text import to_tool_text
from src.utils.pvp_repeat import (
    DONE,
    MODE_PVP,
    RUNNING,
    RepeatState,
    background_row_read,
    merge_states,
    parse_repeat_state,
    started_toast_read,
)

FIXTURES = Path(__file__).parent / "fixtures" / "pvp"


def tw(text: str) -> str:
    return to_tool_text(text, traditional_client=True)


def cn(text: str) -> str:
    return to_tool_text(text, traditional_client=False)


class RepeatStateWordsTest(unittest.TestCase):
    def test_tw_icon_and_card_while_running(self):
        icon = parse_repeat_state(tw("我的小屋 好友 公會 0/3 重複戰鬥 每日結算"))
        self.assertEqual(RepeatState(RUNNING, 0, 3), icon)
        card = parse_repeat_state(tw("重複戰鬥中 2/3"))
        self.assertEqual(RepeatState(RUNNING, 2, 3), card)

    def test_tw_icon_and_card_when_finished(self):
        self.assertEqual(DONE, parse_repeat_state(tw("完成 重複戰鬥")).state)
        card = parse_repeat_state(tw("重複戰鬥完成 3/3"))
        self.assertEqual(RepeatState(DONE, 3, 3), card)

    def test_cn_words_from_the_live_test(self):
        # Leo's 4K 简中 client 2026-12-05 (frames in .local-dev/bg-1205).
        self.assertEqual(RepeatState(RUNNING, 0, 3), parse_repeat_state(cn("0/3 自动战斗")))
        self.assertEqual(RepeatState(RUNNING, 0, 3), parse_repeat_state(cn("自动战斗中 0/3")))
        self.assertEqual(DONE, parse_repeat_state(cn("完成 自动战斗")).state)
        self.assertEqual(RepeatState(DONE, 3, 3), parse_repeat_state(cn("自动战斗结束 3/3")))
        self.assertTrue(started_toast_read(cn("镜中之战自动战斗已开始。")))
        self.assertFalse(started_toast_read(cn("自动战斗 1次")))

    def test_cn_words(self):
        self.assertEqual(RUNNING, parse_repeat_state(cn("0/3 反复战斗")).state)
        self.assertEqual(RUNNING, parse_repeat_state(cn("反复战斗中 1/3")).state)
        self.assertEqual(DONE, parse_repeat_state(cn("完成 反复战斗")).state)
        self.assertEqual(DONE, parse_repeat_state(cn("反复战斗完成 3/3")).state)

    def test_a_full_count_without_its_done_word_is_finished(self):
        self.assertEqual(DONE, parse_repeat_state(cn("反复战斗 3/3")).state)

    def test_plain_home_has_no_repeat_battle(self):
        self.assertIsNone(parse_repeat_state(tw("我的小屋 好友 公會 每日結算 格魯Talk 親密度 街機遊戲")))
        self.assertIsNone(parse_repeat_state(cn("我的小屋 好友 公会 每日结算 格鲁Talk 亲密度 街机游戏")))
        self.assertIsNone(parse_repeat_state(""))

    def test_done_on_either_place_wins(self):
        running = RepeatState(RUNNING, 2, 3)
        done = RepeatState(DONE, 3, 3)
        self.assertEqual(done, merge_states(running, done))
        self.assertEqual(running, merge_states(None, running))
        self.assertIsNone(merge_states(None, None))


class BackgroundRowTest(unittest.TestCase):
    def test_tw_row(self):
        self.assertTrue(background_row_read(tw("背景模式")))
        self.assertTrue(
            background_row_read(
                tw("啟用後，開始戰鬥時，鏡中之戰和黃金競技場的重複戰鬥將在背景中持續進行。")
            )
        )

    def test_cn_row(self):
        self.assertTrue(background_row_read(cn("背景模式")))
        self.assertTrue(background_row_read(cn("后台模式")))

    def test_other_rows_are_not_it(self):
        self.assertFalse(background_row_read(tw("戰鬥自動跳過 第一回合結束後，戰鬥將自動跳過。")))
        self.assertFalse(background_row_read(cn("战斗自动跳过")))
        self.assertFalse(background_row_read(""))


def _task():
    from src.tasks.PVPTask import PVPTask

    task = object.__new__(PVPTask)
    task.config = {"启用": True, "竞技场战斗倍数": 1, "战斗场数": "3"}
    task.info_set = lambda *a: None
    task.log_info = lambda *a, **k: None
    task.log_warning = lambda *a, **k: None
    task.log_completion = lambda *a, **k: None
    task.sleep = lambda *a: None
    task.done_already_note = ""
    return task


class DialogSwitchesOnLeoFrameTest(unittest.TestCase):
    """The 2026-12-05 dialog (Leo's 4K 繁中 frame, only the dialog kept)."""

    def setUp(self):
        from src.tasks.PVPTask import PVPTask

        self.frame = cv2.imread(str(FIXTURES / "auto_battle_dialog_background_on_tw_1080.png"))
        self.assertIsNotNone(self.frame)
        self.task = _task()
        self.task.capture_frame = lambda: self.frame
        self.PVPTask = PVPTask

    def test_free_switch_is_read_at_its_new_place(self):
        # The frame has 仅使用免费 off (knob left, no yellow).
        self.assertEqual("off", self.PVPTask._free_ap_switch_knob_side(self.task))
        self.assertLess(self.PVPTask._free_ap_switch_ratio(self.task), 0.05)

    def test_background_switch_reads_on(self):
        from src.tasks.PVPTask import PVP_BACKGROUND_SWITCH_SCREEN_ROI

        ratio = self.PVPTask._switch_ratio(self.task, PVP_BACKGROUND_SWITCH_SCREEN_ROI, "k", "l")
        self.assertGreater(ratio, 0.05)
        side = self.PVPTask._switch_knob_side(self.task, PVP_BACKGROUND_SWITCH_SCREEN_ROI, "k")
        self.assertEqual("on", side)

    def test_old_free_switch_place_is_now_another_row(self):
        # The pre-update point (2560×1440 y 557) now holds the grey 战斗自动跳过
        # switch: neither yellow nor a clear knob, never the free switch.
        from src.utils.colour_rules import switch_knob_side

        crop = self.PVPTask._crop_screen_reference(self.frame, (1680, 535, 120, 55))
        middle = (1735 - 1680) / 120 * crop.shape[1]
        self.assertNotEqual("off", switch_knob_side(crop, middle))

    def test_presses_land_on_the_new_buttons(self):
        from src.tasks.PVPTask import (
            PVP_BACKGROUND_SWITCH_SCREEN_POINT,
            PVP_BATTLE_START_SCREEN_POINT,
            PVP_FREE_AP_SWITCH_SCREEN_POINT,
        )

        height, width = self.frame.shape[:2]

        def pixel(point):
            x, y = point
            return self.frame[round(y * height / 1440), round(x * width / 2560)]

        # 开始战斗 is a bright blue-white button; the switches' tracks are
        # lighter than the dark dialog behind them.
        self.assertGreater(int(pixel(PVP_BATTLE_START_SCREEN_POINT).mean()), 150)
        self.assertGreater(int(pixel(PVP_BACKGROUND_SWITCH_SCREEN_POINT).max()), 120)
        self.assertGreater(int(pixel(PVP_FREE_AP_SWITCH_SCREEN_POINT).max()), 60)


class EnsureBackgroundModeTest(unittest.TestCase):
    def _run(self, row_text, ratios):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        presses = []
        task.capture_frame = lambda: object()
        task._ocr_text = lambda *_a, **_k: row_text
        values = iter(ratios)
        last = {"v": 0.0}

        def ratio(*_a):
            last["v"] = next(values, last["v"])
            return last["v"]

        task._switch_ratio = ratio
        task._switch_knob_side = lambda *_a: None
        task._click_screen_reference = lambda *a, **k: presses.append(a)
        return PVPTask._ensure_background_mode(task), presses

    def test_row_not_read_presses_nothing(self):
        on, presses = self._run("战斗自动跳过", [0.0])
        self.assertFalse(on)
        self.assertEqual([], presses)

    def test_already_on_is_left_alone(self):
        on, presses = self._run(tw("背景模式"), [0.2])
        self.assertTrue(on)
        self.assertEqual([], presses)

    def test_off_is_pressed_once(self):
        from src.tasks.PVPTask import PVP_BACKGROUND_SWITCH_SCREEN_POINT

        on, presses = self._run(cn("背景模式"), [0.0, 0.0, 0.2, 0.2, 0.2])
        self.assertTrue(on)
        self.assertEqual([PVP_BACKGROUND_SWITCH_SCREEN_POINT], presses)


class RunInBackgroundTest(unittest.TestCase):
    def _run(self, state, home_seen=True, background_on=True):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._repeat_before_start = lambda: False
        task._ensure_pvp_hub = lambda: True
        seen = []

        def start(_multiplier):
            task._background_on = background_on
            task._verified_battles = 3
            return state

        task._start_auto_battle = start
        task._background_home_seen = lambda: seen.append("home look") or home_seen
        task._wait_result_and_leave = lambda *_a: seen.append("result wait") or True
        return PVPTask.run(task), task, seen

    def test_background_start_ends_the_task_without_waiting(self):
        ok, task, seen = self._run("background")
        self.assertTrue(ok)
        self.assertTrue(task.background_pending)
        self.assertEqual(3, task._background_battles)
        self.assertEqual([], seen)

    def test_started_with_background_on_looks_for_home_first(self):
        ok, task, seen = self._run("started", home_seen=True)
        self.assertTrue(ok)
        self.assertTrue(task.background_pending)
        self.assertEqual(["home look"], seen)

    def test_game_fought_in_front_waits_for_the_result_as_before(self):
        ok, task, seen = self._run("started", home_seen=False)
        self.assertTrue(ok)
        self.assertFalse(task.background_pending)
        self.assertEqual(["home look", "result wait"], seen)

    def test_background_off_is_the_old_way(self):
        ok, task, seen = self._run("started", background_on=False)
        self.assertTrue(ok)
        self.assertFalse(task.background_pending)
        self.assertEqual(["result wait"], seen)

    def test_battle_start_state_sees_home_with_the_icon(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._background_on = True
        task.capture_frame = lambda: object()
        task._ocr_text = lambda *_a, **_k: ""
        task._season_settling_toast = lambda _f: False
        task._repeat_state_on = lambda _f: RepeatState(RUNNING, 0, 3)
        self.assertEqual("background", PVPTask._battle_start_state(task, 1))
        task._background_on = False
        self.assertIsNone(PVPTask._battle_start_state(task, 1))


class NoticeOverHomeAfterStartTest(unittest.TestCase):
    """2K 2026-12-25: 「MERRY CHRISTMAS」 came up as the game went back to 主页."""

    def _look(self, notice_looks):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        state = {"left": notice_looks, "taps": 0, "now": 0.0}
        task.capture_frame = lambda: np.full((90, 160, 3), 120, np.uint8)
        task._ocr_text = lambda *_a, **_k: ""
        task._repeat_state_on = lambda _f: None if state["left"] else RepeatState(RUNNING, 0, 1)
        task._home_confirmation_signals = lambda _f: (False, 2, 60.0, "抽抽乐")
        task._home_p95_threshold = lambda: 185.0

        def clear(**signals):
            self.assertLess(signals["brightness"], signals["brightness_threshold"])
            state["taps"] += 1
            state["left"] -= 1
            return True

        def sleep(seconds):
            state["now"] += seconds

        task.clear_temporary_home_announcement_if_needed = clear
        task.sleep = sleep
        with mock.patch("src.tasks.PVPTask.monotonic", lambda: state["now"]):
            return PVPTask._background_home_seen(task), state["taps"]

    def test_notices_are_closed_then_the_icon_is_seen(self):
        self.assertEqual((True, 2), self._look(2))

    def test_a_notice_that_stays_is_not_tapped_for_ever(self):
        from src.tasks.PVPTask import PVP_START_NOTICE_CLEARS

        self.assertEqual((False, PVP_START_NOTICE_CLEARS), self._look(99))


class BeforeStartTest(unittest.TestCase):
    def test_still_running_is_done_already(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._repeat_now = lambda: RepeatState(RUNNING, 1, 3, MODE_PVP)
        task._open_repeat_result = lambda _r: self.fail("must not press")
        self.assertTrue(PVPTask._repeat_before_start(task))
        self.assertIn("还在后台", task.done_already_note)

    def test_finished_one_is_opened_then_the_run_goes_on(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        opened = []
        task._repeat_now = lambda: RepeatState(DONE, 3, 3)
        task._open_repeat_result = lambda r: opened.append(r) or True
        self.assertFalse(PVPTask._repeat_before_start(task))
        self.assertEqual(1, len(opened))

    def test_nothing_on_home(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._repeat_now = lambda: None
        self.assertFalse(PVPTask._repeat_before_start(task))


class FinishBackgroundBattleTest(unittest.TestCase):
    def _task(self, states):
        import src.tasks.recovery as recovery

        task = _task()
        task.background_pending = True
        task._background_battles = 3
        task._background_started_at = None
        values = iter(states)
        task._repeat_now = lambda: next(values)
        opened = []

        def open_result(state):
            opened.append(state)
            task.background_pending = False
            return True

        task._open_repeat_result = open_result
        self._old = recovery.recover_to_home
        recovery.recover_to_home = lambda _t: True
        self.addCleanup(setattr, recovery, "recover_to_home", self._old)
        return task, opened

    def test_done_is_opened(self):
        from src.tasks.PVPTask import PVPTask

        task, opened = self._task([RepeatState(DONE, 3, 3)])
        self.assertTrue(PVPTask.finish_background_battle(task, "test"))
        self.assertEqual([RepeatState(DONE, 3, 3)], opened)
        self.assertFalse(task.background_pending)

    def test_still_running_is_left_alone_without_waiting(self):
        # Leo 2026-12-05 「要看到完成才點開 不然都不用管」.
        from src.tasks.PVPTask import PVPTask

        task, opened = self._task([RepeatState(RUNNING, 1, 3)])
        self.assertFalse(PVPTask.finish_background_battle(task, "test"))
        self.assertEqual([], opened)

    def test_icon_gone_means_nothing_left(self):
        from src.tasks.PVPTask import PVPTask

        task, opened = self._task([None, None])
        self.assertTrue(PVPTask.finish_background_battle(task, "test"))
        self.assertEqual([], opened)
        self.assertFalse(task.background_pending)

    def test_nothing_pending_does_nothing(self):
        from src.tasks.PVPTask import PVPTask

        task, opened = self._task([])
        task.background_pending = False
        self.assertTrue(PVPTask.finish_background_battle(task))
        self.assertEqual([], opened)


class ResultPopupWordsTest(unittest.TestCase):
    def _hits(self, text):
        from src.tasks.PVPTask import PVP_RESULT_PARTIAL_MATCHES, PVPTask

        task = _task()
        patterns = PVPTask._repeat_result_patterns(task)
        return PVPTask._ocr_pattern_match_count(text, patterns), PVP_RESULT_PARTIAL_MATCHES

    def test_cn_popup_from_the_live_test(self):
        hits, need = self._hits(
            cn("X 反复战斗结果 胜利分2667 已完成3次的战斗。 攻击战绩 3胜0负胜率100% 积分变化 +积分28 斗魂奖牌总获得量 57")
        )
        self.assertGreaterEqual(hits, need)

    def test_tw_popup_from_leo_screenshot(self):
        hits, need = self._hits(
            tw("重複戰鬥結果 積分2610 已完成3次的戰鬥。 攻擊戰績 3勝0負・勝率100% 積分變化 +積分29 鬥志的獎牌總獲得量 57")
        )
        self.assertGreaterEqual(hits, need)

    def test_home_is_not_the_popup(self):
        hits, need = self._hits(cn("我的小屋 好友 公会 完成 自动战斗 每日结算"))
        self.assertLess(hits, need)


class ReportProgressTest(unittest.TestCase):
    """Leo 2026-12-05 「報表出來時還沒打完 報表要寫進度」「鏡中之戰 17/20 類似這樣」."""

    def setUp(self):
        from src.tasks import run_report

        self.run_report = run_report
        self._old = run_report._active
        run_report._active = {"rows": [{"key": "自动PVP", "note": ""}], "current": None}
        self.addCleanup(setattr, run_report, "_active", self._old)

    def note(self):
        return self.run_report._active["rows"][0]["note"]

    def test_latest_progress_replaces_the_last(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        PVPTask._report_progress(task, RepeatState(RUNNING, 0, 20))
        self.assertEqual("后台战斗 0/20", self.note())
        PVPTask._report_progress(task, RepeatState(RUNNING, 17, 20))
        self.assertEqual("后台战斗 17/20", self.note())
        PVPTask._report_progress(task, RepeatState(DONE, 20, 20))
        self.assertEqual("后台战斗已打完 20/20", self.note())

    def test_done_icon_without_count_keeps_the_total(self):
        # Leo's 4K 简中 daily 2026-12-05: the finished icon reads only
        # 「完成 自动战斗」, so the row lost its 28/28.
        from src.tasks.PVPTask import PVPTask

        task = _task()
        PVPTask._report_progress(task, RepeatState(RUNNING, 26, 28))
        PVPTask._report_progress(task, parse_repeat_state(cn("完成 自动战斗")))
        self.assertEqual("后台战斗已打完 28/28", self.note())

    def test_done_icon_without_count_uses_battles_set_at_start(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._background_battles = 28
        PVPTask._report_progress(task, parse_repeat_state(tw("完成 重複戰鬥")))
        self.assertEqual("后台战斗已打完 28/28", self.note())

    def test_done_icon_without_any_total_says_done_only(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        PVPTask._report_progress(task, parse_repeat_state(cn("完成 自动战斗")))
        self.assertEqual("后台战斗已打完", self.note())

    def test_other_notes_stay(self):
        from src.tasks.PVPTask import PVPTask

        self.run_report._active["rows"][0]["note"] = "点了画面没动"
        PVPTask._report_progress(_task(), RepeatState(RUNNING, 1, 3))
        self.assertEqual("点了画面没动，后台战斗 1/3", self.note())


class DailyBatchHookTest(unittest.TestCase):
    def test_batch_finishes_only_a_pending_background_battle(self):
        from src.tasks.DailyBatchTask import DailyBatchTask

        calls = []

        class Pvp:
            background_pending = True

            def finish_background_battle(self, why):
                calls.append(why)
                return True

        batch = object.__new__(DailyBatchTask)
        batch.info_set = lambda *a: None
        batch.log_error = lambda *a, **k: None
        pvp = Pvp()
        batch._child_task = lambda _cls: pvp
        DailyBatchTask._finish_background_pvp(batch, "领取任务奖励之前")
        self.assertEqual(["领取任务奖励之前"], calls)
        pvp.background_pending = False
        DailyBatchTask._finish_background_pvp(batch, "结束前")
        self.assertEqual(["领取任务奖励之前"], calls)

    def test_mission_and_vote_items_wait_for_it(self):
        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN, PVP_FINISH_BEFORE_KEYS

        keys = [child.config_key for child in DAILY_BATCH_CHILDREN]
        for key in PVP_FINISH_BEFORE_KEYS:
            self.assertIn(key, keys)
            self.assertGreater(keys.index(key), keys.index("自动PVP"))


if __name__ == "__main__":
    unittest.main()
