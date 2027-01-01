"""2K clone 2026-12-30 13:42: a run started with the game on 每日结算 waited
3 min 6 s for a login that never came, then one back press was home.

The tool knew that page all along (recovery.in_game_page); it was only asked
after the 180 s of the quiet check.  And pages it did not know even then: a
story, a shop keeper's menu, 格魯Talk, a shop dimmed under its own box, every
page of the English client.  All on real pictures here."""

import unittest
from unittest import mock

import numpy as np

from src.tasks import recovery
from src.tasks.trigger import AutoLoginTask as login_module
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, MatchResult
from tests import test_page_lookalikes as lookalikes
from tests.test_special_page_start_1229 import box, picture

IN_GAME = {
    "简中": (
        "daily_settle/settle_1203_cn_before.png",
        "daily_settle/reward_1210_cn_mail.jpg",
        "affinity/detail_lv20_done_2k.jpg",
        "main_story/full/story_bright_snow_cn.jpg",
        "main_story/talent_menu_live.jpg",
        "map_trade/merchant_menu_after_buy_summary.jpg",
        "steal/hud_covered_1208/cn_4k_c5_love_panel.jpg",
        "glu_talk/contacts_all_max_cn.jpg",
        "soul_wager/token_bought_cn.png",
        "gather/quarry_cn.jpg",
    ),
    "繁中": (
        "event_reward/exchange_page_tw_2k_as_1080.jpg",
        "affinity/detail_lv15_locked_tw_1080p.jpg",
        "affinity/story_playing_tw_1080p.jpg",
        "affinity/story_skip_dialog_tw_1080p.jpg",
        "glu_talk/chats_none_left0_tw.jpg",
        "glu_talk/chat_ended_left3_tw.jpg",
        "glu_talk/regulars_none_full_tw.jpg",
        "soul_wager/token_bought_tw.png",
        "map_trade/trade_shop/sell_list_merged_tw_2k_clone_s12.jpg",
        # The 领地 (2K clone 2027-01-01: 6 min 19 s of waiting for a login).
        "gather/quarry_tw.jpg",
        "gather/forest_tw.jpg",
        "gather/no_site.jpg",
        "gather/gain_lines_over_tree.jpg",
        "gather/menu_tw.jpg",
    ),
    "English": (
        "english_client/gacha_page.jpg",
        "english_client/event_normal.jpg",
        "english_client/glutalk_contacts.jpg",
        "soul_wager/opening_story_en.jpg",
    ),
}
# The login, its boxes and the pictures between: never in the game.
NOT_IN_GAME = (
    "title/title_touch_2k_clone.jpg",
    "title/title_starting_2k_clone.jpg",
    "title/title_no_touch_simulated.jpg",
    "title/terms_dialog_cn_4k_clone_1206.jpg",
    "title/loading_logo_2k_clone.jpg",
    "title/no_picture_flat_4k_clone_1120.jpg",
    "pvp/stage_loading_issue189_1080.jpg",
    "map_trade/loading_live/cartridge_loading_grey_p95_22_p99_22.jpg",
    "map_trade/loading_live/teleport_loading_black_p95_0_p99_0.jpg",
    "map_trade/loading_live/teleport_loading_circle_large_p95_33_p99_75.jpg",
)


@unittest.skipIf(lookalikes.ONNXPaddleOcr is None, "onnxocr not installed")
class RealPicturesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.navigator = lookalikes.navigator_with_real_ocr()

    def _in_game(self, name):
        task = self.navigator.task
        task.capture_frame = lambda: picture(name)
        return recovery.in_game_page(task)

    def test_pages_of_every_client_count_as_in_the_game(self):
        for client, names in IN_GAME.items():
            for name in names:
                with self.subTest(client=client, picture=name):
                    self.assertTrue(self._in_game(name))

    def test_the_login_and_loading_pictures_never_do(self):
        for name in NOT_IN_GAME:
            with self.subTest(picture=name):
                self.assertFalse(self._in_game(name))


class PageWordsTest(unittest.TestCase):
    SHAPE = (1080, 1920, 3)

    def test_the_title_in_either_script(self):
        for title in ("每日结算", "每日結算"):
            with self.subTest(title=title):
                self.assertTrue(recovery._page_words([box(title, 260, 30)], self.SHAPE))

    def test_the_same_words_elsewhere_say_nothing(self):
        for x, y in ((900, 500), (260, 400), (20, 30)):
            self.assertFalse(recovery._page_words([box("每日結算", x, y)], self.SHAPE))

    def test_the_corner_of_the_title_screen_says_nothing(self):
        boxes = [box("v2.38.11(FHD-902:727)", 275, 30), box("UID:20756418", 275, 60)]
        self.assertFalse(recovery._page_words(boxes, self.SHAPE))

    def test_glu_talk_by_its_window_name(self):
        self.assertTrue(recovery._page_words([box("GLU TALK", 480, 270)], self.SHAPE))


