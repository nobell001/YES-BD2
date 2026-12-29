import itertools
import unittest

from src.utils.cartridge_quick_switch import QUICK_SWITCH_STABLE_FRAMES
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

from src.tasks.BaseBD2Task import (
    FIEND_HUNT_REWARD_DISMISS_TEXT,
    FIEND_HUNT_REWARD_TITLE,
    GOLDEN_ARENA_REWARD_TITLE,
    RECENT_CARTRIDGE_SPECIAL_PAGE_SECONDS,
    RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD,
    RECENT_PVP_CARTRIDGE_TEMPLATE_FILE,
    RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD,
    RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD,
    CartridgeSpecialPageResult,
)
from src.tasks.BaseBD2Task import TEMPLATE_DIR as RECENT_CARTRIDGE_TEMPLATE_DIR
from src.tasks.BD2MapCollectionProbeTask import BD2MapCollectionProbeTask
from src.tasks.map_trade.navigator_constants import CHAPTER_HOME_POINT
from src.tasks.MapCollectionTask import MapCollectionTask
from src.tasks.MapTradeTask import MapTradeTask
from src.tasks.PVPTask import (
    HOME_GACHA_OCR_ROI,
    LOADING_TEMPLATE,
    PVP_AP_SHORTAGE_CLOSE_ATTEMPTS,
    PVP_REWARD_PAGE_MAX_TAPS,
    PVP_AP_SHORTAGE_CLOSE_PATTERNS,
    PVP_AUTO_BATTLE_CLICK_REFERENCE,
    PVP_AUTO_BATTLE_MENU_VERIFY_SECONDS,
    PVP_AUTO_BATTLE_SCREEN_ROI,
    PVP_BACK_HOME_REFERENCE_POINT,
    PVP_BATTLE_STUCK_SECONDS,
    PVP_BATTLE_START_SCREEN_POINT,
    PVP_BATTLE_START_FIRST_LOOK,
    PVP_CARTRIDGE_SLOT_POINT,
    PVP_CLICK_VERIFY_ATTEMPTS,
    PVP_FAILURE_LEAVE_REFERENCE_ROI,
    PVP_FREE_AP_SWITCH_SCREEN_POINT,
    PVP_HUB_SPECIAL_PAGE_GRACE_SECONDS,
    PVP_LOC_RESET_TEMPLATE,
    PVP_MEDALS_TEMPLATE,
    PVP_MULTIPLIER_1_OPTION_SCREEN_POINT,
    PVP_MULTIPLIER_40_OPTION_SCREEN_POINT,
    PVP_MULTIPLIER_BUTTON_SCREEN_POINT,
    PVP_MULTIPLIER_CONFIRM_SCREEN_POINT,
    PVP_MULTIPLIER_OCR_REFERENCE_ROI,
    PVP_RANK_CONFIRM_SETTLE_SECONDS,
    PVP_RANK_PAGE_AFTER_CLICK_SECONDS,
    PVP_RESULT_CLOSE_AFTER_SECONDS,
    PVP_RESULT_CLOSE_SCREEN_POINT,
    PVP_RESULT_SCREEN_ROI,
    PVP_SEASON_REWARD_AFTER_CLICK_SECONDS,
    PVP_STAGE_CLICK_REFERENCE_OFFSET,
    PVP_STAGE_TEMPLATE,
    PVP_SUCCESS_LEAVE_REFERENCE_ROI,
    QUICK_PACK_TEMPLATE,
    QUICK_SWITCH_PAGE_PATTERNS,
    REFERENCE_HEIGHT,
    REFERENCE_WIDTH,
    TEMPLATE_DIR,
    PVPTask,
)
from src.tasks.SquareGoddessTask import SquareGoddessTask
from src.utils import task_vision
from src.utils.cartridge_quick_switch import (
    BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
    BATTLE_GAMEPLAY_CATEGORY_LABEL,
    BATTLE_GAMEPLAY_CATEGORY_OCR_ROI,
    GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO,
)
from src.utils.image_utils import candidate_scales