class LoginLooksAtOnceTest(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]
        self.inside = True
        self.looks = 0
        self.home_works = True

        def look(_task):
            self.looks += 1
            return self.inside

        for patch in (
            mock.patch.object(login_module, "monotonic", lambda: self.now[0]),
            mock.patch.object(recovery, "in_game_page", look),
            mock.patch.object(recovery, "recover_to_home", self._home),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.trips = []

    def _home(self, _task):
        self.trips.append(self.now[0])
        return self.home_works

    def _task(self, *, waiting=True, panel=False, text=""):
        miss = MatchResult(-1.0, (0, 0), (0, 0), pixel_score=-1.0)
        task = AutoLoginTask.__new__(AutoLoginTask)
        task.config, task._no_login_signal_since = {}, None
        task._finished, task._state, task.logged_in = False, "waiting", False
        for name in ("log_info", "log_warning", "info_set"):
            setattr(task, name, lambda *_a, **_k: None)
        task._set_stage = task._set_action = task._release_login_gated_batch = lambda *_a: None
        task.mark_logged_in = lambda: setattr(task, "logged_in", True)
        task._run_waits_for_login = lambda: waiting
        task._waiting_run_name = lambda: "自动钓鱼"
        task._login_page_ocr = lambda _frame: ([], text)
        for name in ("_maintenance_blocks", "_terms_dialog_blocks", "_server_notice_blocks",
                     "_is_browndustx_confirm", "_title_without_touch", "_already_fishing",
                     "_rest_when_nobody_waits"):
            setattr(task, name, lambda *_a: False)
        task._find_update_download_button = task._find_browndustx_confirm_ocr_box = lambda *_a: None
        task._download_progress_text = lambda *_a: ""
        task._match = lambda *_a: miss
        task._is_browndustx_present = lambda *_a: panel
        return task

    def _poll(self, task, seconds):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        end = self.now[0] + seconds
        while self.now[0] < end and not task._finished:
            task._wait_browndustx_then_login(frame)
            self.now[0] += 1.0

    def test_home_within_seconds_not_three_minutes(self):
        # panel=True is the live case: 每日结算 passed for the BrownDustX panel.
        for panel in (False, True):
            with self.subTest(taken_for_the_panel=panel):
                self.now[0], self.trips = 1000.0, []
                task = self._task(panel=panel)
                self._poll(task, 30)
                self.assertTrue(task._finished and task.logged_in)
                self.assertEqual([1001.0], self.trips)

    def test_one_look_alone_is_not_enough(self):
        task = self._task()
        self.assertFalse(task._already_in_game_page(""))
        self.inside = False
        self.assertFalse(task._already_in_game_page(""))
        self.inside = True
        self.now[0] += login_module.IN_GAME_LOOK_SECONDS
        self.assertFalse(task._already_in_game_page(""))
        self.assertEqual([], self.trips)

    def test_a_login_loading_is_looked_at_every_few_seconds_only(self):
        self.inside = False
        task = self._task()
        self._poll(task, 60)
        self.assertEqual(60 / login_module.IN_GAME_LOOK_SECONDS, self.looks)
        self.assertEqual([], self.trips)

    def test_nobody_waiting_or_the_panel_read_is_left_alone(self):
        for kwargs in ({"waiting": False}, {"text": "BrownDustX 1.9.4 CONFIRM"}, {"text": "BDX"}):
            with self.subTest(**kwargs):
                self._poll(self._task(**kwargs), 30)
                self.assertEqual(0, self.looks)

    def test_a_way_home_that_fails_is_not_pressed_for_ever(self):
        self.home_works = False
        task = self._task()
        self._poll(task, login_module.PRELOGIN_QUIET_RECOVERY_SECONDS)
        self.assertEqual(login_module.EARLY_HOME_TRIES, len(self.trips))
        gaps = [b - a for a, b in zip(self.trips, self.trips[1:])]
        self.assertTrue(all(gap >= login_module.SPECIAL_PAGE_RETRY_SECONDS for gap in gaps))
        # The check behind it goes on as before.
        self.home_works = True
        self._poll(task, 5)
        self.assertTrue(task._finished)


if __name__ == "__main__":
    unittest.main()