class FiendRewardEntryTest(unittest.TestCase):
    def make_task(self, screens, *, size=(1920, 1080), recent_pvp=False):
        task = object.__new__(SquareGoddessTask)
        task._executor = SimpleNamespace(method=SimpleNamespace(width=size[0], height=size[1]))
        task.info_set = Mock()
        task._sleep_after_recognition = lambda: None
        task._recent_cartridge_is_pvp = lambda: recent_pvp
        task._is_beijing_monday = lambda: False
        task._save_flow_diagnostic = Mock()
        self.now = 0.0
        self.clicks = []
        self.screen_index = 0

        def sleep(seconds):
            self.now += seconds

        def click(x, y, after_sleep=0.0):
            self.clicks.append((x, y))
            sleep(after_sleep)

        def ocr_boxes():
            screen = screens[min(self.screen_index, len(screens) - 1)]
            self.screen_index += 1
            return screen

        task.sleep = sleep
        task.operate_click = click
        task._recent_cartridge_ocr_boxes = ocr_boxes
        self.clock = patch("src.tasks.BaseBD2Task.monotonic", side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        return task

    @staticmethod
    def reward_boxes(size=(1920, 1080)):
        width, height = size
        return [
            SimpleNamespace(name="魔兽追踪者赛季奖励", x=0, y=0, width=100, height=40),
            SimpleNamespace(
                name="奖励已发放至背包。", x=width * 0.6, y=height * 0.75,
                width=width * 0.1, height=height * 0.04,
            ),
        ]

    @staticmethod
    def normal_boxes():
        return [SimpleNamespace(name="酒馆", x=0, y=0, width=50, height=20)]

    @staticmethod
    def arena_reward_boxes(size=(1920, 1080)):
        width, height = size
        return [
            SimpleNamespace(name="黄金竞技场体验赛季42奖励", x=width * 0.5,
                            y=height * 0.23, width=width * 0.32, height=height * 0.05),
            SimpleNamespace(name="奖励已通过邮件发放。", x=width * 0.6,
                            y=height * 0.78, width=width * 0.15, height=height * 0.04),
        ]

    def test_arena_reward_closes_before_quick_switch_on_non_pvp_cartridge(self):
        for size in ((1920, 1080), (1280, 720)):
            with self.subTest(size=size):
                reward = self.arena_reward_boxes(size)
                task = self.make_task(
                    [reward, reward, [], self.normal_boxes(), self.normal_boxes()],
                    size=size,
                )
                quick = Mock(return_value=True)
                self.assertTrue(
                    task.open_cartridge_quick_switcher(lambda: True, quick, lambda: True)
                )
                self.assertEqual(2, len(self.clicks))
                self.assertAlmostEqual(0.675, self.clicks[1][0])
                self.assertAlmostEqual(0.8, self.clicks[1][1])
                task.info_set.assert_any_call(GOLDEN_ARENA_REWARD_TITLE, "已确认关闭")
                quick.assert_called_once()

    def test_arena_reward_requires_same_frame_pair_and_confirmed_close(self):
        title, action = self.arena_reward_boxes()
        for screens, expected_clicks in (
            ([[title]], 0),
            ([[action]], 0),
            ([[title], [action]], 0),
            ([[title, action]], 1),
            ([[title, action], self.normal_boxes(), [title, action]], 1),
        ):
            with self.subTest(screens=screens):
                task = self.make_task(screens)
                quick = Mock(return_value=True)
                self.assertFalse(
                    task.open_cartridge_quick_switcher(lambda: True, quick, lambda: True)
                )
                self.assertEqual(1 + expected_clicks, len(self.clicks))
                quick.assert_not_called()

    def test_reward_closes_once_before_quick_switch_on_any_recent_cartridge(self):
        for size, recent_pvp in (((1920, 1080), False), ((1280, 720), True)):
            with self.subTest(size=size, recent_pvp=recent_pvp):
                reward = self.reward_boxes(size)
                task = self.make_task(
                    [reward, reward, [], self.normal_boxes(), self.normal_boxes()],
                    size=size, recent_pvp=recent_pvp,
                )

                def quick_switch():
                    self.assertGreaterEqual(self.screen_index, 5)
                    return True

                confirm = Mock(return_value=True)
                self.assertTrue(
                    task.open_cartridge_quick_switcher(lambda: True, quick_switch, confirm)
                )
                self.assertEqual(2, len(self.clicks))
                self.assertAlmostEqual(0.65, self.clicks[1][0])
                self.assertAlmostEqual(0.77, self.clicks[1][1])
                task.info_set.assert_any_call(FIEND_HUNT_REWARD_TITLE, "已确认关闭")
                confirm.assert_called_once()

    def test_reward_must_close_before_searching_quick_switch(self):
        reward = self.reward_boxes()
        for screens in ([reward], [reward, []], [reward, self.normal_boxes(), reward]):
            with self.subTest(screens=screens):
                task = self.make_task(screens)
                quick = Mock(return_value=True)
                confirm = Mock(return_value=True)
                self.assertFalse(task.open_cartridge_quick_switcher(lambda: True, quick, confirm))
                self.assertEqual(2, len(self.clicks))
                quick.assert_not_called()
                confirm.assert_not_called()
                task._save_flow_diagnostic.assert_called_once_with("cartridge_quick_switch_failed")

    def test_partial_or_cross_frame_reward_words_never_trigger_click(self):
        title, action = self.reward_boxes()
        for screens in ([[title]], [[action]], [[title], [action]]):
            with self.subTest(screens=screens):
                task = self.make_task(screens)
                self.assertIs(
                    CartridgeSpecialPageResult.BLOCKED,
                    task._handle_recent_cartridge_special_pages(allow_pvp_pages=False),
                )
                self.assertEqual([], self.clicks)

    def test_non_pvp_cartridge_does_not_act_on_pvp_season_reward(self):
        # Rank pages (恭喜晋级/段位下滑 + 确认) are closed on every entry since
        # 2026-12-05 (tests/test_rank_popup_any_cartridge_1205.py); the season
        # reward stays with the PVP picture check.
        task = self.make_task([[
            SimpleNamespace(name="赛季奖励", x=800, y=300, width=200, height=50),
            SimpleNamespace(name="点击画面即可返回", x=800, y=900, width=300, height=40),
        ]])
        self.assertIs(
            CartridgeSpecialPageResult.ABSENT,
            task._handle_recent_cartridge_special_pages(allow_pvp_pages=False),
        )
        self.assertEqual([], self.clicks)

    def test_late_reward_recovers_after_quick_switch_timeout_without_reentering_home(self):
        task = self.make_task([self.normal_boxes()])
        home = Mock(return_value=True)
        quick = Mock()

        def click_quick():
            if quick.call_count == 1:
                screens = iter([self.reward_boxes(), self.normal_boxes(), self.normal_boxes()])
                task._recent_cartridge_ocr_boxes = lambda: next(screens, self.normal_boxes())
                return False
            return True

        quick.side_effect = click_quick
        self.assertTrue(task.open_cartridge_quick_switcher(home, quick, lambda: True))
        home.assert_called_once()
        self.assertEqual(2, quick.call_count)
        self.assertEqual(2, len(self.clicks))

    def test_reward_after_lost_entry_retry_is_also_dismissed(self):
        task = self.make_task([self.normal_boxes()])
        home = Mock()

        def confirm_home():
            if home.call_count == 2:
                screens = iter([self.reward_boxes(), self.normal_boxes(), self.normal_boxes()])
                task._recent_cartridge_ocr_boxes = lambda: next(screens, self.normal_boxes())
            return True

        home.side_effect = confirm_home
        quick = Mock(side_effect=[False, True])
        self.assertTrue(task.open_cartridge_quick_switcher(home, quick, lambda: True))
        self.assertEqual(3, len(self.clicks))
        self.assertAlmostEqual(0.65, self.clicks[-1][0])


class PVPTaskHelperTest(unittest.TestCase):
    def test_quick_switch_searches_both_regions_and_rejects_middle(self):
        template = np.random.default_rng(42).integers(30, 240, (24, 24), dtype=np.uint8)
        spec = replace(QUICK_PACK_TEMPLATE, scale_ratios=(1.0,))
        for width, height in ((1920, 1080), (1280, 720)):
            scaled = cv2.resize(template, (round(30 * height / 1080),) * 2)
            size = scaled.shape[0]
            for target in ((0.19, 0.14), (0.19, 0.92), (0.44, 0.92), None):
                with self.subTest(resolution=(width, height), target=target):
                    frame = np.zeros((height, width), dtype=np.uint8)
                    frame[height // 2:height // 2 + size, width // 2:width // 2 + size] = scaled
                    if target is not None:
                        x, y = round(width * target[0]), round(height * target[1])
                        frame[y:y + size, x:x + size] = scaled
                    result = task_vision.match_template(
                        frame, spec, {}, TEMPLATE_DIR,
                        loader=lambda *_: (template, None),
                    )
                    self.assertEqual(target is not None, task_vision.passes_match(result, spec, {}))
                    if target is not None:
                        self.assertEqual((x, y), result.position)

    def test_match_without_roi_uses_full_frame(self):
        task = object.__new__(PVPTask)
        task.config = {"加载页面阈值": 0.72}
        task._match_pause_until = 0.0
        task._missing_template_names = set()
        task._match_error_names = set()
        task._templates = {}
        task._load_template = lambda _spec: (
            np.ones((5, 5), dtype=np.uint8),
            None,
        )
        frame = np.zeros((20, 30), dtype=np.uint8)
        candidate = SimpleNamespace(score=0.90, pixel_score=0.85, location=(7, 9))

        with (
            patch(
                "src.utils.image_utils.template_match_response",
                return_value=np.array([[0.90]], dtype=np.float32),
            ) as response_mock,
            patch(
                "src.utils.image_utils.best_pixel_valid_match",
                return_value=candidate,
            ),
            patch("src.utils.image_utils.candidate_scales", return_value=[1.0]),
            patch(
                "src.utils.image_utils.resize_template",
                side_effect=lambda template, _scale: template,
            ),
            patch(
                "src.utils.image_utils.resize_mask",
                side_effect=lambda mask, _scale: mask,
            ),
            patch(
                "src.utils.template_resolution.offline_template_scale",
                return_value=1.0,
            ),
        ):
            result = PVPTask._match(task, frame, LOADING_TEMPLATE)

        np.testing.assert_array_equal(response_mock.call_args.args[0], frame)
        self.assertEqual(frame.shape, response_mock.call_args.args[0].shape)
        self.assertEqual((7, 9), result.position)
        self.assertEqual((5, 5), result.size)

    def test_reference_click_uses_1920_by_1080_ratios(self):
        task = object.__new__(PVPTask)
        calls = {}

        def fake_operate_click(x, y, after_sleep=0):
            calls["x"] = x
            calls["y"] = y
            calls["after_sleep"] = after_sleep

        task.operate_click = fake_operate_click

        task._click_reference(953, 631, after_sleep=1.0)

        self.assertEqual(953 / REFERENCE_WIDTH, calls["x"])
        self.assertEqual(631 / REFERENCE_HEIGHT, calls["y"])
        self.assertEqual(1.0, calls["after_sleep"])

    def test_quick_pack_uses_requested_template(self):
        self.assertEqual("image/green/QuickSwitchPlayIco.png", QUICK_PACK_TEMPLATE.file_name)
        self.assertEqual("快速切换按钮阈值", QUICK_PACK_TEMPLATE.threshold_key)
        self.assertTrue(QUICK_PACK_TEMPLATE.green_mask)
        self.assertEqual(
            ((0.15, 0.85, 0.65, 1.0), (0.16, 0.08, 0.24, 0.19), (0.03, 0.85, 0.15, 1.0)),
            QUICK_PACK_TEMPLATE.relative_rois,
        )
        self.assertIn(0.975, QUICK_PACK_TEMPLATE.scale_ratios)
        self.assertNotIn(0.80, QUICK_PACK_TEMPLATE.scale_ratios)
        self.assertEqual(0.85, QUICK_PACK_TEMPLATE.min_pixel_score)
        self.assertEqual(0.88, QUICK_PACK_TEMPLATE.minimum_safe_threshold)
        # BUG-20260902-06：广场内暗色圆底按钮 1600x901 实测 zncc 最高 0.838，
        # 误检位置最高 0.43；0.78 在两者之间有足够余量。
        self.assertEqual(0.78, QUICK_PACK_TEMPLATE.min_zncc_score)
        self.assertIsNone(QUICK_PACK_TEMPLATE.candidate_center_roi)

        task = object.__new__(PVPTask)
        task._templates = {}
        unflagged_spec = replace(QUICK_PACK_TEMPLATE, green_mask=False)
        _template, mask = PVPTask._load_template(task, unflagged_spec)
        self.assertIsNotNone(mask)
        self.assertGreater(mask.size, int(np.count_nonzero(mask)))

    def test_quick_pack_clicks_recognized_center(self):
        task = object.__new__(PVPTask)
        task.config = {"快速切换按钮阈值": 0.78}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(
            score=0.90,
            pixel_score=0.90,
            zncc_score=0.90,
            position=(815, 962),
            size=(74, 59),
        )
        clicks = []
        task._click_client = lambda x, y, width, height, after_sleep=0.0: clicks.append(
            (x, y, width, height, after_sleep)
        )
        sleeps = []
        task.sleep = sleeps.append

        self.assertTrue(
            PVPTask._click_template_until(
                task,
                QUICK_PACK_TEMPLATE,
                timeout=0.0,
                name="快速切换按钮",
                stabilize=True,
            )
        )
        self.assertEqual([(852, 991, 1920, 1080, 0.0)], clicks)
        # Two agreeing frames, one sample after the first (Leo 10-11).
        self.assertEqual(QUICK_SWITCH_STABLE_FRAMES - 1, len(sleeps))
        self.assertTrue(all(seconds == 0.1 for seconds in sleeps))

    def test_template_click_scales_reference_offset_with_client_resolution(self):
        task = object.__new__(PVPTask)
        task.config = {"PVP 舞台阈值": 0.72}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((720, 1280, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(
            score=0.98,
            pixel_score=0.97,
            position=(492, 474),
            size=(76, 19),
        )
        clicks = []
        task._click_client = lambda x, y, width, height, after_sleep=0.0: clicks.append(
            (x, y, width, height, after_sleep)
        )

        self.assertTrue(
            PVPTask._click_template_until(
                task,
                PVP_STAGE_TEMPLATE,
                timeout=0.0,
                name="PVP 舞台",
                target_reference_offset=PVP_STAGE_CLICK_REFERENCE_OFFSET,
            )
        )
        self.assertEqual([(530, 433, 1280, 720, 0.0)], clicks)

    def test_quick_pack_requires_pixel_similarity_and_zncc(self):
        task = object.__new__(PVPTask)
        task.config = {"快速切换按钮阈值": 0.78}

        low_pixel = SimpleNamespace(score=0.95, pixel_score=0.60, zncc_score=0.95)
        low_zncc = SimpleNamespace(score=0.95, pixel_score=0.95, zncc_score=0.60)
        valid = SimpleNamespace(score=0.90, pixel_score=0.90, zncc_score=0.90)
        unsafe_template_score = SimpleNamespace(
            score=0.83,
            pixel_score=0.95,
            zncc_score=0.95,
        )

        self.assertFalse(PVPTask._passes(task, low_pixel, QUICK_PACK_TEMPLATE))
        self.assertFalse(PVPTask._passes(task, low_zncc, QUICK_PACK_TEMPLATE))
        self.assertTrue(PVPTask._passes(task, valid, QUICK_PACK_TEMPLATE))
        self.assertFalse(PVPTask._passes(task, unsafe_template_score, QUICK_PACK_TEMPLATE))

    def test_crop_reference_scales_roi_to_frame_size(self):
        frame = np.arange(720 * 1280, dtype=np.int32).reshape((720, 1280))

        crop = PVPTask._crop_reference(frame, (960, 540, 192, 108))

        self.assertEqual((72, 128), crop.shape)
        np.testing.assert_array_equal(crop, frame[360:432, 640:768])

    def test_target_multiplier_accepts_supported_values(self):
        task = object.__new__(PVPTask)

        task.config = {"竞技场战斗倍数": "20倍"}
        self.assertEqual(20, PVPTask._target_multiplier(task))

        task.config = {"竞技场战斗倍数": "4倍"}
        self.assertEqual(4, PVPTask._target_multiplier(task))

        # The game allows any multiplier 1~40 (live dialog, 2026-09-26).
        task.config = {"竞技场战斗倍数": "3倍"}
        self.assertEqual(3, PVPTask._target_multiplier(task))

        task.config = {"竞技场战斗倍数": 41}
        self.assertEqual(1, PVPTask._target_multiplier(task))

        task.config = {"竞技场战斗倍数": 0}
        self.assertEqual(1, PVPTask._target_multiplier(task))

    def test_multiplier_roi_covers_current_auto_battle_value(self):
        self.assertEqual((800, 213, 65, 33), PVP_MULTIPLIER_OCR_REFERENCE_ROI)
        self.assertEqual(
            (1200, 320, 98, 49),
            PVPTask._mf_roi(*PVP_MULTIPLIER_OCR_REFERENCE_ROI),
        )

        frame_720 = np.arange(720 * 1280, dtype=np.int32).reshape((720, 1280))
        crop_720 = PVPTask._crop_reference(
            frame_720, PVPTask._mf_roi(*PVP_MULTIPLIER_OCR_REFERENCE_ROI)
        )
        self.assertEqual((33, 65), crop_720.shape)
        np.testing.assert_array_equal(crop_720, frame_720[213:246, 800:865])

        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[332:362, 1260:1294] = 255
        task.capture_frame = lambda: frame
        task.ocr = lambda frame, **_kwargs: (
            [SimpleNamespace(name="1倍", confidence=1.0)]
            if np.any(frame == 255)
            else []
        )

        self.assertTrue(PVPTask._multiplier_matches(task, 1, timeout=0.1))

    def test_multiplier_roi_excludes_settings_gear(self):
        gear_only = np.zeros((1080, 1920, 3), dtype=np.uint8)
        gear_only[338:358, 1303:1330] = 255

        crop = PVPTask._crop_reference(
            gear_only, PVPTask._mf_roi(*PVP_MULTIPLIER_OCR_REFERENCE_ROI)
        )

        self.assertFalse(np.any(crop == 255))

    def test_common_cartridge_entry_uses_relative_recent_entry_point(self):
        task = object.__new__(PVPTask)
        calls = []
        task.operate_click = lambda x, y, after_sleep=0: calls.append((x, y, after_sleep))
        settle = []
        task._sleep_after_recognition = lambda: settle.append("settle")
        status = []
        task.info_set = lambda key, value: status.append((key, value))
        stages = []
        task._recent_cartridge_is_pvp = (
            lambda: stages.append("pvp_template") or True
        )
        task._handle_recent_cartridge_special_pages = (
            lambda **_kwargs: stages.append("dialog") or CartridgeSpecialPageResult.ABSENT
        )

        self.assertTrue(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: stages.append("home") or True,
                click_quick_switch=lambda: stages.append("click") or True,
                confirm_quick_switch_page=lambda: stages.append("confirm") or True,
            )
        )
        self.assertEqual([(0.7875, 0.9111111111111111, 0.0)], calls)
        self.assertEqual(["settle"], settle)
        self.assertEqual(
            ["home", "pvp_template", "dialog", "click", "confirm"],
            stages,
        )
        self.assertEqual(3.0, RECENT_CARTRIDGE_SPECIAL_PAGE_SECONDS)
        self.assertEqual(
            [
                ("当前阶段", "点击最近卡带"),
                ("当前阶段", "寻找快速切换按钮"),
            ],
            status,
        )

    def test_all_recent_cartridge_tasks_run_shared_pvp_guard(self):
        for task_class in (
            PVPTask,
            SquareGoddessTask,
            MapTradeTask,
            MapCollectionTask,
            BD2MapCollectionProbeTask,
        ):
            with self.subTest(task=task_class.__name__):
                task = object.__new__(task_class)
                calls = []
                task._sleep_after_recognition = lambda: calls.append("settle")
                task.info_set = lambda *_args, **_kwargs: None
                task.operate_click = lambda *_args, **_kwargs: calls.append("entry")
                task._recent_cartridge_is_pvp = (
                    lambda: calls.append("pvp_template") or True
                )
                task._handle_recent_cartridge_special_pages = (
                    lambda **_kwargs: calls.append("pvp_special_page")
                    or CartridgeSpecialPageResult.HANDLED
                )

                self.assertTrue(
                    task.open_cartridge_quick_switcher(
                        ensure_home=lambda: calls.append("home") or True,
                        click_quick_switch=lambda: calls.append("quick") or True,
                        confirm_quick_switch_page=lambda: (
                            calls.append("confirm") or True
                        ),
                    )
                )
                self.assertEqual(
                    [
                        "home",
                        "pvp_template",
                        "settle",
                        "entry",
                        "pvp_special_page",
                        "quick",
                        "confirm",
                    ],
                    calls,
                )

    def test_all_recent_cartridge_tasks_check_fiend_reward_with_pvp_pages_disabled(self):
        for task_class in (
            PVPTask,
            SquareGoddessTask,
            MapTradeTask,
            MapCollectionTask,
            BD2MapCollectionProbeTask,
        ):
            with self.subTest(task=task_class.__name__):
                task = object.__new__(task_class)
                # The F / P shortcut fallback is not sent here (game not in front).
                task.tap_key = lambda *_args, **_kwargs: False
                task.log_info = lambda *_args, **_kwargs: None
                calls = []
                task._sleep_after_recognition = lambda: calls.append("settle")
                task.info_set = lambda *_args, **_kwargs: None
                task.operate_click = lambda *_args, **_kwargs: calls.append("entry")
                task._recent_cartridge_is_pvp = (
                    lambda: calls.append("pvp_template") or False
                )
                task._handle_recent_cartridge_special_pages = Mock(
                    return_value=CartridgeSpecialPageResult.ABSENT,
                )
                diagnostics = []
                task._save_flow_diagnostic = diagnostics.append

                self.assertFalse(
                    task.open_cartridge_quick_switcher(
                        ensure_home=lambda: calls.append("home") or True,
                        click_quick_switch=lambda: calls.append("quick") or False,
                        confirm_quick_switch_page=lambda: self.fail(
                            "timed-out non-PVP entry must not confirm a page"
                        ),
                    )
                )
                self.assertEqual(
                    [
                        "home",
                        "pvp_template",
                        "settle",
                        "entry",
                        "quick",
                        "home",
                        # The retry judges the recent cartridge again on the
                        # fresh 主页 (2026-12-05: the first look was dimmed).
                        "pvp_template",
                        "settle",
                        "entry",
                        "quick",
                        "home",  # the key fallback looks for 主页 before any key
                    ],
                    calls,
                )
                self.assertEqual(
                    ["cartridge_quick_switch_failed"],
                    diagnostics,
                )
                self.assertEqual(
                    [call(allow_pvp_pages=False)] * 3,
                    task._handle_recent_cartridge_special_pages.call_args_list,
                )

    def test_common_cartridge_entry_fails_closed_when_pvp_template_errors(self):
        task = object.__new__(SquareGoddessTask)
        task._recent_cartridge_is_pvp = lambda: (_ for _ in ()).throw(
            RuntimeError("missing recent PVP template")
        )
        task._sleep_after_recognition = lambda: self.fail(
            "template failure must stop before the entry settle delay"
        )
        task.operate_click = lambda *_args, **_kwargs: self.fail(
            "template failure must stop before clicking the recent cartridge"
        )
        task.info_set = lambda *_args, **_kwargs: None
        warnings = []
        task.log_warning = lambda message, notify=False: warnings.append(
            (message, notify)
        )

        self.assertFalse(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: True,
                click_quick_switch=lambda: self.fail(
                    "template failure must stop before quick-switch search"
                ),
                confirm_quick_switch_page=lambda: self.fail(
                    "template failure must stop before page confirmation"
                ),
            )
        )
        self.assertEqual([("missing recent PVP template", True)], warnings)

    def test_common_cartridge_entry_stops_when_home_is_not_confirmed(self):
        task = object.__new__(PVPTask)
        task.operate_click = lambda *_args, **_kwargs: self.fail("entry must not be clicked")
        task._sleep_after_recognition = lambda: self.fail(
            "settle delay must not run before home is confirmed"
        )
        task._handle_recent_cartridge_special_pages = lambda **_kwargs: self.fail(
            "dialog must not be checked before home is confirmed"
        )
        task._recent_cartridge_is_pvp = lambda: self.fail(
            "recent cartridge must not be classified before home is confirmed"
        )

        self.assertFalse(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: False,
                click_quick_switch=lambda: self.fail("quick switch must not be searched"),
                confirm_quick_switch_page=lambda: self.fail("page must not be confirmed"),
            )
        )

    def test_pvp_return_home_presses_h_when_nothing_reads(self):
        # Leo 2026-10-11 「鏡中之戰H 也是回主頁」
        task = object.__new__(PVPTask)
        task.config = {"PVP 返回箱庭等待秒数": 1.0, "PVP 返回主页等待秒数": 2.0}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task._wait_for_template = lambda *_args, **_kwargs: False
        keys = []
        task.tap_key = lambda key, after_sleep=0.0: keys.append(key) or True
        task._wait_for_home = lambda timeout, **_kwargs: bool(keys)
        self.assertTrue(task._return_home_from_pvp_hub())
        self.assertEqual(["H"], keys)

    def test_common_cartridge_entry_stops_when_quick_switch_click_fails(self):
        task = object.__new__(PVPTask)
        # The F / P shortcut fallback is not sent here (game not in front).
        task.tap_key = lambda *_args, **_kwargs: False
        task.log_info = lambda *_args, **_kwargs: None
        task.operate_click = lambda *_args, **_kwargs: None
        task._sleep_after_recognition = lambda: None
        task._recent_cartridge_is_pvp = lambda: True
        task._handle_recent_cartridge_special_pages = Mock(
            return_value=CartridgeSpecialPageResult.ABSENT,
        )
        status = []
        task.info_set = lambda key, value: status.append((key, value))
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertFalse(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: True,
                click_quick_switch=lambda: False,
                confirm_quick_switch_page=lambda: self.fail("page must not be confirmed"),
            )
        )
        self.assertEqual(
            [
                ("当前阶段", "点击最近卡带"),
                ("当前阶段", "寻找快速切换按钮"),
            ],
            status,
        )
        self.assertEqual(
            ["cartridge_quick_switch_failed"],
            diagnostics,
        )

    def test_common_cartridge_entry_rescans_special_pages_after_quick_timeout(self):
        task = object.__new__(PVPTask)
        # The F / P shortcut fallback is not sent here (game not in front).
        task.tap_key = lambda *_args, **_kwargs: False
        task.log_info = lambda *_args, **_kwargs: None
        task.operate_click = lambda *_args, **_kwargs: None
        task._sleep_after_recognition = lambda: None
        task.info_set = lambda *_args, **_kwargs: None
        calls = []
        task._recent_cartridge_is_pvp = lambda: True
        task._handle_recent_cartridge_special_pages = (
            lambda **_kwargs: calls.append("dialog") or CartridgeSpecialPageResult.ABSENT
        )
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertFalse(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: True,
                click_quick_switch=lambda: calls.append("quick") or False,
                confirm_quick_switch_page=lambda: self.fail(
                    "page must not be confirmed"
                ),
            )
        )
        self.assertEqual(["dialog", "quick", "dialog"], calls)
        self.assertEqual(
            ["cartridge_quick_switch_failed"],
            diagnostics,
        )

    def test_common_cartridge_entry_retries_quick_switch_after_late_special_page(self):
        task = object.__new__(PVPTask)
        task.operate_click = lambda *_args, **_kwargs: None
        task._sleep_after_recognition = lambda: None
        task.info_set = lambda *_args, **_kwargs: None
        special_pages = iter(
            (CartridgeSpecialPageResult.ABSENT, CartridgeSpecialPageResult.HANDLED)
        )
        clicks = iter((False, True))
        calls = []
        task._recent_cartridge_is_pvp = lambda: True
        task._handle_recent_cartridge_special_pages = (
            lambda **_kwargs: calls.append("dialog") or next(special_pages)
        )

        self.assertTrue(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: True,
                click_quick_switch=lambda: calls.append("quick") or next(clicks),
                confirm_quick_switch_page=lambda: calls.append("confirm") or True,
            )
        )
        self.assertEqual(
            ["dialog", "quick", "dialog", "quick", "confirm"],
            calls,
        )

    def test_common_cartridge_entry_skips_pvp_pages_for_non_pvp_recent_cartridge(self):
        task = object.__new__(PVPTask)
        calls = []
        task.operate_click = lambda *_args, **_kwargs: calls.append("entry")
        task._sleep_after_recognition = lambda: calls.append("settle")
        task.info_set = lambda *_args, **_kwargs: None
        task._recent_cartridge_is_pvp = lambda: calls.append("template") or False
        task._handle_recent_cartridge_special_pages = Mock(
            return_value=CartridgeSpecialPageResult.ABSENT,
        )

        self.assertTrue(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: calls.append("home") or True,
                click_quick_switch=lambda: calls.append("quick") or True,
                confirm_quick_switch_page=lambda: calls.append("confirm") or True,
            )
        )
        self.assertEqual(
            ["home", "template", "settle", "entry", "quick", "confirm"],
            calls,
        )
        task._handle_recent_cartridge_special_pages.assert_called_once_with(allow_pvp_pages=False)

    def test_non_pvp_recent_cartridge_rescans_fiend_reward_after_timeout(self):
        task = object.__new__(PVPTask)
        # The F / P shortcut fallback is not sent here (game not in front).
        task.tap_key = lambda *_args, **_kwargs: False
        task.log_info = lambda *_args, **_kwargs: None
        entry_clicks = []
        task.operate_click = lambda *_args, **_kwargs: entry_clicks.append("entry")
        task._sleep_after_recognition = lambda: None
        task.info_set = lambda *_args, **_kwargs: None
        task._recent_cartridge_is_pvp = lambda: False
        task._handle_recent_cartridge_special_pages = Mock(
            return_value=CartridgeSpecialPageResult.ABSENT,
        )
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertFalse(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: True,
                click_quick_switch=lambda: False,
                confirm_quick_switch_page=lambda: self.fail(
                    "page must not be confirmed after quick-switch timeout"
                ),
            )
        )
        self.assertEqual(["entry", "entry"], entry_clicks)
        self.assertEqual(
            [call(allow_pvp_pages=False)] * 3,
            task._handle_recent_cartridge_special_pages.call_args_list,
        )
        self.assertEqual(
            ["cartridge_quick_switch_failed"],
            diagnostics,
        )

    def test_non_pvp_entry_recovers_after_one_lost_cartridge_click(self):
        task = object.__new__(PVPTask)
        calls = []
        quick_results = iter((False, True))
        task.operate_click = lambda *_args, **_kwargs: calls.append("entry")
        task._sleep_after_recognition = lambda: calls.append("settle")
        task.info_set = lambda *_args, **_kwargs: None
        task._recent_cartridge_is_pvp = lambda: calls.append("template") or False
        task._handle_recent_cartridge_special_pages = Mock(
            return_value=CartridgeSpecialPageResult.ABSENT,
        )
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertTrue(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: calls.append("home") or True,
                click_quick_switch=lambda: next(quick_results),
                confirm_quick_switch_page=lambda: calls.append("confirm") or True,
            )
        )
        self.assertEqual(
            [
                "home",
                "template",
                "settle",
                "entry",
                "home",
                "template",
                "settle",
                "entry",
                "confirm",
            ],
            calls,
        )
        self.assertEqual([], diagnostics)

    def test_non_pvp_entry_retry_requires_fresh_home_confirmation(self):
        task = object.__new__(PVPTask)
        # The F / P shortcut fallback is not sent here (game not in front).
        task.tap_key = lambda *_args, **_kwargs: False
        task.log_info = lambda *_args, **_kwargs: None
        calls = []
        home_results = iter((True, False, False))  # the last: the key fallback
        task.operate_click = lambda *_args, **_kwargs: calls.append("entry")
        task._sleep_after_recognition = lambda: calls.append("settle")
        task.info_set = lambda *_args, **_kwargs: None
        task._recent_cartridge_is_pvp = lambda: False
        task._handle_recent_cartridge_special_pages = Mock(
            return_value=CartridgeSpecialPageResult.ABSENT,
        )
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertFalse(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: next(home_results),
                click_quick_switch=lambda: calls.append("quick") or False,
                confirm_quick_switch_page=lambda: self.fail(
                    "page must not be confirmed after quick-switch timeout"
                ),
            )
        )
        self.assertEqual(
            ["settle", "entry", "quick"],
            calls,
        )
        self.assertEqual(
            ["cartridge_quick_switch_failed"],
            diagnostics,
        )

    def test_recent_pvp_template_asset_and_thresholds(self):
        template_path = RECENT_CARTRIDGE_TEMPLATE_DIR / RECENT_PVP_CARTRIDGE_TEMPLATE_FILE
        raw = cv2.imread(str(template_path), cv2.IMREAD_UNCHANGED)

        self.assertIsNotNone(raw)
        self.assertEqual((82, 94, 4), raw.shape)
        self.assertGreater(np.count_nonzero(raw[:, :, 3]), 0)
        self.assertLess(np.count_nonzero(raw[:, :, 3]), raw.shape[0] * raw.shape[1])
        self.assertEqual(0.95, RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD)
        self.assertEqual(0.95, RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD)
        self.assertEqual(0.85, RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD)

    def test_recent_pvp_template_matches_at_reference_and_scaled_resolutions(self):
        for frame_width, frame_height, expected_scale in (
            (1920, 1080, 1.0),
            (1280, 720, 2 / 3),
        ):
            with self.subTest(resolution=(frame_width, frame_height)):
                task = object.__new__(PVPTask)
                task._recent_pvp_cartridge_template_cache = None
                template, mask = task._load_recent_pvp_cartridge_template()
                interpolation = (
                    cv2.INTER_AREA if expected_scale < 1.0 else cv2.INTER_CUBIC
                )
                scaled_template = cv2.resize(
                    template,
                    None,
                    fx=expected_scale,
                    fy=expected_scale,
                    interpolation=interpolation,
                )
                scaled_mask = cv2.resize(
                    mask,
                    (scaled_template.shape[1], scaled_template.shape[0]),
                    interpolation=cv2.INTER_NEAREST,
                )
                frame = np.zeros((frame_height, frame_width), dtype=np.uint8)
                x = round(frame_width * 0.72)
                y = round(frame_height * 0.72)
                height, width = scaled_template.shape
                region = frame[y : y + height, x : x + width]
                region[scaled_mask > 0] = scaled_template[scaled_mask > 0]
                region[scaled_mask == 0] = 127

                result = task._match_recent_pvp_cartridge(frame)

                self.assertTrue(result.passed)
                self.assertEqual((x, y), result.position)
                self.assertEqual((width, height), result.size)
                self.assertGreaterEqual(
                    result.score,
                    RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD,
                )
                self.assertGreaterEqual(
                    result.pixel_score,
                    RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD,
                )
                self.assertGreaterEqual(
                    result.zncc_score,
                    RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD,
                )

    def test_recent_pvp_template_rejects_nonmatching_frame(self):
        task = object.__new__(PVPTask)
        task._recent_pvp_cartridge_template_cache = None
        frame = np.zeros((720, 1280), dtype=np.uint8)

        result = task._match_recent_pvp_cartridge(frame)

        self.assertFalse(result.passed)

    def test_recent_pvp_template_matches_live_home_fixture(self):
        fixture = (
            Path(__file__).resolve().parent
            / "fixtures"
            / "pvp"
            / "recent_pvp_home_fhd.png"
        )
        frame = cv2.imread(str(fixture), cv2.IMREAD_COLOR)
        self.assertIsNotNone(frame)
        self.assertEqual((1080, 1920, 3), frame.shape)

        task = object.__new__(SquareGoddessTask)
        task._recent_pvp_cartridge_template_cache = None
        result = task._match_recent_pvp_cartridge(frame)

        self.assertTrue(result.passed)
        self.assertEqual((1659, 935), result.position)
        self.assertEqual((94, 82), result.size)
        self.assertGreaterEqual(result.score, RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD)
        self.assertGreaterEqual(
            result.pixel_score,
            RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD,
        )
        self.assertGreaterEqual(
            result.zncc_score,
            RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD,
        )

    def test_recent_pvp_special_pages_click_detected_action_box_center(self):
        cases = (
            ("恭喜晋级。", "确认", (1250, 1324, 60, 32), (2560, 1440)),
            ("段位下滑。", "确认", (938, 993, 42, 24), (1920, 1080)),
            ("赛季奖励", "点击画面即可返回。", (1187, 822, 168, 30), (1920, 1080)),
        )
        for state_text, action_text, action_rect, frame_size in cases:
            with self.subTest(state=state_text):
                task = object.__new__(PVPTask)
                task._executor = SimpleNamespace(
                    method=SimpleNamespace(width=frame_size[0], height=frame_size[1])
                )
                task.info_set = lambda *_args, **_kwargs: None
                task.sleep = lambda *_args, **_kwargs: None
                task._is_beijing_monday = lambda: True
                task._recent_cartridge_ocr_boxes = lambda: [
                    SimpleNamespace(name=state_text, x=800, y=200, width=200, height=50),
                    SimpleNamespace(
                        name=action_text,
                        x=action_rect[0],
                        y=action_rect[1],
                        width=action_rect[2],
                        height=action_rect[3],
                    ),
                ]
                clicks = []
                task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
                    (x, y, after_sleep)
                )

                self.assertIs(
                    CartridgeSpecialPageResult.HANDLED,
                    task._handle_recent_cartridge_special_pages(timeout=0.0)
                )
                center_x = action_rect[0] + action_rect[2] / 2
                center_y = action_rect[1] + action_rect[3] / 2
                self.assertEqual(
                    [(center_x / frame_size[0], center_y / frame_size[1], 0.5)],
                    clicks,
                )

    def test_recent_pvp_special_page_ocr_uses_task_threshold(self):
        task = object.__new__(PVPTask)
        task.config = {"PVP OCR 阈值": 0.25}
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        ocr_calls = []
        task.ocr = lambda **kwargs: ocr_calls.append(kwargs) or []
        task.info_set = lambda *_args, **_kwargs: None

        self.assertEqual([], task._recent_cartridge_ocr_boxes())
        self.assertEqual(0.25, ocr_calls[0]["threshold"])

    def test_recent_pvp_special_page_ocr_uses_each_callers_threshold(self):
        cases = (
            (PVPTask, "PVP OCR 阈值", 0.21),
            (SquareGoddessTask, "广场 OCR 阈值", 0.22),
            (MapTradeTask, "跑商 OCR 阈值", 0.23),
            (MapCollectionTask, "跑图 OCR 阈值", 0.24),
            (BD2MapCollectionProbeTask, "跑图 OCR 阈值", 0.25),
        )
        for task_class, key, threshold in cases:
            with self.subTest(task=task_class.__name__, key=key):
                task = object.__new__(task_class)
                task.config = {key: threshold}
                task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
                task.info_set = lambda *_args, **_kwargs: None
                ocr_calls = []
                task.ocr = lambda **kwargs: ocr_calls.append(kwargs) or []

                self.assertEqual([], task._recent_cartridge_ocr_boxes())
                self.assertEqual(threshold, ocr_calls[0]["threshold"])
                self.assertEqual(0, ocr_calls[0]["target_height"])  # read at the captured size (src/utils/ocr_size.py)

    def test_recent_pvp_special_pages_can_handle_reward_then_rank_page(self):
        task = object.__new__(PVPTask)
        task._executor = SimpleNamespace(
            method=SimpleNamespace(width=1920, height=1080)
        )
        task.info_set = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None
        task._is_beijing_monday = lambda: True
        screens = iter(
            (
                [
                    SimpleNamespace(name="赛季奖励", x=1150, y=220, width=200, height=60),
                    SimpleNamespace(
                        name="点击画面即可返回",
                        x=1180,
                        y=820,
                        width=180,
                        height=30,
                    ),
                ],
                [
                    SimpleNamespace(name="恭喜晋级。", x=850, y=740, width=150, height=40),
                    SimpleNamespace(name="确认", x=930, y=990, width=60, height=30),
                ],
                [],
            )
        )
        task._recent_cartridge_ocr_boxes = lambda: next(screens)
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )

        with patch(
            "src.tasks.BaseBD2Task.monotonic",
            side_effect=(0.0, 0.5, 1.0, 3.1),
        ):
            self.assertIs(
                CartridgeSpecialPageResult.HANDLED,
                task._handle_recent_cartridge_special_pages(timeout=3.0),
            )

        self.assertEqual(2, len(clicks))

    def test_pvp_special_page_mode_uses_game_day(self):
        # The game day starts at 08:00 UTC+8, so Monday 00:00-07:59 is still Sunday.
        monday_after_reset = datetime(2026, 8, 3, 1, 0, tzinfo=timezone.utc)
        monday_before_reset = datetime(2026, 8, 2, 16, 0, tzinfo=timezone.utc)
        tuesday_after_reset = datetime(2026, 8, 4, 1, 0, tzinfo=timezone.utc)

        self.assertTrue(PVPTask._is_beijing_monday(monday_after_reset))
        self.assertFalse(PVPTask._is_beijing_monday(monday_before_reset))
        self.assertFalse(PVPTask._is_beijing_monday(tuesday_after_reset))

    def test_disabled_season_reward_flag_still_handles_rank_pages(self):
        reward_boxes = [
            SimpleNamespace(name="赛季奖励", x=900, y=200, width=180, height=50),
            SimpleNamespace(
                name="点击画面即可返回",
                x=1100,
                y=820,
                width=180,
                height=30,
            ),
        ]
        rank_boxes = [
            SimpleNamespace(name="恭喜晋级", x=850, y=700, width=180, height=50),
            SimpleNamespace(name="确认", x=930, y=990, width=60, height=30),
        ]

        _text, reward_action, reward_target = PVPTask._pvp_special_page_action(
            reward_boxes,
            allow_season_reward=False,
        )
        _text, rank_action, rank_target = PVPTask._pvp_special_page_action(
            rank_boxes,
            allow_season_reward=False,
        )

        self.assertEqual("", reward_action)
        self.assertIsNone(reward_target)
        self.assertEqual("恭喜晋级", rank_action)
        self.assertIs(rank_boxes[1], rank_target)

    def test_pvp_special_pages_require_same_frame_text_pairs(self):
        incomplete_frames = (
            ("确认",),
            ("恭喜晋级",),
            ("段位下滑",),
            ("点击画面即可返回",),
            ("赛季奖励",),
            ("赛季奖励", "确认"),
            (FIEND_HUNT_REWARD_TITLE,),
            (FIEND_HUNT_REWARD_DISMISS_TEXT,),
        )
        for texts in incomplete_frames:
            with self.subTest(texts=texts):
                boxes = [
                    SimpleNamespace(name=text, x=0, y=0, width=10, height=10)
                    for text in texts
                ]
                _text, action, target = PVPTask._pvp_special_page_action(
                    boxes,
                    allow_season_reward=True,
                )
                self.assertEqual("", action)
                self.assertIsNone(target)

    def test_season_reward_pair_is_dismissed_by_default_on_any_weekday(self):
        boxes = [
            SimpleNamespace(name="赛季奖励", x=900, y=200, width=180, height=50),
            SimpleNamespace(name="点击画面即可返回", x=1100, y=820, width=180, height=30),
        ]
        _text, action, target = PVPTask._pvp_special_page_action(boxes)
        self.assertEqual("赛季奖励", action)
        self.assertIs(boxes[1], target)

    def test_recent_cartridge_dismisses_season_reward_on_non_monday(self):
        task = object.__new__(PVPTask)
        task._executor = SimpleNamespace(method=SimpleNamespace(width=1920, height=1080))
        task.info_set = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None
        task._is_beijing_monday = lambda: False
        task._recent_cartridge_ocr_boxes = lambda: [
            SimpleNamespace(name="赛季奖励", x=1150, y=220, width=200, height=60),
            SimpleNamespace(name="点击画面即可返回", x=1180, y=820, width=180, height=30),
        ]
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append((x, y))

        self.assertIs(
            CartridgeSpecialPageResult.HANDLED,
            task._handle_recent_cartridge_special_pages(timeout=0.0),
        )
        self.assertEqual([((1180 + 90) / 1920, (820 + 15) / 1080)], clicks)

    def test_recent_cartridge_never_dismisses_half_a_season_reward_pair(self):
        for texts in (("赛季奖励",), ("点击画面即可返回",), ("赛季奖励", "确认")):
            with self.subTest(texts=texts):
                task = object.__new__(PVPTask)
                task._executor = SimpleNamespace(
                    method=SimpleNamespace(width=1920, height=1080)
                )
                task.info_set = lambda *_args, **_kwargs: None
                task.sleep = lambda *_args, **_kwargs: None
                task._recent_cartridge_ocr_boxes = lambda texts=texts: [
                    SimpleNamespace(name=text, x=900, y=500, width=100, height=30)
                    for text in texts
                ]
                task.operate_click = lambda *_args, **_kwargs: self.fail(
                    "an unpaired season reward text must not be clicked"
                )
                self.assertIs(
                    CartridgeSpecialPageResult.ABSENT,
                    task._handle_recent_cartridge_special_pages(timeout=0.0),
                )

    def test_quick_switch_page_requires_all_three_ocr_labels(self):
        task = object.__new__(PVPTask)
        task.config = {"卡带选择页确认等待秒数": 1.0}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        texts = [
            "最近 剧情游戏卡",
            "最近 剧情游戏卡 战斗玩法游戏卡带",
        ]
        task._ocr_text = lambda *_args, **_kwargs: texts.pop(0)
        sleeps = []
        task.sleep = lambda seconds: sleeps.append(seconds)

        self.assertTrue(PVPTask._wait_for_quick_switch_page(task))
        self.assertEqual([0.5], sleeps)
        self.assertEqual(
            ("最近", "剧情游戏卡", "战斗玩法游戏卡带"),
            QUICK_SWITCH_PAGE_PATTERNS,
        )

    def test_quick_switch_page_timeout_stops_entry(self):
        task = object.__new__(PVPTask)
        task.config = {"卡带选择页确认等待秒数": 0.0}
        task.info_set = lambda *_args, **_kwargs: None
        logs = []
        task.log_info = lambda message: logs.append(message)
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_text = lambda *_args, **_kwargs: "最近 剧情游戏卡"
        task.sleep = lambda *_args, **_kwargs: None

        self.assertFalse(PVPTask._wait_for_quick_switch_page(task))
        self.assertIn("未确认卡带选择页", logs[0])

    def test_cartridge_home_needs_enough_cues_and_brightness(self):
        task = object.__new__(PVPTask)
        task.config = {
            "主页确认等待秒数": 0.0,
            "主页压暗阈值": 185.0,
        }
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        bright_frame = np.full((1080, 1920, 3), 255, dtype=np.uint8)
        dimmed_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame = {"value": dimmed_frame}
        task.capture_frame = lambda: frame["value"]
        ocr_calls = []

        def fake_ocr(_frame, name, roi=None, **_kwargs):
            ocr_calls.append((name, roi))
            if name == "主页左列":
                return left_text["value"]
            return gacha_text["value"]

        gacha_text = {"value": "抽抽乐"}
        left_text = {"value": "我的小屋 经营管理格鲁TALK 街机游戏"}
        task._ocr_text = fake_ocr
        task.sleep = lambda *_args, **_kwargs: None
        task._sleep_after_recognition = lambda: None
        announcement_clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: announcement_clicks.append(
            (x, y, after_sleep)
        )

        self.assertFalse(PVPTask._wait_for_cartridge_home(task))
        self.assertEqual([(169 / 1920, 615 / 1080, 0.2)], announcement_clicks)

        frame["value"] = bright_frame
        gacha_text["value"] = ""
        left_text["value"] = "我的小屋 经营管理格鲁TALK"
        self.assertFalse(PVPTask._wait_for_cartridge_home(task))

        gacha_text["value"] = "抽抽乐"
        self.assertTrue(PVPTask._wait_for_cartridge_home(task))
        self.assertIn(("主页抽抽乐 x1", HOME_GACHA_OCR_ROI), ocr_calls)

    def test_return_home_uses_the_same_home_confirmation(self):
        task = object.__new__(PVPTask)
        task.config = {"主页压暗阈值": 185.0}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.full((1080, 1920, 3), 255, dtype=np.uint8)
        task._is_beijing_monday = lambda: True
        task.sleep = lambda *_args, **_kwargs: None

        def fake_ocr(_frame, name, roi=None, **_kwargs):
            if name == "主页左列":
                return "我的小屋 格鲁TALK"
            return gacha_text["value"]

        gacha_text = {"value": "主页其他文字"}
        task._ocr_text = fake_ocr

        self.assertFalse(PVPTask._wait_for_home(task, timeout=0.0))

        gacha_text["value"] = "抽抽乐"
        self.assertTrue(PVPTask._wait_for_home(task, timeout=0.0))

    def test_pvp_uses_fixed_first_gameplay_cartridge_slot(self):
        self.assertEqual((152 / 1920, 930 / 1080), PVP_CARTRIDGE_SLOT_POINT)  # 12-03: 40 px up

    def test_battle_gameplay_category_requires_ocr_and_visual_highlight(self):
        task = object.__new__(PVPTask)
        task.config = {"玩法类别高亮确认秒数": 0.0}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None
        task._ocr_text = lambda *_args, **_kwargs: BATTLE_GAMEPLAY_CATEGORY_LABEL
        frame = {"value": np.zeros((1080, 1920, 3), dtype=np.uint8)}
        task.capture_frame = lambda: frame["value"]

        self.assertFalse(PVPTask._wait_for_battle_gameplay_category(task))

        left = round(BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION[0] * REFERENCE_WIDTH)
        top = round(BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION[1] * REFERENCE_HEIGHT)
        right = round(BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION[2] * REFERENCE_WIDTH)
        bottom = round(BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION[3] * REFERENCE_HEIGHT)
        frame["value"][top:bottom, left:right] = 255

        self.assertTrue(PVPTask._wait_for_battle_gameplay_category(task))
        self.assertEqual((1051, 797, 200, 75), BATTLE_GAMEPLAY_CATEGORY_OCR_ROI)  # 12-03 layout
        self.assertEqual(0.05, GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO)

    def test_pvp_hub_uses_1920_roi_and_calibrated_template_scale(self):
        self.assertEqual((793, 29, 340, 55), PVP_MEDALS_TEMPLATE.roi)
        self.assertIsNone(PVP_MEDALS_TEMPLATE.reference_scale)
        self.assertEqual(0.88, PVP_MEDALS_TEMPLATE.min_pixel_score)
        self.assertEqual(
            [1.18, 1.2, 1.22, 1.25, 1.3],
            candidate_scales(
                1.25,
                PVP_MEDALS_TEMPLATE.scale_ratios,
            ),
        )

        frame = np.zeros((1078, 1918, 3), dtype=np.uint8)
        left, top, crop = PVPTask._roi_frame(frame, PVP_MEDALS_TEMPLATE.roi)
        self.assertEqual((792, 29), (left, top))
        self.assertEqual((55, 340, 3), crop.shape)

    def test_pvp_assets_use_image_folder(self):
        template_root = Path("recognition-assets/template-assets")
        specs = (
            PVP_MEDALS_TEMPLATE,
            PVP_STAGE_TEMPLATE,
            PVP_LOC_RESET_TEMPLATE,
        )

        for spec in specs:
            self.assertTrue(spec.file_name.startswith("image/"), spec.file_name)
            self.assertTrue((template_root / spec.file_name).is_file(), spec.file_name)

    def test_quick_switch_still_shows_needs_two_frames(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.sleep = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        texts = iter([BATTLE_GAMEPLAY_CATEGORY_LABEL, ""])
        task._ocr_text = lambda *_args, **_kwargs: next(texts)
        # Label gone on the second frame: the page changed, never re-click.
        self.assertFalse(PVPTask._quick_switch_still_shows(task, highlighted=False, seconds=0.0))
        texts = iter([BATTLE_GAMEPLAY_CATEGORY_LABEL] * 2)
        task._ocr_text = lambda *_args, **_kwargs: next(texts)
        self.assertTrue(PVPTask._quick_switch_still_shows(task, highlighted=False, seconds=0.0))

    def test_matches_any_normalizes_ocr_text(self):
        self.assertTrue(PVPTask._matches_any("战斗 开始", [r"战斗开始"]))
        self.assertTrue(PVPTask._matches_any("40 倍", [r"^40倍$"]))
        self.assertTrue(PVPTask._matches_any("店长游戏卡 2/2", [r"店长游戏卡\s*\d+\s*/\s*\d+"]))
        self.assertTrue(PVPTask._matches_any("剧情游戏卡 12/20", [r"剧情游戏卡\s*\d+\s*/\s*20"]))
        self.assertFalse(
            PVPTask._matches_any(
                "角色游戏卡9/9各种角色的平行世界剧情游戏卡",
                [r"剧情游戏卡\s*\d+\s*/\s*20"],
            )
        )
        self.assertFalse(PVPTask._matches_any("正在进行", [r"反复战斗结果"]))

    def test_result_wait_timeout_scales_by_battles_with_a_floor(self):
        task = object.__new__(PVPTask)
        task.config = {}

        self.assertEqual(20 * 60, PVPTask._result_wait_timeout(task, 40))
        self.assertEqual(5 * 60, PVPTask._result_wait_timeout(task, 10))
        self.assertEqual(4 * 60, PVPTask._result_wait_timeout(task, 8))
        # One or two battles (40x x 1, 18x x 2) used to get 30 s / 66 s.
        self.assertEqual(90, PVPTask._result_wait_timeout(task, 1))
        self.assertEqual(90, PVPTask._result_wait_timeout(task, 2))

    def test_result_patterns_include_completed_count_set(self):
        task = object.__new__(PVPTask)

        patterns = PVPTask._pvp_result_patterns(task, 10)
        text = "反复战斗结果 胜利分 已完成10次的战斗。 攻击成绩"

        self.assertGreaterEqual(PVPTask._ocr_pattern_match_count(text, patterns), 4)
        # 10x x 1 used to expect 已完成4次.
        one = "反复战斗结果 胜利分 已完成1次的战斗。 攻击成绩"
        patterns = PVPTask._pvp_result_patterns(task, 1)
        self.assertEqual(4, PVPTask._ocr_pattern_match_count(one, patterns))

    def test_result_screen_roi_converts_from_2560_reference(self):
        self.assertEqual(
            (699, 276, 524, 528),
            PVPTask._screen_reference_roi_to_reference_roi(PVP_RESULT_SCREEN_ROI),
        )

    def test_run_falls_back_to_one_multiplier_when_ap_shortage(self):
        task = object.__new__(PVPTask)
        task.config = {"启用": True, "竞技场战斗倍数": 10}
        infos = {}
        task.info_set = lambda key, value: infos.__setitem__(key, value)
        notifications = []
        task.log_info = lambda message, notify=False: notifications.append(
            (message, notify)
        )
        task.log_warning = lambda *_args, **_kwargs: None
        task._ensure_pvp_hub = lambda: True
        task._repeat_before_start = lambda: False
        task.sleep = lambda *_args, **_kwargs: None
        task._click_template_until = lambda *_args, **_kwargs: True

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return True, "自动战斗"
            if name == "PVP 自动战斗菜单":
                return True, "鲜血鸡尾酒"
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        task._click_ocr_pattern_center = lambda *_args, **_kwargs: True
        task._ensure_free_ap_enabled = lambda: True
        starts = []
        task._ensure_multiplier = lambda multiplier: starts.append(multiplier) or True
        task._select_max_battle_count = lambda _multiplier: 1
        counts = []
        task._set_battle_count = lambda count: counts.append(count) or count
        task._verify_free_cost = lambda *_args: True
        task._click_screen_reference = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)

        def fake_ocr_text(_frame, name, roi=None):
            if name == "PVP 战斗中":
                return ""
            if name == "PVP AP不足":
                return "鲜血鸡尾酒不足"
            return ""

        task._ocr_text = fake_ocr_text
        task._wait_result_and_leave = lambda *_args, **_kwargs: self.fail(
            "battle should not start"
        )

        self.assertTrue(PVPTask.run(task))
        self.assertEqual([10, 1], starts)
        # Leo 2026-09-29: the 1x fallback fights one battle.
        self.assertEqual([1], counts)
        self.assertEqual("鲜血鸡尾酒不足", infos["PVP AP不足 OCR"])
        self.assertEqual(
            ("镜中之战：免费 AP 已耗尽，流程结束。", True),
            notifications[-1],
        )

    def _make_battle_window_task(self):
        harness = SimpleNamespace(
            infos={},
            warnings=[],
            sleeps=[],
            texts={"PVP 战斗中": "", "PVP AP不足": ""},
        )
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda key, value: harness.infos.__setitem__(key, value)
        task.log_warning = lambda message, notify=False: harness.warnings.append(message)
        task.sleep = harness.sleeps.append
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task._ocr_text = lambda _frame, name, roi=None, **_kw: harness.texts.get(name, "")
        return task, harness

    def test_battle_start_window_prefers_battle_signal_over_ap_shortage(self):
        task, harness = self._make_battle_window_task()
        harness.texts["PVP 战斗中"] = "正在进行"
        harness.texts["PVP AP不足"] = "鲜血鸡尾酒不足"

        self.assertEqual("started", PVPTask._battle_start_state(task, 4))
        self.assertEqual("正在进行", harness.infos["PVP 战斗中 OCR"])
        self.assertNotIn("PVP AP不足 OCR", harness.infos)
        self.assertEqual([], harness.sleeps)

    def test_battle_start_window_reports_ap_shortage_above_multiplier_one(self):
        task, harness = self._make_battle_window_task()
        harness.texts["PVP AP不足"] = "鲜血鸡尾酒不足"

        self.assertEqual(
            "ap_shortage",
            PVPTask._battle_start_state(task, 4),
        )
        self.assertEqual("鲜血鸡尾酒不足", harness.infos["PVP AP不足 OCR"])

    def test_battle_start_window_reports_ap_depleted_at_multiplier_one(self):
        task, harness = self._make_battle_window_task()
        harness.texts["PVP AP不足"] = "鲜血鸡尾酒不足"

        self.assertEqual(
            "ap_depleted",
            PVPTask._battle_start_state(task, 1),
        )
        self.assertEqual("鲜血鸡尾酒不足", harness.infos["PVP AP不足 OCR"])

    def test_a_stray_shortage_word_is_not_a_cocktail_shortage(self):
        task, harness = self._make_battle_window_task()
        task.config = {"PVP 战斗开始等待秒数": 0.0}
        harness.texts["PVP AP不足"] = "强化材料不足"
        self.assertIsNone(PVPTask._battle_start_state(task, 4))
        self.assertNotIn("PVP AP不足 OCR", harness.infos)

    def test_failed_setup_presses_read_cancel_only(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.log_info = lambda *a, **k: None
        task._mf_roi = lambda *args: None
        layers = iter([True, True, False])
        task._wait_for_ocr_patterns = lambda *a, **k: (next(layers), "")
        clicks = []
        task._click_ocr_pattern_center = lambda patterns, **k: clicks.append(patterns) or True
        PVPTask._close_auto_battle_dialogs(task)
        self.assertEqual([[r"^取消$"], [r"^取消$"]], clicks)

    def _make_shortage_popup_task(self, boxes_when_open):
        harness = SimpleNamespace(open=True, clicks=[])
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_warning = Mock()
        task.sleep = lambda *_args, **_kwargs: None
        task._save_flow_diagnostic = Mock()
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_boxes = lambda _frame, name, roi=None, **_kwargs: (
            list(boxes_when_open) if harness.open else []
        )
        task._wait_for_ocr_patterns = lambda patterns, timeout, name, **_kwargs: (
            (True, "鲜血鸡尾酒不足") if harness.open else (False, "")
        )
        return task, harness

    def test_ap_shortage_popup_is_closed_by_its_read_cancel_only(self):
        boxes = [
            SimpleNamespace(name="鲜血鸡尾酒不足", x=760, y=400, width=400, height=50),
            SimpleNamespace(name="补充", x=1000, y=700, width=120, height=40),
            SimpleNamespace(name="取消", x=760, y=700, width=120, height=40),
        ]
        task, harness = self._make_shortage_popup_task(boxes)

        def click(x, y, after_sleep=0.0):
            harness.clicks.append((x, y))
            harness.open = False

        task.operate_click = click

        self.assertTrue(PVPTask._close_ap_shortage_popup(task))
        self.assertEqual([(820 / 1920, 720 / 1080)], harness.clicks)
        task._save_flow_diagnostic.assert_not_called()

    def test_ap_shortage_popup_never_presses_a_purchase_button(self):
        for label in ("补充", "购买", "确认", "确定"):
            self.assertFalse(PVPTask._matches_any(label, PVP_AP_SHORTAGE_CLOSE_PATTERNS))
        boxes = [
            SimpleNamespace(name="鲜血鸡尾酒不足", x=760, y=400, width=400, height=50),
            SimpleNamespace(name="补充", x=1000, y=700, width=120, height=40),
            SimpleNamespace(name="购买", x=760, y=700, width=120, height=40),
        ]
        task, _harness = self._make_shortage_popup_task(boxes)
        task.operate_click = lambda *_args, **_kwargs: self.fail(
            "only a read 取消/关闭 may be pressed in the shortage popup"
        )

        self.assertFalse(PVPTask._close_ap_shortage_popup(task))
        task._save_flow_diagnostic.assert_called_once_with("pvp_ap_shortage_close_failed")

    def test_ap_shortage_popup_that_survives_cancel_reports_failure(self):
        boxes = [
            SimpleNamespace(name="鲜血鸡尾酒不足", x=760, y=400, width=400, height=50),
            SimpleNamespace(name="关闭", x=760, y=700, width=120, height=40),
        ]
        task, harness = self._make_shortage_popup_task(boxes)
        task.operate_click = lambda x, y, after_sleep=0.0: harness.clicks.append((x, y))

        self.assertFalse(PVPTask._close_ap_shortage_popup(task))
        self.assertEqual(PVP_AP_SHORTAGE_CLOSE_ATTEMPTS, len(harness.clicks))
        task._save_flow_diagnostic.assert_called_once_with("pvp_ap_shortage_close_failed")

    def _make_run_task(self, start_states):
        task = object.__new__(PVPTask)
        task.config = {"启用": True, "竞技场战斗倍数": 10}
        infos = {}
        events = []
        task.info_set = lambda key, value: infos.__setitem__(key, value)
        task.log_info = lambda *_args, **_kwargs: None
        task.log_completion = lambda *_args, **_kwargs: None
        task._ensure_pvp_hub = lambda: True
        task._repeat_before_start = lambda: False
        states = iter(start_states)

        def start(multiplier):
            events.append(("start", multiplier))
            return next(states)

        task._start_auto_battle = start
        task._wait_result_and_leave = lambda *_args, **_kwargs: self.fail(
            "battle should not start"
        )
        task._close_auto_battle_dialogs = lambda: events.append("close_menu")
        return task, infos, events

    def test_run_closes_shortage_popup_before_the_next_stage_click_or_return(self):
        task, _infos, events = self._make_run_task(("ap_shortage", "ap_depleted"))
        task._close_ap_shortage_popup = lambda: events.append("close_popup") or True

        self.assertTrue(PVPTask.run(task))
        self.assertEqual(
            [
                ("start", 10),
                "close_popup",
                "close_menu",
                ("start", 1),
                "close_popup",
                "close_menu",
            ],
            events,
        )

    def test_run_stops_without_further_clicks_when_shortage_popup_stays_open(self):
        for state in ("ap_shortage", "ap_depleted"):
            with self.subTest(state=state):
                task, infos, events = self._make_run_task((state,))
                task._close_ap_shortage_popup = lambda events=events: (
                    events.append("close_popup") or False
                )

                self.assertFalse(PVPTask.run(task))
                self.assertEqual([("start", 10), "close_popup"], events)
                self.assertEqual("镜中之战失败：AP 不足弹窗未能关闭。", infos["状态"])

    def test_battle_start_window_times_out_to_settlement_wait(self):
        # No signal read, but the dialog is gone: loading or battle screen.
        task, harness = self._make_battle_window_task()
        task.config = {"PVP 战斗开始等待秒数": 0.0}
        task.log_info = lambda *_args, **_kwargs: None
        presses = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: presses.append((x, y))

        self.assertEqual("started", PVPTask._press_battle_start(task, 1))

        self.assertEqual([PVP_BATTLE_START_SCREEN_POINT], presses)
        self.assertEqual(1, len(harness.warnings))

    def test_battle_start_window_skips_none_frames(self):
        task, harness = self._make_battle_window_task()
        frames = iter((None, np.zeros((1440, 2560, 3), dtype=np.uint8)))
        task.capture_frame = lambda: next(frames, None)
        harness.texts["PVP 战斗中"] = "正在进行"

        self.assertIsNone(PVPTask._battle_start_state(task, 1))
        self.assertEqual("started", PVPTask._battle_start_state(task, 1))

    def test_wait_result_uses_dynamic_timeout_and_majority_roi(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        calls = {}
        sleeps = []
        screen_clicks = []

        def fake_wait(patterns, min_matches, timeout, name, roi, **_kwargs):
            calls["patterns"] = patterns
            calls["min_matches"] = min_matches
            calls["timeout"] = timeout
            calls["name"] = name
            calls["roi"] = roi
            return True, "反复战斗结果 胜利分 已完成10次的战斗 攻击成绩"

        task._wait_for_ocr_pattern_majority = fake_wait
        task._click_reference = lambda *_args, **_kwargs: self.fail(
            "result page should not be clicked before leave"
        )
        task.sleep = lambda seconds: sleeps.append(seconds)
        task._click_screen_reference = lambda x, y, after_sleep=0.0: screen_clicks.append(
            (x, y, after_sleep)
        )
        task._click_leave_button = lambda: True
        task._ensure_pvp_hub_after_leave = lambda: True
        task._return_home_from_pvp_hub = lambda: True

        self.assertTrue(PVPTask._wait_result_and_leave(task, 4))
        self.assertEqual([1.0], sleeps)
        self.assertEqual(
            [(*PVP_RESULT_CLOSE_SCREEN_POINT, PVP_RESULT_CLOSE_AFTER_SECONDS)],
            screen_clicks,
        )
        self.assertEqual(4, calls["min_matches"])
        # The base (here 5 min) is only the cap; no result and no battle for
        # 10 s ends it (Leo 2026-10-14).
        self.assertEqual(PVP_BATTLE_STUCK_SECONDS, calls["timeout"])
        self.assertEqual("PVP 结算", calls["name"])
        self.assertEqual(
            PVPTask._screen_reference_roi_to_reference_roi(PVP_RESULT_SCREEN_ROI),
            calls["roi"],
        )
        self.assertGreaterEqual(
            PVPTask._ocr_pattern_match_count(
                "反复战斗结果 胜利分 已完成10次的战斗 攻击成绩",
                calls["patterns"],
            ),
            4,
        )

    def test_wait_result_fails_when_return_home_fails(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task._wait_for_ocr_pattern_majority = lambda *_args, **_kwargs: (True, "反复战斗结果")
        task._click_reference = lambda *_args, **_kwargs: self.fail(
            "result page should not be clicked before leave"
        )
        task.sleep = lambda *_args, **_kwargs: None
        task._click_screen_reference = lambda *_args, **_kwargs: None
        task._click_leave_button = lambda: True
        task._ensure_pvp_hub_after_leave = lambda: True
        task._return_home_from_pvp_hub = lambda: False

        self.assertFalse(PVPTask._wait_result_and_leave(task, 1))

    def test_one_battle_at_40x_waits_90_seconds_and_on_while_it_runs(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task._verified_battles = 1
        calls = {}

        def fake_wait(patterns, min_matches, timeout, name, roi, **kwargs):
            calls.update(patterns=patterns, timeout=timeout, cap=kwargs.get("max_timeout"))
            return True, ""

        task._wait_for_ocr_pattern_majority = fake_wait
        task.sleep = lambda *_args, **_kwargs: None
        task._click_screen_reference = lambda *_args, **_kwargs: None
        task._click_leave_button = lambda: True
        task._ensure_pvp_hub_after_leave = lambda: True
        task._return_home_from_pvp_hub = lambda: True

        self.assertTrue(PVPTask._wait_result_and_leave(task, 40))
        # Leo 2026-10-14 「頂多等8秒到10秒」: no result and no battle for
        # 10 s ends the wait; a running battle holds it up to the cap.
        self.assertEqual(PVP_BATTLE_STUCK_SECONDS, calls["timeout"])
        self.assertEqual(180, calls["cap"])
        self.assertEqual(
            4,
            PVPTask._ocr_pattern_match_count(
                "反复战斗结果 胜利分 已完成1次的战斗 攻击成绩", calls["patterns"]
            ),
        )

    def _result_wait_on_a_clock(self, screen):
        """Run the result wait (10 s, cap 180 s); screen(t) -> (result, battle) texts."""
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        clock = [0.0]
        task.capture_frame = lambda: clock[0]
        task._ocr_text = lambda frame, name, roi=None, **_kwargs: (
            screen(frame)[1] if name == "PVP 战斗中 OCR" else screen(frame)[0]
        )
        task.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        with patch("src.tasks.PVPTask.monotonic", lambda: clock[0]):
            found, _text = PVPTask._wait_for_ocr_pattern_majority(
                task,
                PVPTask._pvp_result_patterns(task, 1),
                min_matches=4,
                timeout=PVP_BATTLE_STUCK_SECONDS,
                name="PVP 结算",
                extra_wait_patterns=[(r"正在进行", None, "PVP 战斗中 OCR")],
                max_timeout=180,
            )
        return found, clock[0]

    def test_result_wait_goes_on_while_the_battle_runs(self):
        result = "反复战斗结果 胜利分 已完成1次的战斗 攻击成绩"
        found, _now = self._result_wait_on_a_clock(
            lambda t: ("", "正在进行") if t < 120 else (result, "")
        )
        self.assertTrue(found)

    def test_result_wait_ends_10_seconds_after_the_battle_is_gone(self):
        found, now = self._result_wait_on_a_clock(
            lambda t: ("", "正在进行") if t < 100 else ("", "")
        )
        self.assertFalse(found)
        self.assertTrue(109 <= now <= 111, now)

    def test_a_battle_that_keeps_the_screen_moving_is_waited_for(self):
        # 正在进行 not read (effects over it), yet the battle moves on screen.
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        clock = [0.0]
        task.capture_frame = lambda: np.full(
            (80, 80, 3), 0 if clock[0] >= 60 else 90 * (int(clock[0] * 2) % 2), np.uint8
        )
        task._ocr_text = lambda frame, name, roi=None, **_kwargs: ""
        task.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        with patch("src.tasks.PVPTask.monotonic", lambda: clock[0]):
            found, _text = PVPTask._wait_for_ocr_pattern_majority(
                task,
                PVPTask._pvp_result_patterns(task, 1),
                min_matches=4,
                timeout=PVP_BATTLE_STUCK_SECONDS,
                name="PVP 结算",
                extra_wait_patterns=[(r"正在进行", None, "PVP 战斗中 OCR")],
                max_timeout=180,
            )
        self.assertFalse(found)
        self.assertTrue(69 <= clock[0] <= 71, clock[0])  # 10 s after it stopped moving

    def test_result_wait_stops_at_the_cap_even_while_fighting(self):
        found, now = self._result_wait_on_a_clock(lambda t: ("", "正在进行"))
        self.assertFalse(found)
        self.assertTrue(180 <= now <= 181, now)

    def _timed_out_result_task(self, screen_text, leave_read):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_warning = Mock()
        task._verified_battles = 1
        task._wait_for_ocr_pattern_majority = lambda *_args, **_kwargs: (False, "")
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_text = lambda *_args, **_kwargs: screen_text
        steps = []
        task._close_result_page = lambda: steps.append("✕")
        task._click_leave_button = lambda: steps.append("离开") or leave_read
        task._ensure_pvp_hub_after_leave = lambda: steps.append("箱庭") or True
        task._return_home_from_pvp_hub = lambda: steps.append("主页") or True
        return task, steps

    def test_result_timeout_leaves_a_misread_result_before_failing(self):
        # Recovery cannot press ✕ or 离开: left there, 一键日常 stopped.
        task, steps = self._timed_out_result_task("反复战斗结果 胜利分", leave_read=True)
        self.assertFalse(PVPTask._wait_result_and_leave(task, 40))
        self.assertEqual(["✕", "离开", "箱庭", "主页"], steps)

    def test_result_timeout_does_not_press_the_close_point_blind(self):
        task, steps = self._timed_out_result_task("", leave_read=False)
        self.assertFalse(PVPTask._wait_result_and_leave(task, 40))
        self.assertEqual(["离开"], steps)  # looked for 离开 only; none read

    def test_pvp_entry_wait_handles_weekly_reward_then_rank_drop_before_hub(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._is_beijing_monday = lambda: True
        screens = iter(
            (
                [],
                [
                    SimpleNamespace(name="赛季奖励", x=1100, y=230, width=180, height=50),
                    SimpleNamespace(
                        name="点击画面即可返回",
                        x=1180,
                        y=820,
                        width=180,
                        height=30,
                    ),
                ],
                [
                    SimpleNamespace(name="段位下滑", x=820, y=700, width=180, height=50),
                    SimpleNamespace(name="确认", x=930, y=990, width=60, height=30),
                ],
                [],
                [],
                [],
            )
        )
        task._pvp_special_page_ocr_boxes = lambda *_args, **_kwargs: next(screens)
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        matched = []
        task._match = lambda _frame, spec: matched.append(spec) or SimpleNamespace(score=0.9)
        task._passes = lambda _result, spec: spec is PVP_MEDALS_TEMPLATE
        sleeps = []
        task.sleep = lambda seconds: sleeps.append(seconds)

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.1, 0.6, 4.0, 6.5, 7.0, 8.6),
        ):
            self.assertTrue(PVPTask._wait_for_pvp_hub_after_cart(task, timeout=10.0))

        self.assertEqual(
            [
                (
                    (1180 + 180 / 2) / 1920,
                    (820 + 30 / 2) / 1080,
                    PVP_SEASON_REWARD_AFTER_CLICK_SECONDS,
                ),
                (
                    (930 + 60 / 2) / 1920,
                    (990 + 30 / 2) / 1080,
                    PVP_RANK_PAGE_AFTER_CLICK_SECONDS,
                ),
            ],
            clicks,
        )
        self.assertEqual([PVP_MEDALS_TEMPLATE] * 4, matched)
        self.assertEqual([0.5, 0.5, 0.5], sleeps)
        self.assertEqual(2.0, PVP_HUB_SPECIAL_PAGE_GRACE_SECONDS)

    def test_pvp_entry_wait_dismisses_season_reward_on_non_monday(self):
        task = object.__new__(PVPTask)
        task.info_set = Mock()
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._is_beijing_monday = lambda: False
        reward = [
            SimpleNamespace(name="赛季奖励", x=1100, y=230, width=180, height=50),
            SimpleNamespace(name="点击画面即可返回", x=1180, y=820, width=180, height=30),
        ]
        screens = iter((reward, [], [], []))
        task._pvp_special_page_ocr_boxes = lambda *_args, **_kwargs: next(screens)
        task.operate_click = Mock()
        task._match = lambda *_args, **_kwargs: SimpleNamespace(score=0.9)
        task._passes = lambda *_args, **_kwargs: True
        task.sleep = lambda *_args, **_kwargs: None

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.1, 0.5, 1.0, 3.1),
        ):
            self.assertTrue(PVPTask._wait_for_pvp_hub_after_cart(task, timeout=5.0))

        task.operate_click.assert_called_once_with(
            (1180 + 180 / 2) / 1920,
            (820 + 30 / 2) / 1080,
            after_sleep=PVP_SEASON_REWARD_AFTER_CLICK_SECONDS,
        )

    def test_pvp_entry_wait_closes_fiend_reward_on_non_monday(self):
        task = object.__new__(PVPTask)
        task.info_set = Mock()
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._is_beijing_monday = lambda: False
        reward = [
            SimpleNamespace(name=FIEND_HUNT_REWARD_TITLE, x=1100, y=280,
                            width=340, height=50),
            SimpleNamespace(name=FIEND_HUNT_REWARD_DISMISS_TEXT, x=1180, y=820,
                            width=180, height=30),
        ]
        screens = iter((reward, [], [], []))
        task._pvp_special_page_ocr_boxes = lambda *_args, **_kwargs: next(screens)
        task.operate_click = Mock()
        task._match = lambda *_args, **_kwargs: SimpleNamespace(score=0.9)
        task._passes = lambda *_args, **_kwargs: True
        task.sleep = lambda *_args, **_kwargs: None

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.1, 0.5, 1.0, 3.1),
        ):
            self.assertTrue(PVPTask._wait_for_pvp_hub_after_cart(task, timeout=5.0))

        task.operate_click.assert_called_once_with(
            (1180 + 180 / 2) / 1920,
            (820 + 30 / 2) / 1080,
            after_sleep=PVP_SEASON_REWARD_AFTER_CLICK_SECONDS,
        )
        task.info_set.assert_any_call("PVP 入场特殊页面模式", "赛季奖励、魔兽奖励及升降级")

    def test_pvp_entry_wait_does_not_repeat_rank_page_click_while_visible(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._is_beijing_monday = lambda: False
        rank_page = [
            SimpleNamespace(name="段位下滑", x=820, y=700, width=180, height=50),
            SimpleNamespace(name="确认", x=930, y=990, width=60, height=30),
        ]
        screens = iter((rank_page, rank_page, [], []))
        task._pvp_special_page_ocr_boxes = lambda *_args, **_kwargs: next(screens)
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task._match = lambda *_args, **_kwargs: SimpleNamespace(score=0.9)
        task._passes = lambda *_args, **_kwargs: True
        task.sleep = lambda *_args, **_kwargs: None

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.1, 0.5, 1.0, 3.1),
        ):
            self.assertTrue(PVPTask._wait_for_pvp_hub_after_cart(task, timeout=5.0))

        self.assertEqual(
            [
                (
                    (930 + 60 / 2) / 1920,
                    (990 + 30 / 2) / 1080,
                    PVP_RANK_PAGE_AFTER_CLICK_SECONDS,
                )
            ],
            clicks,
        )

    def test_pvp_entry_wait_keeps_ocr_active_until_hub_is_detected(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task._is_beijing_monday = lambda: False
        ocr_calls = []
        task._pvp_special_page_ocr_boxes = (
            lambda *_args, **_kwargs: ocr_calls.append(True) or []
        )
        scores = iter((0.1, 0.9, 0.9))
        task._match = lambda *_args, **_kwargs: SimpleNamespace(score=next(scores))
        task._passes = lambda result, _spec: result.score >= 0.78
        sleeps = []
        task.sleep = lambda seconds: sleeps.append(seconds)
        task.operate_click = lambda *_args, **_kwargs: self.fail(
            "special pages must not be clicked without paired OCR labels"
        )

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.1, 1.0, 3.1),
        ):
            self.assertTrue(PVPTask._wait_for_pvp_hub_after_cart(task, timeout=4.0))
        self.assertEqual(3, len(ocr_calls))
        self.assertEqual([0.5, 0.5], sleeps)

    def test_clear_pvp_hub_notice_no_longer_waits_for_followers(self):
        # Leo 2026-12-04 「現在鏡中之戰已經不用等小精靈了」: since the 12-03
        # game update 派遣 comes from 每日结算, so the hub entry has no 5 s
        # stand and no blind F + 1 s any more, only the quick look of
        # clear_followers_in_way (it still sends a crowd that is there away).
        task = object.__new__(PVPTask)
        calls = []
        task.clear_followers_in_way = lambda: calls.append("quick look") or False
        task.dismiss_field_followers = lambda **kwargs: self.fail(f"old 5 s stand {kwargs}")
        task.sleep = lambda seconds: self.fail(f"waited {seconds} s")
        task.tap_key = lambda *_a, **_k: self.fail("blind F pressed")

        PVPTask._clear_pvp_hub_notice_if_present(task)

        self.assertEqual(["quick look"], calls)

    def _hub_entry_task(self, frames, clicks, keys, waits):
        task = object.__new__(PVPTask)
        task.name = "自动PVP"
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.sleep = lambda seconds=0.0, *_a, **_k: waits.append(seconds)
        task.capture_frame = lambda: next(frames)
        task.operate_click = lambda x, y, **kwargs: clicks.append((x, y))
        task.tap_key = lambda key, after_sleep=0.0: keys.append(key) or waits.append(after_sleep)
        return task

    def test_hub_entry_without_followers_is_quick_on_real_frame(self):
        # The real path on a hub frame with an empty F slot: no press, no key,
        # and nowhere near the old 5 s + 1 s.
        from src.utils.field_followers import reset_dismissed
        from tests.test_field_followers import _frame

        reset_dismissed()
        self.addCleanup(reset_dismissed)
        without_icon = _frame("slot2_button_4k.png", (2560, 1440))
        clicks, keys, waits = [], [], []
        task = self._hub_entry_task(itertools.repeat(without_icon), clicks, keys, waits)
        looks = []
        task.dismiss_field_followers = lambda **kwargs: (
            looks.append(kwargs) or PVPTask.dismiss_field_followers(task, **kwargs)
        )

        PVPTask._clear_pvp_hub_notice_if_present(task)

        self.assertEqual([], clicks)
        self.assertEqual([], keys)
        self.assertEqual(1, len(looks))
        self.assertLessEqual(looks[0]["appear_seconds"], 0.5)
        self.assertEqual(0.0, looks[0].get("gather_seconds", 0.0))
        self.assertNotIn(1.0, waits)  # the old blind F settle

    def test_hub_entry_still_sends_a_seen_crowd_away_on_real_frame(self):
        # Kept safe: an old 派遣 crowd whose "!" is in the F slot is still
        # pressed once, so it cannot stand on the stage.
        from src.utils.field_followers import reset_dismissed
        from tests.test_field_followers import _frame

        reset_dismissed()
        self.addCleanup(reset_dismissed)
        with_icon = _frame("f_slot_followers_4k.png", (2560, 1440))
        without_icon = _frame("slot2_button_4k.png", (2560, 1440))
        frames = itertools.chain([with_icon, with_icon], itertools.repeat(without_icon))
        clicks, keys, waits = [], [], []
        task = self._hub_entry_task(frames, clicks, keys, waits)

        PVPTask._clear_pvp_hub_notice_if_present(task)

        self.assertEqual(1, len(clicks))
        self.assertAlmostEqual(1411 / 1920, clicks[0][0], delta=0.006)

    def test_dismiss_field_followers_with_no_crowd_on_real_frame(self):
        # PR #526 live 4K 2026-11-09: no "!" in the F slot crashed every field
        # entry (NameError on FOLLOWERS_ABSENT); the real method, not a stub.
        from src.utils.field_followers import dismissed_today, reset_dismissed, today_record
        from tests.test_field_followers import _frame

        reset_dismissed()
        self.addCleanup(reset_dismissed)
        without_icon = _frame("slot2_button_4k.png", (2560, 1440))
        task = object.__new__(PVPTask)
        task.name = "末日之书"
        task.config = {}
        info = {}
        task.info_set = lambda key, value: info.__setitem__(key, value)
        task.log_info = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: without_icon
        task.operate_click = lambda *_a, **_k: self.fail("nothing to press")

        self.assertEqual("absent", PVPTask.dismiss_field_followers(task, appear_seconds=0.3))
        self.assertFalse(dismissed_today())
        self.assertEqual("absent", today_record()["state"])
        self.assertNotIn("派遣", info)  # no status row since 12-04

    def test_dismiss_field_followers_presses_f_icon_once_on_real_frame(self):
        from src.utils.field_followers import dismissed_today, reset_dismissed
        from tests.test_field_followers import _frame

        reset_dismissed()
        self.addCleanup(reset_dismissed)
        with_icon = _frame("f_slot_followers_4k.png", (2560, 1440))
        without_icon = _frame("slot2_button_4k.png", (2560, 1440))
        # The crowd check after the press reads more frames: the icon is gone.
        frames = itertools.chain([with_icon, with_icon], itertools.repeat(without_icon))
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: next(frames)
        clicks = []
        task.operate_click = lambda x, y, **kwargs: clicks.append((x, y))

        self.assertEqual("dismissed", PVPTask.dismiss_field_followers(task))
        self.assertEqual(1, len(clicks))
        self.assertTrue(dismissed_today())
        # Once a day: a later field entry skips the look and the press.
        self.assertEqual("done_today", PVPTask.dismiss_field_followers(task))
        self.assertEqual(1, len(clicks))
        self.assertAlmostEqual(1411 / 1920, clicks[0][0], delta=0.006)
        self.assertAlmostEqual(885 / 1080, clicks[0][1], delta=0.01)

    def test_ensure_pvp_hub_clears_notice_when_already_in_hub(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: None
        task._home_confirmation_signals = lambda _frame: (False, 0, 0.0, "")
        cleared = []

        task._wait_for_template = lambda *_args, **_kwargs: True
        task._clear_pvp_hub_notice_if_present = lambda: cleared.append(True)
        task._enter_pvp_from_home = lambda: self.fail("hub should already be detected")

        self.assertTrue(PVPTask._ensure_pvp_hub(task))
        self.assertEqual([True], cleared)

    def test_ensure_pvp_hub_on_home_goes_through_the_collection(self):
        # Player 2026-10-12: a bright 主页 skin passed as the hub medal, so
        # the cartridge was never opened.  On 主页 the medal is not asked.
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: None
        task._home_confirmation_signals = lambda _frame: (True, 3, 250.0, "抽抽乐")
        task._wait_for_template = lambda *_args, **_kwargs: self.fail("medal asked on 主页")
        entered = []
        task._enter_pvp_from_home = lambda: entered.append(True) or True

        self.assertTrue(PVPTask._ensure_pvp_hub(task))
        self.assertEqual([True], entered)

    def test_return_home_from_pvp_hub_clicks_top_right_home_and_checks_home(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        wait_calls = []
        clicks = []
        loading_calls = []
        home_calls = []

        def fake_wait_for_template(spec, timeout, name, **_kwargs):
            wait_calls.append((spec, timeout, name))
            return True

        task._wait_for_template = fake_wait_for_template
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task._wait_loading_if_present = lambda name: loading_calls.append(name)
        task._wait_for_home = lambda timeout: home_calls.append(timeout) or True

        self.assertTrue(PVPTask._return_home_from_pvp_hub(task))
        self.assertEqual([(PVP_MEDALS_TEMPLATE, 10.0, "PVP 箱庭")], wait_calls)
        self.assertEqual([(*CHAPTER_HOME_POINT, 1.0)], clicks)
        self.assertEqual(
            CHAPTER_HOME_POINT,
            (
                PVP_BACK_HOME_REFERENCE_POINT[0] / REFERENCE_WIDTH,
                PVP_BACK_HOME_REFERENCE_POINT[1] / REFERENCE_HEIGHT,
            ),
        )
        # No idle wait for a loading screen: the home poll covers it.
        self.assertEqual([], loading_calls)
        # Leo 2026-10-14 「頂多等8秒到10秒」: 10 s in all (was 20 s), half
        # before the second press.
        self.assertEqual([5.0], home_calls)

    def test_return_home_from_pvp_hub_retries_once_when_hub_remains(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        clicks = []
        loading_calls = []
        home_calls = []
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        task._wait_for_template = lambda *_args, **_kwargs: True
        task._click_reference = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task._wait_loading_if_present = lambda name: loading_calls.append(name)
        task._wait_for_home = lambda timeout: home_calls.append(timeout) or (
            len(home_calls) == 2
        )
        task.capture_frame = lambda: frame
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.9)
        task._passes = lambda _result, _spec: True

        self.assertTrue(PVPTask._return_home_from_pvp_hub(task))
        self.assertEqual(
            [(*PVP_BACK_HOME_REFERENCE_POINT, 1.0)] * 2,
            clicks,
        )
        self.assertEqual([], loading_calls)
        self.assertEqual(5.0, home_calls[0])
        self.assertAlmostEqual(5.0, home_calls[1], places=5)

    def test_return_home_without_hub_signal_uses_remaining_time_without_second_click(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        clicks = []
        home_calls = []

        task._wait_for_template = lambda *_args, **_kwargs: True
        task._click_reference = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task._wait_loading_if_present = lambda _name: None
        task._wait_for_home = lambda timeout: home_calls.append(timeout) or (
            len(home_calls) == 2
        )
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.1)
        task._passes = lambda _result, _spec: False

        self.assertTrue(PVPTask._return_home_from_pvp_hub(task))
        self.assertEqual([(*PVP_BACK_HOME_REFERENCE_POINT, 1.0)], clicks)
        self.assertEqual(5.0, home_calls[0])
        self.assertAlmostEqual(5.0, home_calls[1], places=5)

    def test_return_home_reference_uses_validated_sandbox_home_point(self):
        self.assertEqual((1797, 63), PVP_BACK_HOME_REFERENCE_POINT)
        self.assertEqual((1920, 1080), (REFERENCE_WIDTH, REFERENCE_HEIGHT))
        self.assertEqual(
            CHAPTER_HOME_POINT,
            (
                PVP_BACK_HOME_REFERENCE_POINT[0] / REFERENCE_WIDTH,
                PVP_BACK_HOME_REFERENCE_POINT[1] / REFERENCE_HEIGHT,
            ),
        )

        task = object.__new__(PVPTask)
        clicks = {}

        def fake_operate_click(x, y, after_sleep=0):
            clicks["x"] = x
            clicks["y"] = y
            clicks["after_sleep"] = after_sleep

        task.operate_click = fake_operate_click
        task._click_reference(*PVP_BACK_HOME_REFERENCE_POINT, after_sleep=2.0)

        self.assertEqual(
            (*CHAPTER_HOME_POINT, 2.0),
            (clicks["x"], clicks["y"], clicks["after_sleep"]),
        )

    def test_click_leave_button_checks_both_regions_and_clicks_failure_target(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        ocr_calls = []
        clicks = []

        def fake_ocr(_frame, name, roi=None, **_kwargs):
            ocr_calls.append((name, roi))
            if name == "pvp_leave_failure":
                return [SimpleNamespace(name="离开", x=300, y=20, width=80, height=40)]
            return []

        task._ocr_boxes = fake_ocr
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task.sleep = lambda *_args, **_kwargs: None

        self.assertTrue(PVPTask._click_leave_button(task))
        self.assertEqual(
            [
                ("pvp_leave_failure", PVP_FAILURE_LEAVE_REFERENCE_ROI),
                ("pvp_leave_success", PVP_SUCCESS_LEAVE_REFERENCE_ROI),
            ],
            ocr_calls,
        )
        self.assertEqual(
            [(1036 / 1920, 992 / 1080, 2.0)],
            clicks,
        )

    def test_click_leave_button_clicks_success_target(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_boxes = lambda _frame, name, roi=None: (
            [SimpleNamespace(name="离开", x=70, y=15, width=100, height=30)]
            if name == "pvp_leave_success"
            else []
        )
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task.sleep = lambda *_args, **_kwargs: None

        self.assertTrue(PVPTask._click_leave_button(task))
        self.assertEqual([((1594 + 120) / 1920, (987 + 30) / 1080, 2.0)], clicks)

    def test_leave_ocr_regions_use_1920_reference_coordinates(self):
        self.assertEqual((696, 952, 535, 87), PVP_FAILURE_LEAVE_REFERENCE_ROI)
        self.assertEqual((1594, 987, 240, 66), PVP_SUCCESS_LEAVE_REFERENCE_ROI)

    def test_leave_ocr_center_adds_scaled_roi_offset_at_720p(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((720, 1280, 3), dtype=np.uint8)
        task._ocr_boxes = lambda _frame, name, roi=None: (
            [SimpleNamespace(name="离开", x=200, y=10, width=60, height=20)]
            if name == "pvp_leave_failure"
            else []
        )
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        task.sleep = lambda *_args, **_kwargs: None

        self.assertTrue(PVPTask._click_leave_button(task))
        self.assertEqual([((464 + 230) / 1280, (635 + 20) / 720, 2.0)], clicks)

    def test_ensure_pvp_hub_after_leave_returns_when_hub_seen(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task._wait_for_pvp_hub_or_confirm = lambda **_kwargs: ("hub", "", None)
        task._click_frame_point = lambda *_args, **_kwargs: self.fail(
            "confirm should not be clicked after hub is detected"
        )

        self.assertTrue(PVPTask._ensure_pvp_hub_after_leave(task))

    def test_ensure_pvp_hub_after_leave_clicks_confirm_then_waits_hub(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        clicks = []
        sleeps = []
        waits = []

        task._wait_for_pvp_hub_or_confirm = lambda **_kwargs: (
            "confirm",
            "恭喜晋级 确认",
            (960.0, 1030.0),
        )
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task.capture_frame = lambda: frame
        task.sleep = sleeps.append
        task._confirm_button_ocr = lambda _frame: (
            "恭喜晋级 确认",
            (970.0, 1040.0),
        )
        task._click_frame_point = lambda seen_frame, point, after_sleep=0.0: clicks.append(
            (seen_frame, point, after_sleep)
        )

        def fake_wait_for_template(spec, timeout, name, **_kwargs):
            waits.append((spec, timeout, name))
            return True

        task._wait_for_template = fake_wait_for_template

        self.assertTrue(PVPTask._ensure_pvp_hub_after_leave(task))
        self.assertEqual([PVP_RANK_CONFIRM_SETTLE_SECONDS], sleeps)
        self.assertIs(frame, clicks[0][0])
        self.assertEqual(((970.0, 1040.0), 1.0), clicks[0][1:])
        self.assertEqual([(PVP_MEDALS_TEMPLATE, 10.0, "PVP 箱庭")], waits)

    def test_ensure_pvp_hub_after_leave_rechecks_confirm_after_settle_delay(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        states = iter(
            (
                ("confirm", "恭喜晋级 确认", (960.0, 1030.0)),
                ("hub", "", None),
            )
        )
        task._wait_for_pvp_hub_or_confirm = lambda **_kwargs: next(states)
        sleeps = []
        task.sleep = sleeps.append
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        confirm_results = iter(
            (
                ("恭喜晋级", None),
            )
        )
        task._confirm_button_ocr = lambda _frame: next(confirm_results)
        task._click_frame_point = lambda *_args, **_kwargs: self.fail(
            "transient confirm must not be clicked"
        )

        self.assertTrue(PVPTask._ensure_pvp_hub_after_leave(task))
        self.assertEqual([PVP_RANK_CONFIRM_SETTLE_SECONDS], sleeps)

    def test_ensure_pvp_hub_after_leave_timeout_does_not_blind_click(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task._wait_for_pvp_hub_or_confirm = lambda **_kwargs: (
            "timeout",
            "战斗 离开",
            None,
        )
        task.capture_frame = lambda: self.fail("timeout must not capture for a click")
        task._click_frame_point = lambda *_args, **_kwargs: self.fail(
            "timeout must not blind click"
        )
        task._wait_for_template = lambda *_args, **_kwargs: self.fail(
            "timeout must not skip directly to hub waiting"
        )

        self.assertFalse(PVPTask._ensure_pvp_hub_after_leave(task))

    def test_ensure_pvp_hub_after_leave_retries_visible_leave_once(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        waits = []
        states = iter(
            (
                ("leave", "成功页:离开", (1728.0, 1008.0)),
                ("hub", "", None),
            )
        )
        task._wait_for_pvp_hub_or_confirm = lambda **kwargs: (
            waits.append((kwargs["timeout"], kwargs["return_on_leave"])) or next(states)
        )
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task.capture_frame = lambda: frame
        task._leave_button_ocr = lambda _frame: (
            "失败页:- | 成功页:离开",
            (1714.0, 1017.0),
        )
        clicks = []
        task._click_frame_point = lambda seen_frame, point, after_sleep=0.0: clicks.append(
            (seen_frame, point, after_sleep)
        )

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(100.0, 100.0, 102.0),
        ):
            self.assertTrue(PVPTask._ensure_pvp_hub_after_leave(task))
        self.assertEqual([(10.0, True), (8.0, False)], waits)
        self.assertEqual(1, len(clicks))
        self.assertIs(frame, clicks[0][0])
        self.assertEqual(((1714.0, 1017.0), 2.0), clicks[0][1:])

    def test_ensure_pvp_hub_after_leave_never_retries_leave_twice(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        states = iter(
            (
                ("leave", "成功页:离开", (1728.0, 1008.0)),
                ("leave", "成功页:离开", (1728.0, 1008.0)),
            )
        )
        task._wait_for_pvp_hub_or_confirm = lambda **_kwargs: next(states)
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._leave_button_ocr = lambda _frame: (
            "失败页:- | 成功页:离开",
            (1714.0, 1017.0),
        )
        clicks = []
        task._click_frame_point = lambda _frame, point, after_sleep=0.0: clicks.append(
            (point, after_sleep)
        )

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(100.0, 100.0, 102.0),
        ):
            self.assertFalse(PVPTask._ensure_pvp_hub_after_leave(task))
        self.assertEqual([((1714.0, 1017.0), 2.0)], clicks)

    def test_wait_for_pvp_hub_or_confirm_detects_full_frame_confirm_center(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.1)
        task._passes = lambda _result, _spec: False
        ocr_calls = []

        def fake_ocr(_frame, name, roi=None, **_kwargs):
            ocr_calls.append((name, roi))
            return [
                SimpleNamespace(name="段位下滑", x=860, y=700, width=200, height=50),
                SimpleNamespace(name="确认", x=900, y=1000, width=120, height=40),
            ]

        task._ocr_boxes = fake_ocr
        task.sleep = lambda *_args, **_kwargs: self.fail("confirm should be immediate")

        self.assertEqual(
            ("confirm", "段位下滑 确认", (960.0, 1020.0)),
            PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0),
        )
        self.assertEqual([("PVP 升降级确认", None)], ocr_calls)

    def test_confirm_button_ocr_presses_confirm_only_on_rank_pages(self):
        for title in ("恭喜晋级", "段位下滑"):
            with self.subTest(title=title):
                task = object.__new__(PVPTask)
                task.info_set = lambda *_args, **_kwargs: None
                task._ocr_boxes = lambda *_args, title=title, **_kwargs: [
                    SimpleNamespace(name=f"{title}。", x=860, y=700, width=200, height=50),
                    SimpleNamespace(name="确认", x=900, y=1000, width=120, height=40),
                ]
                _text, point = PVPTask._confirm_button_ocr(task, None)
                self.assertEqual((960.0, 1020.0), point)

    def test_confirm_button_ocr_leaves_other_confirm_dialogs_alone(self):
        dialogs = (
            ("确认",),
            ("确定",),
            ("鲜血鸡尾酒不足", "补充", "确认"),
            ("是否购买", "购买", "确认"),
            ("赛季奖励", "确认"),
            (FIEND_HUNT_REWARD_TITLE, FIEND_HUNT_REWARD_DISMISS_TEXT, "确认"),
        )
        for texts in dialogs:
            with self.subTest(texts=texts):
                task = object.__new__(PVPTask)
                task.info_set = lambda *_args, **_kwargs: None
                task._ocr_boxes = lambda *_args, texts=texts, **_kwargs: [
                    SimpleNamespace(name=text, x=900, y=900 + 50 * index, width=120, height=40)
                    for index, text in enumerate(texts)
                ]
                _text, point = PVPTask._confirm_button_ocr(task, None)
                self.assertIsNone(point)

    def test_wait_for_pvp_hub_or_confirm_times_out_on_a_lone_purchase_confirm(self):
        task = object.__new__(PVPTask)
        task.config = {}
        infos = {}
        task.info_set = lambda key, value: infos.__setitem__(key, value)
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.1)
        task._passes = lambda _result, _spec: False
        task._ocr_boxes = lambda _frame, name, roi=None, **_kwargs: (
            [
                SimpleNamespace(name="鲜血鸡尾酒不足", x=800, y=500, width=300, height=50),
                SimpleNamespace(name="补充", x=1000, y=1000, width=120, height=40),
                SimpleNamespace(name="确认", x=850, y=980, width=220, height=60),
            ]
            if name == "PVP 升降级确认"
            else []
        )
        task.operate_click = lambda *_args, **_kwargs: self.fail("must not press 确认")
        task.sleep = lambda *_args, **_kwargs: None

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.0, 0.5, 2.0),
        ):
            state, _text, point = PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0)
        self.assertEqual("timeout", state)
        self.assertIsNone(point)
        self.assertEqual("确认弹窗不是升降级页面，不点击", infos["PVP 升降级确认"])

    def test_wait_for_pvp_hub_or_confirm_prefers_hub(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.95)
        task._passes = lambda _result, _spec: True
        task._ocr_boxes = lambda *_args, **_kwargs: self.fail(
            "confirm OCR should not run after hub is detected"
        )
        task.sleep = lambda *_args, **_kwargs: self.fail("hub should be immediate")

        self.assertEqual(
            ("hub", "", None),
            PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0),
        )

    def test_wait_for_pvp_hub_or_confirm_detects_still_visible_leave(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.1)
        task._passes = lambda _result, _spec: False

        def fake_ocr(_frame, name, roi=None, **_kwargs):
            if name == "pvp_leave_success":
                return [SimpleNamespace(name="离开", x=70, y=15, width=100, height=30)]
            return []

        task._ocr_boxes = fake_ocr
        task.sleep = lambda *_args, **_kwargs: self.fail("leave should be immediate")

        self.assertEqual(
            ("leave", "失败页:- | 成功页:离开", (1714.0, 1017.0)),
            PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0),
        )

    def test_wait_for_pvp_hub_or_confirm_waits_through_leave_after_retry(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        frames = []

        def capture_frame():
            frame = np.full((1080, 1920, 3), len(frames), dtype=np.uint8)
            frames.append(frame)
            return frame

        task.capture_frame = capture_frame
        scores = iter((0.1, 0.1, 0.95))
        task._match = lambda _frame, _spec: SimpleNamespace(score=next(scores))
        task._passes = lambda result, _spec: result.score >= 0.9

        def fake_ocr(frame, name, roi=None):
            frame_index = int(frame[0, 0, 0])
            if frame_index < 2 and name == "pvp_leave_success":
                return [SimpleNamespace(name="离开", x=70, y=15, width=100, height=30)]
            return []

        task._ocr_boxes = fake_ocr
        sleeps = []
        task.sleep = sleeps.append

        with patch(
            "src.tasks.PVPTask.monotonic",
            side_effect=(0.0, 0.1, 1.0, 2.0),
        ):
            result = PVPTask._wait_for_pvp_hub_or_confirm(
                task,
                timeout=5.0,
                return_on_leave=False,
            )

        self.assertEqual(("hub", "失败页:- | 成功页:离开", None), result)
        self.assertEqual([0.5, 0.5], sleeps)

    def test_leave_loop_ends_at_its_deadline_on_a_flickering_confirm(self):
        task = object.__new__(PVPTask)
        task.config = {"PVP 返回箱庭等待秒数": 5.0}
        task.info_set = lambda *_args: None
        task.sleep = lambda *_args: None
        task.capture_frame = lambda: None
        task._wait_for_pvp_hub_or_confirm = lambda **_kwargs: ("confirm", "确认", (1.0, 1.0))
        task._confirm_button_ocr = lambda _frame: ("", None)  # gone on the settle frame
        clock = iter(float(value) for value in range(100))
        with patch("src.tasks.PVPTask.monotonic", lambda: next(clock)):
            self.assertFalse(PVPTask._ensure_pvp_hub_after_leave(task))

    def test_drag_client_uses_foreground_operate(self):
        operates = []
        sleeps = []

        class FakeInteraction:
            def post(self, message, w_param=0, l_param=0):
                raise AssertionError("drag should not use background window messages")

        class PVPTaskForTest(PVPTask):
            @property
            def executor(self):
                return SimpleNamespace(interaction=FakeInteraction())

        def operate(func, block=True, restore_cursor=True):
            operates.append((callable(func), block, restore_cursor))
            func()

        task = object.__new__(PVPTaskForTest)
        task.operate = operate
        task.sleep = lambda seconds: sleeps.append(seconds)
        task.info_set = lambda *args: None
        task.log_warning = Mock()
        task._point_on_game = lambda point: True

        with (
            patch("win32api.SetCursorPos"),
            patch("win32api.mouse_event") as mouse,
            patch("time.sleep"),
        ):
            task._bring_game_to_foreground = lambda: True
            self.assertTrue(
                PVPTask.drag_client(task, (10, 20), (30, 40), duration=0.0, after_sleep=0.5)
            )
            self.assertEqual(2, mouse.call_count)  # button down + up
            self.assertEqual([0.5], sleeps)

            # Game behind another window: the real mouse is never pressed.
            mouse.reset_mock()
            task._bring_game_to_foreground = lambda: False
            self.assertFalse(PVPTask.drag_client(task, (10, 20), (30, 40), duration=0.0))
            mouse.assert_not_called()
            task.log_warning.assert_called_once()

        self.assertEqual([(True, True, True)] * 2, operates)

    def test_start_auto_battle_clicks_start_without_start_ocr_gate(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        template_clicks = []

        def fake_click_template_until(*args, **kwargs):
            template_clicks.append((args, kwargs))
            return True

        task._click_template_until = fake_click_template_until
        task._ensure_free_ap_enabled = lambda: True
        task._ensure_multiplier = lambda _multiplier: True
        task._select_max_battle_count = lambda _multiplier: 1
        task._verify_free_cost = lambda *_args: True
        auto_clicks = []
        task._click_ocr_pattern_center = lambda *args, **kwargs: (
            auto_clicks.append((args, kwargs)) or True
        )
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task.sleep = lambda *_args, **_kwargs: None

        def fake_ocr_text(_frame, name, roi=None):
            if name == "PVP 战斗中":
                return "正在进行"
            return ""

        task._ocr_text = fake_ocr_text
        clicks = []

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return True, "自动战斗"
            if name == "PVP 自动战斗菜单":
                return True, "鲜血鸡尾酒"
            return False, ""

        def fake_click_screen_reference(x, y, after_sleep=0.0):
            clicks.append((x, y, after_sleep))

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        task._click_screen_reference = fake_click_screen_reference

        self.assertEqual("started", PVPTask._start_auto_battle(task, 1))
        self.assertEqual(
            PVP_STAGE_CLICK_REFERENCE_OFFSET,
            template_clicks[0][1]["target_reference_offset"],
        )
        self.assertEqual(
            [],
            auto_clicks,
            "图标校准点首击打开菜单后不应再点 OCR 标签中心",
        )
        self.assertIn((*PVP_AUTO_BATTLE_CLICK_REFERENCE, 1.0), clicks)
        self.assertIn((*PVP_BATTLE_START_SCREEN_POINT, PVP_BATTLE_START_FIRST_LOOK), clicks)

    def test_start_auto_battle_falls_back_to_ocr_center_when_reference_click_misses_menu(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._click_template_until = lambda *_args, **_kwargs: True
        task._ensure_free_ap_enabled = lambda: True
        task._ensure_multiplier = lambda _multiplier: True
        task._select_max_battle_count = lambda _multiplier: 1
        task._verify_free_cost = lambda *_args: True
        auto_clicks = []
        task._click_ocr_pattern_center = lambda *args, **kwargs: (
            auto_clicks.append((args, kwargs)) or True
        )
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task.sleep = lambda *_args, **_kwargs: None

        def fake_ocr_text(_frame, name, roi=None):
            if name == "PVP 战斗中":
                return "正在进行"
            return ""

        task._ocr_text = fake_ocr_text
        clicks = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )
        menu_calls = []

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return True, "自动战斗"
            if name == "PVP 自动战斗菜单":
                menu_calls.append(timeout)
                return (len(menu_calls) > 1, "鲜血鸡尾酒")
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns

        self.assertEqual("started", PVPTask._start_auto_battle(task, 1))
        self.assertIn((*PVP_AUTO_BATTLE_CLICK_REFERENCE, 1.0), clicks)
        self.assertEqual(
            [
                (
                    ([r"自动战斗", r"自动"],),
                    {
                        "name": "PVP 自动战斗",
                        "roi": PVP_AUTO_BATTLE_SCREEN_ROI,
                        "after_sleep": 1.0,
                    },
                )
            ],
            auto_clicks,
        )
        self.assertEqual(
            [PVP_AUTO_BATTLE_MENU_VERIFY_SECONDS, PVP_AUTO_BATTLE_MENU_VERIFY_SECONDS],
            menu_calls,
        )
        self.assertIn((*PVP_BATTLE_START_SCREEN_POINT, PVP_BATTLE_START_FIRST_LOOK), clicks)

    def test_already_on_stage_skips_stage_search(self):
        # Player v0.2.3 1080p 2026-10-20: the pre-battle screen (BATTLE,
        # 阵形设置) was already up; the line-up hid the stage, the template
        # never matched and the run stopped with 「未找到 PVP 舞台物件」.
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task._click_template_until = lambda *_a, **_k: self.fail("searched for the stage")
        task._recover_stage_position = lambda: self.fail("moved the camera")
        task._save_flow_diagnostic = lambda name: self.fail(name)
        names = []

        def fake_wait(_patterns, timeout, name, **_kwargs):
            names.append(name)
            if name in ("PVP 战前画面", "PVP 自动战斗"):
                return True, "自动战斗"
            return False, ""

        task._wait_for_ocr_patterns = fake_wait
        self.assertTrue(PVPTask._click_pvp_stage_once(task, 10.0))
        self.assertEqual(["PVP 战前画面"], names)

    def test_stage_search_runs_when_not_on_stage(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task._wait_for_ocr_patterns = lambda *_a, **_k: (False, "")
        searched = []
        task._click_template_until = lambda *a, **k: searched.append(a) or False
        task._stage_in_view = lambda *_a: None  # the red shape is not seen either
        self.assertFalse(PVPTask._click_pvp_stage_once(task, 10.0))
        self.assertEqual(1, len(searched))

    def test_start_auto_battle_timeout_saves_failure_diagnostic(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._away_from_stage = lambda: False
        task._click_template_until = lambda *_args, **_kwargs: True
        task._wait_for_ocr_patterns = lambda *_args, **_kwargs: (False, "2 0")
        task._walk_onto_stage = lambda: False
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertEqual("failed", PVPTask._start_auto_battle(task, 1))
        self.assertEqual(["pvp_auto_battle_failed"], diagnostics)

    def test_start_auto_battle_reclicks_stage_when_menu_missing(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        stage_clicks = []
        task._click_template_until = lambda *_args, **_kwargs: (
            stage_clicks.append(_args) or True
        )
        task._ensure_free_ap_enabled = lambda: True
        task._ensure_multiplier = lambda _multiplier: True
        task._select_max_battle_count = lambda _multiplier: 1
        task._verify_free_cost = lambda *_args: True
        reference_clicks = []
        task._click_screen_reference = (
            lambda x, y, after_sleep=0.0: reference_clicks.append((x, y))
        )
        task._click_ocr_pattern_center = lambda *args, **kwargs: True
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task.sleep = lambda *_args, **_kwargs: None

        def fake_ocr_text(_frame, name, roi=None):
            if name == "PVP 战斗中":
                return "正在进行"
            return ""

        task._ocr_text = fake_ocr_text
        auto_menu_waits = []

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                auto_menu_waits.append(timeout)
                return (len(auto_menu_waits) >= 2, "自动战斗")
            if name == "PVP 自动战斗菜单":
                return True, "鲜血鸡尾酒"
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertEqual("started", PVPTask._start_auto_battle(task, 1))
        # BUG-20260908-04：使者不在台上时首击被当作移动指令，菜单未出应
        # 补击舞台而不是直接判失败。
        self.assertEqual(2, len(stage_clicks))
        self.assertEqual(2, len(auto_menu_waits))
        self.assertEqual([], diagnostics)

    def test_start_auto_battle_stage_reclick_budget_gives_up(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._away_from_stage = lambda: False
        task._click_template_until = lambda *_args, **_kwargs: True
        menu_waits = []

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                menu_waits.append(timeout)
            return False, "2 0"

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        walks = []
        task._walk_onto_stage = lambda: walks.append(True) and False
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertEqual("failed", PVPTask._start_auto_battle(task, 1))
        # BUG-20260908-04：重试预算用尽才判失败，保留 pvp_auto_battle_failed 落帧。
        self.assertEqual(PVP_CLICK_VERIFY_ATTEMPTS, len(menu_waits))
        # Player 2026-10-12: walking onto the stage is tried once first.
        self.assertEqual([True], walks)
        self.assertEqual(["pvp_auto_battle_failed"], diagnostics)

    def test_start_auto_battle_walks_onto_stage_when_clicks_open_no_menu(self):
        # Player 2026-10-12: three stage clicks left the character beside
        # the stage and no menu opened.  Walking onto its centre opens it.
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._click_template_until = lambda *_args, **_kwargs: True
        task._ensure_free_ap_enabled = lambda: True
        task._ensure_multiplier = lambda _multiplier: True
        task._select_max_battle_count = lambda _multiplier: 1
        task._verify_free_cost = lambda *_args: True
        task._click_screen_reference = lambda x, y, after_sleep=0.0: None
        task._click_ocr_pattern_center = lambda *args, **kwargs: True
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task.sleep = lambda *_args, **_kwargs: None
        task._ocr_text = lambda _frame, name, roi=None: "正在进行" if name == "PVP 战斗中" else ""
        walks = []
        task._walk_onto_stage = lambda: walks.append(True) or True

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return False, ""
            if name == "PVP 自动战斗菜单":
                return True, "鲜血鸡尾酒"
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertEqual("started", PVPTask._start_auto_battle(task, 1))
        self.assertEqual([True], walks)
        self.assertEqual([], diagnostics)

    def test_start_auto_battle_retries_clicks_until_menu_confirmed(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._click_template_until = lambda *_args, **_kwargs: True
        task._ensure_free_ap_enabled = lambda: True
        task._ensure_multiplier = lambda _multiplier: True
        task._select_max_battle_count = lambda _multiplier: 1
        task._verify_free_cost = lambda *_args: True
        reference_clicks = []
        task._click_screen_reference = (
            lambda x, y, after_sleep=0.0: reference_clicks.append((x, y))
        )
        auto_clicks = []
        task._click_ocr_pattern_center = lambda *args, **kwargs: (
            auto_clicks.append((args, kwargs)) or True
        )
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task.sleep = lambda *_args, **_kwargs: None

        def fake_ocr_text(_frame, name, roi=None):
            if name == "PVP 战斗中":
                return "正在进行"
            return ""

        task._ocr_text = fake_ocr_text
        menu_calls = []

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return True, "自动战斗"
            if name == "PVP 自动战斗菜单":
                menu_calls.append(timeout)
                return (len(menu_calls) >= 3, "鲜血鸡尾酒")
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertEqual("started", PVPTask._start_auto_battle(task, 1))
        # BUG-20260906-01：前两次点击被网络吞掉时按 图标校准点→OCR标签中心→
        # 图标校准点 轮流重试，第三次确认到菜单后照常进入后续流程。
        self.assertEqual(3, PVP_CLICK_VERIFY_ATTEMPTS)
        self.assertEqual(3, len(menu_calls))
        self.assertEqual(
            [
                PVP_AUTO_BATTLE_CLICK_REFERENCE,
                PVP_AUTO_BATTLE_CLICK_REFERENCE,
                PVP_BATTLE_START_SCREEN_POINT,
            ],
            reference_clicks,
        )
        self.assertEqual(1, len(auto_clicks))
        self.assertEqual([], diagnostics)

    def test_start_auto_battle_gives_up_after_retry_budget(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._click_template_until = lambda *_args, **_kwargs: True
        task._click_ocr_pattern_center = lambda *args, **kwargs: True
        clicks = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task.capture_frame = lambda: np.zeros((1440, 2560, 3), dtype=np.uint8)
        task.sleep = lambda *_args, **_kwargs: None
        menu_calls = []

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return True, "自动战斗"
            if name == "PVP 自动战斗菜单":
                menu_calls.append(timeout)
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertEqual("failed", PVPTask._start_auto_battle(task, 1))
        self.assertEqual(PVP_CLICK_VERIFY_ATTEMPTS, len(menu_calls))
        self.assertEqual([PVP_AUTO_BATTLE_CLICK_REFERENCE] * 2, clicks)
        self.assertEqual(["pvp_auto_battle_failed"], diagnostics)

    def test_wait_for_pvp_hub_timeout_saves_failure_diagnostic(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        # A still frame that is not loading ends a 0 s wait on its first
        # look, before any OCR (Leo 2026-10-15: a load wait, see load_wait).
        task.capture_frame = lambda: np.full((1080, 1920, 3), 120, np.uint8)
        task._pvp_special_page_ocr_boxes = lambda *_a, **_k: self.fail(
            "expired wait must not read the frame"
        )
        diagnostics = []
        task._save_flow_diagnostic = diagnostics.append

        self.assertFalse(PVPTask._wait_for_pvp_hub_after_cart(task, timeout=0.0))
        self.assertEqual(["pvp_hub_entry_failed"], diagnostics)

    def test_start_auto_battle_fails_when_multiplier_not_confirmed(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task._away_from_stage = lambda: False
        task._click_template_until = lambda *_args, **_kwargs: True

        def fake_wait_for_ocr_patterns(_patterns, timeout, name, **_kwargs):
            if name == "PVP 自动战斗":
                return True, "自动战斗"
            if name == "PVP 自动战斗菜单":
                return True, "鲜血鸡尾酒"
            return False, ""

        task._wait_for_ocr_patterns = fake_wait_for_ocr_patterns
        task._click_ocr_pattern_center = lambda *_args, **_kwargs: True
        task._ensure_free_ap_enabled = lambda: True
        multiplier_calls = []
        task._ensure_multiplier = (
            lambda multiplier: multiplier_calls.append(multiplier) or False
        )
        task._select_max_battle_count = lambda _multiplier: self.fail(
            "battle count must not be selected when multiplier is unconfirmed"
        )
        task.capture_frame = lambda: self.fail("start window must not run on failure")
        clicks = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: clicks.append(
            (x, y, after_sleep)
        )

        self.assertEqual("failed", PVPTask._start_auto_battle(task, 10))
        self.assertEqual([10], multiplier_calls)
        self.assertNotIn((1381, 1061, 2.0), clicks)

    def _free_switch_task(self, ratio, after_click=None, free_text="12/40"):
        """The switch reads ``ratio``; each click applies ``after_click``."""
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: None
        task._ocr_text = lambda *_args, **_kwargs: free_text
        task.sleep = lambda *_args: None
        task._free_cocktails_short = False
        switch = {"ratio": ratio, "clicks": []}

        def fake_click(x, y, after_sleep=0.0):
            switch["clicks"].append((x, y))
            if after_click is not None:
                switch["ratio"] = after_click(switch["ratio"])

        task._free_ap_switch_ratio = lambda: switch["ratio"]
        # The knob is only read with the colours flagged; unread by default.
        switch["knob"] = None
        task._free_ap_switch_knob_side = lambda: switch["knob"]
        task._click_screen_reference = fake_click
        settle = patch("src.tasks.PVPTask.PVP_FREE_AP_SWITCH_SETTLE_SECONDS", 0.0)
        settle.start()
        self.addCleanup(settle.stop)
        return task, switch

    def test_ensure_free_ap_enabled_turns_an_off_switch_on_with_one_click(self):
        task, switch = self._free_switch_task(0.0, lambda _ratio: 0.37)

        self.assertTrue(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([PVP_FREE_AP_SWITCH_SCREEN_POINT], switch["clicks"])

    def test_ensure_free_ap_enabled_clicks_twice_only_when_nothing_changed(self):
        # Review #28: an "on" yellow that is not recognised reads as off; the
        # old three clicks left the player's switch turned off.  Two clicks
        # that both change nothing put an invisible toggle back as it was.
        task, switch = self._free_switch_task(0.0, lambda ratio: ratio)

        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertFalse(task._free_cocktails_short)
        self.assertEqual([PVP_FREE_AP_SWITCH_SCREEN_POINT] * 2, switch["clicks"])

    def test_ensure_free_ap_enabled_presses_again_after_a_swallowed_click(self):
        # BUG-20260906-01: the network swallowed the first click.
        results = iter((0.0, 0.37))
        task, switch = self._free_switch_task(0.0, lambda _ratio: next(results))

        self.assertTrue(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([PVP_FREE_AP_SWITCH_SCREEN_POINT] * 2, switch["clicks"])

    def test_ensure_free_ap_enabled_restores_a_switch_its_click_turned_off(self):
        # Faintly yellow (on, not recognised); the click took the yellow away.
        task, switch = self._free_switch_task(0.03, lambda ratio: 0.0 if ratio else 0.03)

        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([PVP_FREE_AP_SWITCH_SCREEN_POINT] * 2, switch["clicks"])
        self.assertEqual(0.03, switch["ratio"])

    def test_ensure_free_ap_enabled_leaves_the_switch_alone_with_distorted_colours(self):
        from src.utils import colour_check

        previous = colour_check.last_check()
        self.addCleanup(lambda: colour_check.remember(previous))
        colour_check.remember(colour_check.ColourCheck(40.0, "测试"))
        task, switch = self._free_switch_task(0.0, lambda _ratio: 0.37)

        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([], switch["clicks"])

    def _distorted(self):
        from src.utils import colour_check

        previous = colour_check.last_check()
        self.addCleanup(lambda: colour_check.remember(previous))
        colour_check.remember(colour_check.ColourCheck(40.0, "测试"))

    def test_distorted_colours_turn_on_an_off_knob_with_one_click(self):
        # Player 10-13 (v0.1.30, 2560x1440 window): colours flagged, the
        # switch plainly off; the knob decides instead of the yellow.
        self._distorted()
        task, switch = self._free_switch_task(0.0)
        switch["knob"] = "off"

        def click(x, y, after_sleep=0.0):
            switch["clicks"].append((x, y))
            switch["knob"] = "on"

        task._click_screen_reference = click
        self.assertTrue(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([PVP_FREE_AP_SWITCH_SCREEN_POINT], switch["clicks"])

    def test_distorted_colours_leave_a_knob_on_the_right_alone(self):
        self._distorted()
        task, switch = self._free_switch_task(0.0)
        switch["knob"] = "on"
        self.assertTrue(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([], switch["clicks"])

    def test_distorted_colours_and_a_knob_that_does_not_move(self):
        # Pressed again only while the knob is still left, then stop.
        self._distorted()
        task, switch = self._free_switch_task(0.0)
        switch["knob"] = "off"
        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([PVP_FREE_AP_SWITCH_SCREEN_POINT] * 2, switch["clicks"])

    def test_distorted_colours_and_knob_reads_that_disagree_press_nothing(self):
        self._distorted()
        task, switch = self._free_switch_task(0.0)
        reads = iter(["off", None])
        task._free_ap_switch_knob_side = lambda: next(reads)
        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertEqual([], switch["clicks"])

    def test_ensure_free_ap_enabled_reports_no_free_cocktails_as_done(self):
        # Live 4K 2026-09-30: 0/40 free, the game refuses the switch.
        task, _switch = self._free_switch_task(0.0, free_text="0/40 +1.42K")

        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertTrue(task._free_cocktails_short)

    def test_ensure_free_ap_enabled_single_zero_read_does_not_end_day(self):
        # A dropped digit (10/40 -> 0/40) on one frame must not end the day.
        task, _switch = self._free_switch_task(0.0)
        reads = iter(["0/40 +1.42K", "10/40 +1.42K"])
        task._ocr_text = lambda *_args, **_kwargs: next(reads)

        self.assertFalse(PVPTask._ensure_free_ap_enabled(task))
        self.assertFalse(task._free_cocktails_short)

    def _make_multiplier_harness(self, swallow_button=False, swallow_option=False):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        state = {"clicks": [], "dialog_open": False, "setting": 40, "main": 40}

        def fake_click(x, y, after_sleep=0.0):
            state["clicks"].append((x, y))
            if (x, y) == PVP_MULTIPLIER_BUTTON_SCREEN_POINT:
                needed = 2 if swallow_button else 1
                state["dialog_open"] = state["clicks"].count((x, y)) >= needed
            elif (x, y) == PVP_MULTIPLIER_1_OPTION_SCREEN_POINT:
                needed = 2 if swallow_option else 1
                if state["clicks"].count((x, y)) >= needed:
                    state["setting"] = 1
            elif (x, y) == PVP_MULTIPLIER_CONFIRM_SCREEN_POINT:
                state["main"] = state["setting"]

        task._click_screen_reference = fake_click
        # No 确认 read: the fixed point is pressed (2026-10-10 confirm change).
        task._click_ocr_pattern_center = lambda *_args, **_kwargs: False
        task._multiplier_matches = (
            lambda multiplier, timeout=2.0: state["main"] == multiplier
        )
        # 战斗开始 shows the main popup's multiplier as the cost of one battle.
        task._start_cost_is = lambda multiplier: (
            not state["dialog_open"] and state["main"] == multiplier
        )
        task._setting_multiplier_matches = (
            lambda multiplier: state["dialog_open"] and state["setting"] == multiplier
        )
        task._wait_for_ocr_patterns = lambda *args, **kwargs: (
            state["dialog_open"],
            "设置鲜血鸡尾酒消耗量",
        )
        return task, state

    def test_ensure_multiplier_one_confirms_with_single_clicks_when_landing(self):
        task, state = self._make_multiplier_harness()

        self.assertTrue(PVPTask._ensure_multiplier(task, 1))
        self.assertEqual(
            [
                PVP_MULTIPLIER_BUTTON_SCREEN_POINT,
                PVP_MULTIPLIER_1_OPTION_SCREEN_POINT,
                PVP_MULTIPLIER_CONFIRM_SCREEN_POINT,
            ],
            state["clicks"],
        )

    def test_ensure_multiplier_recovers_from_swallowed_button_and_option_clicks(self):
        task, state = self._make_multiplier_harness(
            swallow_button=True,
            swallow_option=True,
        )

        self.assertTrue(PVPTask._ensure_multiplier(task, 1))
        self.assertEqual(
            2,
            state["clicks"].count(PVP_MULTIPLIER_BUTTON_SCREEN_POINT),
        )
        self.assertEqual(
            2,
            state["clicks"].count(PVP_MULTIPLIER_1_OPTION_SCREEN_POINT),
        )

    def test_low_multiplier_never_read_in_the_dialog_still_starts(self):
        # YES-BD2 #59 (v0.2.14, 1920x1080 full 125%): 1倍 and 2倍 stopped at
        # 未能开始战斗 after 「倍率选项第3/3次点击后设置值未回读到 1」, while the
        # dialog showed 1倍; 40倍 worked only because it was set already.
        # From v0.2.15 the run goes on and 战斗开始's cost decides.
        from src.tasks.PVPTask import PVP_MULTIPLIER_STEP_POINTS

        moves = {"big_plus": 5, "big_minus": -5, "plus": 1, "minus": -1}
        by_point = {point: name for name, point in PVP_MULTIPLIER_STEP_POINTS.items()}
        for target in (1, 2):
            with self.subTest(target=target):
                task, state = self._make_multiplier_harness()
                task.sleep = lambda *_args: None
                task._read_until = lambda _reader: None
                # Nothing the dialog or the main popup shows is ever read.
                task._setting_multiplier_matches = lambda _value: False
                task._multiplier_matches = lambda _value, timeout=2.0: False

                def step(x, y, after_sleep=0.0, state=state):
                    state["setting"] = max(1, min(40, state["setting"] + moves[by_point[(x, y)]]))

                task._click_reference = step
                press = task._click_screen_reference

                def press_and_close(x, y, after_sleep=0.0, state=state, press=press):
                    press(x, y, after_sleep)
                    if (x, y) == PVP_MULTIPLIER_CONFIRM_SCREEN_POINT:
                        state["dialog_open"] = False

                task._click_screen_reference = press_and_close
                self.assertTrue(PVPTask._ensure_multiplier(task, target))
                self.assertEqual(target, state["main"])

    def test_open_multiplier_setting_fails_after_retry_budget(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        logs = []
        task.log_info = logs.append
        clicks = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task._wait_for_ocr_patterns = lambda *args, **kwargs: (False, "")

        self.assertFalse(PVPTask._open_multiplier_setting(task))
        self.assertEqual(
            [PVP_MULTIPLIER_BUTTON_SCREEN_POINT] * PVP_CLICK_VERIFY_ATTEMPTS,
            clicks,
        )
        self.assertEqual("镜中之战：未能打开倍率设置。", logs[-1])

    def test_select_setting_multiplier_reclicks_option_until_value_matches(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        state = {"clicks": [], "setting": 40}

        def fake_click(x, y, after_sleep=0.0):
            state["clicks"].append((x, y))
            if len(state["clicks"]) >= 2:
                state["setting"] = 1

        task._click_screen_reference = fake_click
        task._setting_multiplier_matches = lambda value: state["setting"] == value

        self.assertTrue(PVPTask._select_setting_multiplier(task, 1))
        self.assertEqual(
            [PVP_MULTIPLIER_1_OPTION_SCREEN_POINT] * 2,
            state["clicks"],
        )

    def test_select_setting_multiplier_uses_40_option_for_multiplier_40(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        state = {"clicks": [], "setting": 1}

        def fake_click(x, y, after_sleep=0.0):
            state["clicks"].append((x, y))
            state["setting"] = 40

        task._click_screen_reference = fake_click
        task._setting_multiplier_matches = lambda value: state["setting"] == value

        self.assertTrue(PVPTask._select_setting_multiplier(task, 40))
        self.assertEqual([PVP_MULTIPLIER_40_OPTION_SCREEN_POINT], state["clicks"])

    @staticmethod
    def _stepping_task(read_value):
        """The setting dialog as a value moved by the step buttons; reads go
        through ``read_value(true_value)``."""
        from src.tasks.PVPTask import PVP_MULTIPLIER_STEP_POINTS

        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args: None
        from src.utils.pvp_dialog import multiplier_after

        state = {"value": 40, "steps": []}
        by_point = {point: name for name, point in PVP_MULTIPLIER_STEP_POINTS.items()}

        def option(x, y, after_sleep=0.0):
            state["value"] = 40 if (x, y) == PVP_MULTIPLIER_40_OPTION_SCREEN_POINT else 1

        def step(x, y, after_sleep=0.0):
            name = by_point[(x, y)]
            state["steps"].append(name)
            if state.pop("swallow", False):
                return
            # The buttons' real rules (2K clone 2026-11-05): 1 +5 gives 5.
            state["value"] = multiplier_after(state["value"], name)

        task._click_screen_reference = option
        task._click_reference = step
        task._setting_multiplier_matches = lambda value: read_value(state["value"]) == value
        task._setting_multiplier_value = lambda: read_value(state["value"])
        return task, state

    def test_select_setting_multiplier_presses_the_known_steps_from_min(self):
        task, state = self._stepping_task(lambda value: value)

        self.assertTrue(PVPTask._select_setting_multiplier(task, 8))
        self.assertEqual(8, state["value"])
        # MIN +1 +5 +1: from 2, +5 adds five (from 1 it would give 5).
        self.assertEqual(["plus", "big_plus", "plus"], state["steps"])

    def test_select_setting_multiplier_steps_on_after_a_swallowed_press(self):
        task, state = self._stepping_task(lambda value: value)
        state["swallow"] = True

        self.assertTrue(PVPTask._select_setting_multiplier(task, 8))
        self.assertEqual(8, state["value"])
        # The first +1 is lost: 1 +5 = 5, +1 = 6, read 6 and step on.
        self.assertEqual(["plus", "big_plus", "plus", "plus", "plus"], state["steps"])

    def test_select_setting_multiplier_never_turns_back_on_a_misread(self):
        # A player 2026-10-21: 「一直点右边+1 和-5死循环了」.  Any value above
        # 1 read 10 too high here, so stepping would go +1, -5, +1, -5 ...
        task, state = self._stepping_task(lambda value: value if value == 1 else value + 10)

        # Left to 确认, which checks the main popup and 战斗开始.
        self.assertTrue(PVPTask._select_setting_multiplier(task, 3))
        self.assertEqual(3, state["value"])
        self.assertEqual(["plus", "plus"], state["steps"])

    def test_select_setting_multiplier_goes_on_after_retry_budget(self):
        # Player v0.2.12 2026-10-25: 1倍 showed after MIN but was never read,
        # and the run stopped with 未能开始战斗.  MIN only sets the dialog's
        # value: stepping goes on, and 确认 is checked against the main popup
        # and the 战斗开始 cost (test_pvp_multiplier_confirm).
        task = object.__new__(PVPTask)
        infos = {}
        logs = []
        task.info_set = lambda key, value: infos.__setitem__(key, value)
        task.log_info = lambda text, **_kwargs: logs.append(text)
        task.sleep = lambda *_args: None
        clicks = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task._click_reference = lambda x, y, after_sleep=0.0: clicks.append(("step", x, y))
        task._setting_multiplier_matches = lambda value: False
        task._read_until = lambda _read: None
        task._multiplier_last_text = "▼"

        self.assertTrue(PVPTask._select_setting_multiplier(task, 1))
        self.assertEqual(
            [PVP_MULTIPLIER_1_OPTION_SCREEN_POINT] * PVP_CLICK_VERIFY_ATTEMPTS,
            clicks,
        )
        self.assertEqual("未确认", infos["PVP 倍率 OCR"])
        # The log says what was read, not just 「未回读到」.
        self.assertTrue(any("读到「▼」" in line for line in logs), logs)

    def test_confirm_setting_multiplier_retries_while_dialog_open(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        state = {"clicks": [], "landed": False}

        def fake_click(x, y, after_sleep=0.0):
            state["clicks"].append((x, y))
            state["landed"] = len(state["clicks"]) >= 2

        task._click_screen_reference = fake_click
        task._click_ocr_pattern_center = lambda *_args, **_kwargs: False
        task._multiplier_matches = lambda multiplier, timeout=2.0: state["landed"]
        task._wait_for_ocr_patterns = lambda *args, **kwargs: (
            not state["landed"],
            "设置鲜血鸡尾酒消耗量",
        )

        self.assertTrue(PVPTask._confirm_setting_multiplier(task, 4))
        self.assertEqual(
            [PVP_MULTIPLIER_CONFIRM_SCREEN_POINT] * 2,
            state["clicks"],
        )

    def test_confirm_setting_multiplier_does_not_blind_retry_after_dialog_closes(self):
        task = object.__new__(PVPTask)
        infos = {}
        task.info_set = lambda key, value: infos.__setitem__(key, value)
        task.log_info = lambda *_args, **_kwargs: None
        clicks = []
        task._click_screen_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task._click_ocr_pattern_center = lambda *_args, **_kwargs: False
        task._multiplier_matches = lambda multiplier, timeout=2.0: False
        task._wait_for_ocr_patterns = lambda *args, **kwargs: (False, "")
        task._setting_multiplier_matches = lambda _multiplier: False
        task._start_cost_is = lambda _multiplier: False
        task._multiplier_seen = lambda: ""
        task._save_flow_diagnostic = lambda _name: None

        self.assertFalse(PVPTask._confirm_setting_multiplier(task, 4))
        self.assertEqual([PVP_MULTIPLIER_CONFIRM_SCREEN_POINT], clicks)
        self.assertEqual("未确认", infos["PVP 倍率 OCR"])

    def _make_free_ap_task(self, frame):
        harness = SimpleNamespace(infos={}, logs=[])
        task = object.__new__(PVPTask)
        task.capture_frame = lambda: frame
        task.info_set = lambda key, value: harness.infos.__setitem__(key, value)
        task.log_info = lambda message, notify=False: harness.logs.append(message)
        return task, harness

    def test_free_ap_switch_on_accepts_three_channel_yellow_frame(self):
        task, harness = self._make_free_ap_task(
            np.full((1440, 2560, 3), (60, 140, 200), dtype=np.uint8)
        )

        self.assertTrue(PVPTask._free_ap_switch_on(task))
        self.assertEqual("开关黄色占比 1.000", harness.infos["PVP 免费AP"])

    def test_free_ap_switch_on_ignores_alpha_in_four_channel_frame(self):
        task, _harness = self._make_free_ap_task(
            np.full((1440, 2560, 4), (60, 140, 200, 255), dtype=np.uint8)
        )

        self.assertTrue(PVPTask._free_ap_switch_on(task))

    def test_free_ap_switch_on_rejects_grayscale_frame(self):
        task, harness = self._make_free_ap_task(
            np.zeros((1440, 2560), dtype=np.uint8)
        )

        self.assertFalse(PVPTask._free_ap_switch_on(task))
        self.assertEqual(1, len(harness.logs))

    def test_free_ap_switch_on_rejects_empty_crop(self):
        task, harness = self._make_free_ap_task(
            np.zeros((10, 10, 3), dtype=np.uint8)
        )

        self.assertFalse(PVPTask._free_ap_switch_on(task))
        self.assertEqual([], harness.logs)

    def test_click_ocr_pattern_center_uses_reference_roi_and_box_center(self):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_boxes = lambda *_args, **_kwargs: [
            SimpleNamespace(name="自动战斗", x=10, y=20, width=30, height=40)
        ]
        clicks = []
        task._click_client = lambda *args, **kwargs: clicks.append((args, kwargs))

        self.assertTrue(
            PVPTask._click_ocr_pattern_center(
                task,
                [r"自动战斗"],
                name="PVP 自动战斗",
                roi=PVP_AUTO_BATTLE_SCREEN_ROI,
                after_sleep=1.0,
            )
        )
        self.assertEqual(
            [((1495, 950, 1920, 1080), {"after_sleep": 1.0})],
            clicks,
        )


class PVPHubMedalsFixtureTest(unittest.TestCase):
    """BUG-20260905-08（RPT-20260905-195025）：实机箱庭顶栏整体上移约 4px，
    旧 ROI 上边界零余量致勋章模板峰值 0.726<0.78、箱庭确认 30 秒超时。
    夹具为该上报诊断帧的黑底画布，仅按原始坐标保留模板搜索条带，
    匹配路径与线上完全一致（含 ROI 与像素门禁）。"""

    def test_shifted_top_bar_still_passes_medals_spec(self):
        frame = cv2.imread(
            str(Path(__file__).parent / "fixtures" / "pvp" / "pvp_hub_top_bar_shifted_fhd.png"),
            cv2.IMREAD_COLOR,
        )
        self.assertIsNotNone(frame)
        self.assertEqual((REFERENCE_HEIGHT, REFERENCE_WIDTH), frame.shape[:2])

        result = task_vision.match_template(frame, PVP_MEDALS_TEMPLATE, {}, TEMPLATE_DIR)
        self.assertTrue(
            task_vision.passes_match(result, PVP_MEDALS_TEMPLATE, {}),
            f"顶栏上移后应仍识别箱庭勋章图标，得到 score={result.score:.3f} "
            f"pixel={result.pixel_score:.3f}",
        )


if __name__ == "__main__":
    unittest.main()


class PvpFreeCocktailGuardTest(unittest.TestCase):
    # Live 2026-09-26: at 10x with 2 battles the button read "10倍战斗开始10".
    def _task(self, start_text, free_text, count_text, switch_on=True):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_args, **_kwargs: None
        task.log_warning = Mock()
        task.sleep = lambda *_args: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        texts = {
            "PVP 战斗开始": start_text,
            "PVP 免费鸡尾酒": free_text,
            "PVP 战斗次数": count_text,
        }
        task._ocr_text = lambda _frame, name, roi=None, ocr_scale=1.0: (
            texts.get((name, ocr_scale), texts.get(name, ""))
        )
        task._free_ap_switch_on = lambda: switch_on
        task._texts = texts
        return task

    def test_lone_one_read_only_when_enlarged(self):
        # Live 2K 2026-09-29: the 1x button lost its "1" at normal scale.
        task = self._task("1倍战斗开始", "4/40 +1.42K", "自动战斗 1次")
        task._texts[("PVP 战斗开始", 2.0)] = "1倍战斗开始1"
        self.assertTrue(PVPTask._verify_free_cost(task, 1, 1))

    def test_per_battle_cost_times_count_within_free_passes(self):
        task = self._task("10倍战斗开始10", "36/40 +1.42K", "自动战斗 2次")
        self.assertTrue(PVPTask._verify_free_cost(task, 10, 2))

    def test_total_above_free_is_refused(self):
        task = self._task("10倍战斗开始10", "36/40 +1.42K", "自动战斗 4次")
        self.assertFalse(PVPTask._verify_free_cost(task, 10, 4))
        task.log_warning.assert_called_once()

    def test_free_switch_off_is_refused(self):
        task = self._task("10倍战斗开始10", "36/40", "自动战斗 2次", switch_on=False)
        self.assertFalse(PVPTask._verify_free_cost(task, 10, 2))

    def test_unread_number_is_named_with_what_was_read(self):
        # Player v0.2.11 2026-10-24: the message could not say which number
        # failed, then Leo 「錯誤要寫原因 不要寫讀不到」.
        task = self._task("10倍战斗开始10", "+1.42K", "自动战斗 2次")
        self.assertFalse(PVPTask._verify_free_cost(task, 10, 2))
        message = task.log_warning.call_args.args[0]
        self.assertIn("右上角读到「+1.42K」，里面没有「数字/40」", message)
        self.assertNotIn("战斗开始」按钮", message)
        self.assertNotIn("场数", message)
        self.assertNotIn("读不到", message)

        task = self._task("战斗开始", "36/40", "")
        self.assertFalse(PVPTask._verify_free_cost(task, 10, 2))
        message = task.log_warning.call_args.args[0]
        self.assertIn("「战斗开始」按钮上没认出每场花几杯（读到：战斗开始 | 战斗开始 | 战斗开始）", message)
        self.assertIn("没认出「自动战斗N次」的场数（读到：没有字）", message)

    def test_over_99_free_cocktails_fight(self):
        # YES-BD2 #98 (v0.4.24 2026-12-01, 1920x1080 简中): 40 battles set,
        # then 「右上角读到 341/40 … 取消本次战斗」 and 取消 was pressed.
        # 273/40 (player v0.2.11 2026-10-24) failed the same way.
        task = self._task("1倍战斗开始1", "341/40 +1.18K", "自动战斗 40次")
        self.assertTrue(PVPTask._verify_free_cost(task, 1, 40))
        task.log_warning.assert_not_called()
        self.assertEqual(341, task._verified_free)
        task = self._task("10倍战斗开始10", "273/40 +1.18K", "自动战斗 2次")
        self.assertTrue(PVPTask._verify_free_cost(task, 10, 2))

    def test_over_99_free_cocktails_still_need_the_free_switch(self):
        task = self._task("1倍战斗开始1", "341/40", "自动战斗 40次", switch_on=False)
        self.assertFalse(PVPTask._verify_free_cost(task, 1, 40))
        self.assertIn("仅使用免费鲜血鸡尾酒未开启", task.log_warning.call_args.args[0])

    def test_max_mode_with_over_99_free_sets_40_cocktails(self):
        task = self._task("1倍战斗开始1", "341/40 +1.18K", "")
        task.log_info = Mock()
        wanted = []
        task._set_battle_count = lambda target: wanted.append(target) or target
        self.assertEqual(40, PVPTask._select_max_battle_count(task, 1))
        self.assertEqual(4, PVPTask._select_max_battle_count(task, 10))
        self.assertEqual([40, 4], wanted)

    def test_wrong_multiplier_count_or_unreadable_text_is_refused(self):
        self.assertFalse(
            PVPTask._verify_free_cost(self._task("5倍战斗开始5", "36/40", "自动战斗 2次"), 10, 2)
        )
        self.assertFalse(
            PVPTask._verify_free_cost(self._task("10倍战斗开始10", "36/40", "自动战斗 3次"), 10, 2)
        )
        self.assertFalse(
            PVPTask._verify_free_cost(self._task("10倍战斗开始", "36/40", "自动战斗 2次"), 10, 2)
        )
        self.assertFalse(
            PVPTask._verify_free_cost(self._task("10倍战斗开始10", "", "自动战斗 2次"), 10, 2)
        )

    def test_max_mode_checks_the_count_the_game_chose(self):
        task = self._task("1倍战斗开始1", "36/40", "自动战斗 36次")
        self.assertTrue(PVPTask._verify_free_cost(task, 1, 0))
        task = self._task("1倍战斗开始1", "36/40", "自动战斗 40次")
        self.assertFalse(PVPTask._verify_free_cost(task, 1, 0))

    def test_the_checked_count_is_kept_for_the_result_wait(self):
        task = self._task("10倍战斗开始10", "36/40", "自动战斗 1次")
        self.assertTrue(PVPTask._verify_free_cost(task, 10, 1))
        self.assertEqual(1, task._verified_battles)

    def test_cancelled_dialog_never_presses_start(self):
        task = object.__new__(PVPTask)
        task.config = {"战斗场数": "2"}
        task._set_battle_count = lambda count: count
        task._verify_free_cost = lambda *_args: False
        self.assertFalse(PVPTask._select_battle_count(task, 10))

    def test_count_capped_by_free_cocktails_fights_what_is_free(self):
        # Live 2026-09-28: 3 wanted at x5, 10 free cocktails left -> the game
        # stops at 2; the run must go ahead with 2, still verified as free.
        task = object.__new__(PVPTask)
        task.config = {"战斗场数": "3"}
        task.log_info = lambda *_a, **_k: None
        task._set_battle_count = lambda count: 2
        checked = []
        task._verify_free_cost = lambda multiplier, count: checked.append(count) or True
        self.assertTrue(PVPTask._select_battle_count(task, 5))
        self.assertEqual([2], checked)

    def test_count_stepping_stops_at_the_cap(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_a: None
        task.log_info = lambda *_a, **_k: None
        task.sleep = lambda *_a: None
        presses = []
        task._click_reference = lambda *a, **k: presses.append(a)
        task._battle_count_value = lambda: 2
        with patch("src.tasks.PVPTask.PVP_COUNT_CONFIRM_SECONDS", 0.0):
            self.assertEqual(2, PVPTask._set_battle_count(task, 3))
        # MIN, +1, the same +1 once more (it may have been swallowed), then stop.
        self.assertLessEqual(len(presses), 3)

    def test_min_not_taken_is_pressed_once_more(self):
        # Leo 2026-11-05 「所有地方都要有補救方案」: a swallowed MIN left the
        # old count (6) and stepping stopped there, short of the target (2).
        from src.tasks.PVPTask import PVP_COUNT_MIN_POINT, PVP_COUNT_STEP_POINTS

        task = object.__new__(PVPTask)
        task.info_set = lambda *_a: None
        logs = []
        task.log_info = lambda message, **_k: logs.append(message)
        task.sleep = lambda *_a: None
        task._read_until = lambda read: read()
        task.press_and_confirm = lambda _label, press, confirmed, **_k: (press(), confirmed())[1]
        state = {"value": 6, "min_presses": 0}
        by_point = {point: name for name, point in PVP_COUNT_STEP_POINTS.items()}

        def click(x, y, after_sleep=0.0):
            if (x, y) == PVP_COUNT_MIN_POINT:
                state["min_presses"] += 1
                if state["min_presses"] > 1:  # the first MIN is swallowed
                    state["value"] = 1
                return
            state["value"] += {"big_plus": 10, "big_minus": -10, "plus": 1, "minus": -1}[by_point[(x, y)]]

        task._click_reference = click
        task._battle_count_value = lambda: state["value"]
        self.assertEqual(2, PVPTask._set_battle_count(task, 2))
        self.assertEqual(2, state["min_presses"])
        self.assertTrue(any("再按一次 MIN" in message for message in logs))

    def test_waits_look_once_even_with_no_time_left(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *_a: None
        task.sleep = lambda *_a: None
        task.capture_frame = lambda: None
        reads = []
        task._ocr_text = lambda *_a, **_k: reads.append(1) or "抽抽乐"
        with patch("src.tasks.PVPTask.monotonic", side_effect=[100.0, 200.0, 200.0, 200.0]):
            found, text = PVPTask._wait_for_ocr_patterns(task, ["抽抽乐"], timeout=0.0, name="x")
        self.assertTrue(found)
        self.assertEqual(1, len(reads))



class MaxBattleCountTest(unittest.TestCase):
    """YES-BD2 #63 (2026-10-28): 1倍 with 场数 MAX fought one battle.  The
    game's MAX was pressed once at its place and never read back; the check
    after it only asked that the cocktails cover the count shown, so the
    dialog's 「自动战斗1次」 passed."""

    def _dialog(self, free_text, multiplier=1, game_cap=None, free_reads=()):
        """``free_reads``: what the free-cocktail box reads first, one per
        look (a glitch on a frame); ``free_text`` after them (what is there)."""
        from src.tasks.PVPTask import PVP_COUNT_MIN_POINT, PVP_COUNT_STEP_POINTS
        from src.utils.pvp_dialog import parse_free_cocktails, step_moves

        task = object.__new__(PVPTask)
        task.config = {"战斗场数": "MAX"}
        task.info_set = lambda *_a, **_k: None
        task.log_info = Mock()
        task.log_warning = Mock()
        task.sleep = lambda *_a: None
        task.close_known_popup = lambda *_a, **_k: False
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._free_ap_switch_on = lambda: True
        task._free_cocktails_short = False
        free = parse_free_cocktails(free_text) or 0
        # With 仅使用免费 on the game goes no higher than the free cocktails pay for.
        cap = game_cap if game_cap is not None else free // multiplier
        # The dialog opens on 「自动战斗1次」; the game's own MAX press is swallowed.
        game = SimpleNamespace(count=1, steps=[])
        points = {PVP_COUNT_MIN_POINT: "min"}
        points.update({point: step for step, point in PVP_COUNT_STEP_POINTS.items()})

        def click_reference(x, y, after_sleep=0.0):
            step = points.get((x, y))
            game.steps.append(step)
            if step == "min":
                game.count = 1
            elif step is not None:
                game.count = max(1, min(cap, game.count + step_moves(step, 10)))

        task._click_reference = click_reference
        task._click_screen_reference = lambda *_a, **_k: None
        texts = {
            "PVP 战斗开始": f"{multiplier}倍战斗开始{multiplier}",
            "PVP 免费鸡尾酒": free_text,
        }
        glitches = list(free_reads)
        game.free_reads = 0

        def ocr_text(_frame, name, roi=None, ocr_scale=1.0):
            if name == "PVP 战斗次数":
                return f"自动战斗 {game.count}次"
            if name == "PVP 免费鸡尾酒":
                game.free_reads += 1
                if glitches:
                    return glitches.pop(0)
            return texts.get(name, "")

        task._ocr_text = ocr_text
        return task, game

    def _select(self, task, multiplier):
        with patch("src.tasks.PVPTask.PVP_COUNT_CONFIRM_SECONDS", 0.0):
            return PVPTask._select_battle_count(task, multiplier)

    def test_max_at_1x_fights_what_the_free_cocktails_pay_for(self):
        task, game = self._dialog("40/40 +1.42K")
        self.assertTrue(self._select(task, 1))
        self.assertEqual(40, game.count)
        self.assertEqual(40, task._verified_battles)

    def test_max_never_goes_past_40_cocktails(self):
        # Rewards can pile free cocktails past the daily 40 (player 2026-10-18).
        task, game = self._dialog("50/40 +1.42K")
        self.assertTrue(self._select(task, 1))
        self.assertEqual(40, task._verified_battles)

    def test_max_at_10x_is_what_the_free_cocktails_cover(self):
        task, game = self._dialog("36/40 +1.42K", multiplier=10)
        self.assertTrue(self._select(task, 10))
        self.assertEqual(3, task._verified_battles)

    def test_max_with_not_even_one_battle_free_is_the_day_done(self):
        task, game = self._dialog("5/40 +1.42K", multiplier=10)
        self.assertFalse(self._select(task, 10))
        self.assertTrue(task._free_cocktails_short)
        self.assertEqual([], game.steps)

    def test_max_with_the_free_cocktails_unread_starts_nothing(self):
        task, game = self._dialog("+1.42K")
        self.assertFalse(self._select(task, 1))
        self.assertEqual([], game.steps)
        message = task.log_warning.call_args.args[0]
        self.assertIn("MAX", message)
        self.assertIn("右上角读到「+1.42K」", message)

    def test_max_stops_where_the_game_stops(self):
        task, game = self._dialog("40/40 +1.42K", game_cap=38)
        self.assertTrue(self._select(task, 1))
        self.assertEqual(38, task._verified_battles)

    def test_max_a_dropped_digit_on_one_look_is_outvoted(self):
        # One frame reads 40 as 4: 4 battles would be fought and the day
        # called done.  Whichever look has the glitch, two others agree on 40.
        for glitches in (["4/40 +1.42K"], ["40/40 +1.42K", "4/40 +1.42K"]):
            with self.subTest(glitches=glitches):
                task, game = self._dialog("40/40 +1.42K", free_reads=glitches)
                self.assertTrue(self._select(task, 1))
                self.assertEqual(40, game.count)
                self.assertEqual(40, task._verified_battles)

    def test_max_a_dropped_digit_at_10x_does_not_end_the_day(self):
        # 40 read as 4 at 10倍 is "not even one battle": the day would end.
        task, game = self._dialog("40/40 +1.42K", multiplier=10, free_reads=["4/40 +1.42K"])
        self.assertTrue(self._select(task, 10))
        self.assertFalse(task._free_cocktails_short)
        self.assertEqual(4, task._verified_battles)

    def test_max_reads_that_never_agree_start_nothing_and_say_what_was_read(self):
        task, game = self._dialog("39/40 +1.42K", free_reads=["40/40 +1.42K", "4/40 +1.42K"])
        self.assertFalse(self._select(task, 1))
        self.assertEqual([], game.steps)
        # Not the day done: the next run reads again.
        self.assertFalse(task._free_cocktails_short)
        message = task.log_warning.call_args.args[0]
        self.assertIn("MAX", message)
        self.assertIn("40 / 4 / 39", message)

    def test_max_two_agreeing_reads_are_enough(self):
        task, game = self._dialog("40/40 +1.42K")
        steps = []
        set_count = PVPTask._set_battle_count

        def set_battle_count(count):
            steps.append(game.free_reads)
            return set_count(task, count)

        task._set_battle_count = set_battle_count
        self.assertTrue(self._select(task, 1))
        self.assertEqual([2], steps)


class BattleCountSettingTest(unittest.TestCase):
    def test_max_is_the_default_and_numbers_fix_the_count(self):
        from src.tasks.PVPTask import BATTLE_COUNT_OPTIONS, battle_count_setting

        self.assertEqual(0, battle_count_setting("MAX"))
        self.assertEqual(0, battle_count_setting(0))  # an old saved 0 still means MAX
        self.assertEqual(4, battle_count_setting("4"))
        self.assertEqual("MAX", BATTLE_COUNT_OPTIONS[0])
        self.assertEqual("40", BATTLE_COUNT_OPTIONS[-1])


class RewardPageAfterBattleTest(unittest.TestCase):
    """赛季奖励 covering the hub after a battle (player report 2026-10-12,
    v0.1.24: 「战斗结算或离开失败：目标倍率 40」 with the popup still up)."""

    def _task(self, pages, frame_size=(1920, 1080), hub_after_taps=1):
        task = object.__new__(PVPTask)
        task.config = {}
        task.info_set = lambda *_args, **_kwargs: None
        task.log_info = lambda *_args, **_kwargs: None
        task.sleep = lambda *_args, **_kwargs: None
        width, height = frame_size
        task.capture_frame = lambda: np.zeros((height, width, 3), dtype=np.uint8)
        clicks = []
        task.operate_click = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task._match = lambda _frame, _spec: SimpleNamespace(score=0.1)
        task._passes = lambda _result, _spec: len(clicks) >= hub_after_taps
        boxes = [
            SimpleNamespace(name=text, x=x, y=y, width=w, height=h)
            for text, x, y, w, h in pages
        ]
        task._ocr_boxes = lambda _frame, name, roi=None, **_kwargs: (
            boxes if name == "PVP 升降级确认" else []
        )
        return task, clicks

    def test_the_season_reward_is_tapped_away_on_its_dismiss_line(self):
        task, clicks = self._task(
            [("赛季奖励", 1180, 230, 200, 60), ("点击画面即可返回。", 1187, 822, 168, 30)]
        )
        self.assertEqual("hub", PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0)[0])
        self.assertEqual([((1187 + 84) / 1920, (822 + 15) / 1080)], clicks)

    def test_an_unread_dismiss_line_taps_the_blank_spot(self):
        for size in ((1920, 1080), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                task, clicks = self._task([("赛季奖励", 1180, 230, 200, 60)], frame_size=size)
                self.assertEqual(
                    "hub", PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0)[0]
                )
                self.assertEqual(1, len(clicks))
                self.assertAlmostEqual(1271 / 1920, clicks[0][0])
                self.assertAlmostEqual(837 / 1080, clicks[0][1])

    def test_a_dialog_with_a_button_is_never_tapped_as_a_reward_page(self):
        for button in ("确认", "确定", "购买", "补充", "取消"):
            with self.subTest(button=button):
                task, clicks = self._task(
                    [
                        ("赛季奖励", 1180, 230, 200, 60),
                        ("点击画面即可返回", 1187, 822, 168, 30),
                        (button, 900, 900, 120, 40),
                    ]
                )
                with patch(
                    "src.tasks.PVPTask.monotonic", side_effect=(0.0, 0.0, 0.5, 2.0)
                ):
                    state = PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=1.0)[0]
                self.assertEqual("timeout", state)
                self.assertEqual([], clicks)

    def test_a_page_that_never_closes_is_tapped_at_most_three_times(self):
        task, clicks = self._task([("赛季奖励", 1180, 230, 200, 60)], hub_after_taps=99)
        clock = iter(x * 0.5 for x in range(1000))
        with patch("src.tasks.PVPTask.monotonic", side_effect=lambda: next(clock)):
            state = PVPTask._wait_for_pvp_hub_or_confirm(task, timeout=2.0)[0]
        self.assertEqual("timeout", state)
        self.assertEqual(PVP_REWARD_PAGE_MAX_TAPS, len(clicks))
