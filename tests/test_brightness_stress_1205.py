"""Brightness stress 2026-12-05: checks must keep their answer when the
whole capture is a bit darker or brighter (HDR, night light, monitor
brightness, clone desktop).

Each test replays real fixtures at x0.8 / x0.9 / x1.1 / x1.2, gamma
1.25 / 0.8 and -20 / +20, and checks both "still found" and "still not
found" frames, so a looser check cannot slip in false positives.
"""

import unittest
from pathlib import Path

import cv2
import numpy as np

FIXTURES = Path(__file__).parent / "fixtures"

VARIANTS = (
    ("mul", 1.0),
    ("mul", 0.8),
    ("mul", 0.9),
    ("mul", 1.1),
    ("mul", 1.2),
    ("gamma", 1.25),
    ("gamma", 0.8),
    ("add", -20),
    ("add", 20),
)


def _lut(kind, value):
    x = np.arange(256, dtype=np.float64)
    if kind == "mul":
        y = x * value
    elif kind == "gamma":
        y = 255.0 * np.power(x / 255.0, value)
    else:
        y = x + value
    return np.clip(np.round(y), 0, 255).astype(np.uint8)


def shifted(image, kind, value):
    """The same picture, brighter or darker; alpha stays as it is."""
    table = _lut(kind, value)
    if image.ndim == 3 and image.shape[2] == 4:
        out = image.copy()
        out[:, :, :3] = cv2.LUT(image[:, :, :3], table)
        return out
    return cv2.LUT(image, table)


def variant_name(kind, value):
    return f"{kind}:{value}"


class JunkGearNewMarkerTest(unittest.TestCase):
    """爛裝「!」新標記: the orange badge was read with a fixed V >= 200, so at
    x0.9 the share fell from 0.229 to 0.049 (gate 0.12) and no new item was
    found. Now also read relative to the badge's own white glyph."""

    CASES = {
        "grid_new_marked_leo_4k_at_1080.jpg": [(0, c) for c in range(5)],
        "grid_one_new_r_after_gacha_leo_4k_at_1080.jpg": [(0, 0)],
        "grid_r_no_badges_leo_4k_at_1080.jpg": [],
        "grid_r_silver_rings_leo_4k_at_1080.jpg": [],
        "grid_sr_badges_leo_4k_at_1080.jpg": [],
        "grid_ur_no_marks_leo_4k_at_1080.jpg": [],
    }
    BAGS = (
        "bag_bottom_buttons_leo_4k_at_1080.jpg",
        "bag_r_leo_4k_at_1080.jpg",
        "bag_sr_leo_4k_at_1080.jpg",
        "bag_ur_leo_4k_at_1080.jpg",
    )

    def test_new_marks_kept_and_unmarked_cells_stay_unmarked(self):
        from src.tasks.GearTasks import GRID_COLUMNS, GRID_ROWS
        from src.utils.junk_gear import leading_new_cells

        for name, wanted in self.CASES.items():
            crop = cv2.imread(str(FIXTURES / "junk_gear" / name))
            for kind, value in VARIANTS:
                with self.subTest(name=name, variant=variant_name(kind, value)):
                    frame = np.zeros((1080, 1920, 3), np.uint8)
                    frame[140 : 140 + crop.shape[0], 700 : 700 + crop.shape[1]] = shifted(
                        crop, kind, value
                    )
                    self.assertEqual(
                        wanted, leading_new_cells(frame, GRID_COLUMNS, GRID_ROWS, 40)
                    )

    def test_whole_bags_without_marks_stay_unmarked(self):
        from src.tasks.GearTasks import GRID_COLUMNS, GRID_ROWS
        from src.utils.junk_gear import leading_new_cells

        for name in self.BAGS:
            frame = cv2.imread(str(FIXTURES / "junk_gear" / name))
            for kind, value in VARIANTS:
                with self.subTest(name=name, variant=variant_name(kind, value)):
                    self.assertEqual(
                        [],
                        leading_new_cells(
                            shifted(frame, kind, value), GRID_COLUMNS, GRID_ROWS, 40
                        ),
                    )

    def test_a_dim_orange_patch_without_a_white_glyph_is_not_a_mark(self):
        # The relative reading needs the badge's bright glyph; a dull orange
        # patch alone (no glyph above V 150) keeps the old fixed gate.
        from src.utils.junk_gear import new_marker_ratio

        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[:, :] = (0, 70, 140)  # orange-ish, V 140
        self.assertLess(new_marker_ratio(frame, (500, 500)), 0.12)


class FieldTalkIconTest(unittest.TestCase):
    """F 鍵「!」(赶走跟随角色): brighter frames let the 3rd skill button pass
    the masked template (0.7585 >= 0.75 at x1.1), but the "!" glyph check
    behind it still says no, so nothing is pressed.  The whole decision
    (template AND glyph) must hold at every brightness."""

    CASES = (
        ("f_slot_followers_4k.png", True),
        ("f_slot_talk_4k.png", False),
        ("f_slot_circle_hand_4k.png", False),
        ("slot2_button_4k.png", False),
        ("slot3_button_4k.png", False),
    )

    def test_only_the_exclamation_is_pressed_at_every_brightness(self):
        from src.utils.field_followers import is_exclamation_glyph
        from tests.test_field_followers import SIZES, _frame, _passes

        for name, expected in self.CASES:
            for size in SIZES:
                for kind, value in VARIANTS:
                    with self.subTest(name=name, size=size, variant=variant_name(kind, value)):
                        frame = shifted(_frame(name, size), kind, value)
                        passed, result = _passes(frame)
                        if passed:
                            x, y = result.position
                            w, h = result.size
                            passed = is_exclamation_glyph(frame[y : y + h, x : x + w])
                        self.assertEqual(expected, passed)


class DispatchCrowdBalloonTest(unittest.TestCase):
    """派遣人群頭上「!」: a crowd makes one blind F press, so stray single
    hits must not add up to a "crowd" when the picture is a bit brighter or
    darker (snow x0.9, a pool edge x1.2, a PVP stage x1.1 and the F button's
    own "!" at gamma 1.25 did), and real crowds must stay found."""

    CROWD = {
        "pvp/hub_dispatch_crowd_leo_1080.jpg",
        "square/square_field_nav_menu_2k.jpg",
        "redemption_tower/field_spawn_2k.jpg",
        "redemption_tower/field_altar_marker_2k.jpg",
        "map_trade/ch14_town_field_leo_tw.jpg",
    }
    MORE_PICTURES = {"main_story/f_button_bang_live.jpg"}

    def test_crowd_only_where_there_is_one_at_every_brightness(self):
        import json

        from src.utils.follower_balloons import crowd_seen

        pages = json.loads((FIXTURES / "pages.json").read_text(encoding="utf-8"))["pages"]
        for path in sorted(set(pages) | self.CROWD | self.MORE_PICTURES):
            frame = cv2.imread(str(FIXTURES / path))
            if frame is None:
                continue
            for kind, value in VARIANTS:
                with self.subTest(picture=path, variant=variant_name(kind, value)):
                    self.assertEqual(path in self.CROWD, crowd_seen(shifted(frame, kind, value)))


class StoryCardCompletionIconsTest(unittest.TestCase):
    """卡帶 ✦ / 💀 完成圖示 on the 12-03 bar: raw pixel gates 0.93-0.95 lost
    the done card's grey icons at +-10 % (raw 0.84-0.93), so a card done
    this week read "unknown" and was entered again.  Done must stay done at
    every brightness, and an open card must never read done."""

    LEFTS = {1: 79, 5: 799, 13: 809, 14: 989, 17: 1529}
    CASES = {
        ("character", 1): ("completed", "completed"),
        ("character", 5): ("pending", "pending"),
        ("character_end", 13): ("pending", "pending"),
        ("character_end", 14): ("pending", "unknown"),
        ("character_end", 17): ("pending", "pending"),
    }
    # x0.9 to x1.1: the exact answer.  Wider changes: an open card may read
    # "unknown" (it is entered either way), never "completed".
    NEAR = {("mul", 1.0), ("mul", 0.9), ("mul", 1.1), ("add", -20), ("add", 20)}

    def test_done_stays_done_and_open_never_reads_done(self):
        from types import SimpleNamespace

        from src.tasks.map_trade.card_status import CardStatusDetector
        from src.tasks.map_trade.vision import Vision
        from tests.helpers import quick_bar_1203

        task = SimpleNamespace(config={}, info_set=lambda *_a: None, ocr=lambda **_k: [])
        detector = CardStatusDetector(Vision(task))
        for (name, number), wanted in self.CASES.items():
            base = quick_bar_1203.frame(name)
            centre = (round(self.LEFTS[number] + 14.5), round(896.5))
            for kind, value in VARIANTS:
                with self.subTest(card=number, variant=variant_name(kind, value)):
                    found = detector.detect(shifted(base, kind, value), centre)
                    got = (found.absorb.state.value, found.suppress.state.value)
                    if (kind, value) in self.NEAR or "completed" in wanted:
                        self.assertEqual(wanted, got)
                    else:
                        for want, have in zip(wanted, got):
                            self.assertIn(have, {want, "unknown"})


class StoryCardArtTest(unittest.TestCase):
    """卡帶 found by its cover art (the main way since 2026-10-09; the number
    badges are only the fallback when the art cannot settle): every card 8-17
    on Leo's clone bar stays found in place at every brightness."""

    def test_every_card_found_by_its_art_at_every_brightness(self):
        from tests.test_story_badge_grid import StoryBadgeGridTest, _load_fixture

        base = _load_fixture("native_1080_clone_q8_q17_bar.png")
        for kind, value in VARIANTS:
            frame = shifted(base, kind, value)
            for number in range(8, 18):
                with self.subTest(card=number, variant=variant_name(kind, value)):
                    navigator = StoryBadgeGridTest._navigator()
                    detection, reason = navigator._find_story_card(frame, number)
                    self.assertEqual("", reason)
                    assert detection is not None
                    self.assertEqual("card_art", detection.recovery_mode)
                    self.assertEqual(number, detection.best.number)
                    badge_x = 467.5 + (number - 10) * 180
                    self.assertLess(abs(detection.best.result.center[0] - badge_x), 6.0)


class UsedSkillIconTest(unittest.TestCase):
    """跑圖技能欄 召集 / 吸收: a used icon is dim by itself, so a capture 10 %
    darker took its plain pixel score under the 0.62 floor (player's 召集
    0.645 -> 0.601) and the icon read "absent".  Identity now also passes on
    the brightness-matched pixel; lit or used is still read from the bright
    core, and every other gate is unchanged."""

    USED = {
        "skill_bar/summon_used_under_count_player_1080.png": ("吸收", "召集"),
        "video_fhd/story_sandbox_used.png": ("吸收", "召集"),
        "field_circle_dungeon_leo_tw.jpg": ("吸收", "召集"),
        "field_circle_office_leo_tw.jpg": ("召集",),
        "field_circle_lava_rope_leo_tw.jpg": ("召集",),
        "field_circle_behind_pillar_leo_tw.jpg": ("召集",),
    }

    @staticmethod
    def _frame(name):
        image = cv2.imread(str(FIXTURES / "map_trade" / name))
        if name.startswith("skill_bar/"):
            frame = np.zeros((1080, 1920, 3), np.uint8)
            frame[640:1080, 1300:1920] = image[:440, :620]
            return frame
        if image.shape[1] != 1920:
            image = cv2.resize(image, (1920, 1080), interpolation=cv2.INTER_AREA)
        return image

    def test_used_icons_stay_used_at_every_brightness(self):
        from src.tasks.map_trade.action_icons import (
            ABSORB_ICON,
            ActionIconDetector,
            ActionIconState,
            SUMMON_ICON,
        )
        from src.tasks.map_trade.vision import Vision
        from tests.test_map_trade_video_regression import _VideoFixtureTask

        detector = ActionIconDetector(Vision(_VideoFixtureTask()))
        icons = {"吸收": ABSORB_ICON, "召集": SUMMON_ICON}
        for name, used in self.USED.items():
            base = self._frame(name)
            for kind, value in VARIANTS:
                frame = shifted(base, kind, value)
                for icon_name in used:
                    with self.subTest(picture=name, icon=icon_name, variant=variant_name(kind, value)):
                        found = detector.detect(frame, icons[icon_name])
                        self.assertEqual(ActionIconState.USED, found.state, found.reason)

    def test_an_empty_bar_has_no_icon_at_any_brightness(self):
        from src.tasks.map_trade.action_icons import (
            ABSORB_ICON,
            ActionIconDetector,
            ActionIconState,
            SUBDUE_ICON,
            SUMMON_ICON,
        )
        from src.tasks.map_trade.vision import Vision
        from tests.test_map_trade_video_regression import _VideoFixtureTask

        detector = ActionIconDetector(Vision(_VideoFixtureTask()))
        rng = np.random.default_rng(5)
        noise = rng.integers(20, 90, size=(1080, 1920, 3), dtype=np.uint8)
        for kind, value in VARIANTS:
            frame = shifted(noise, kind, value)
            for icon in (ABSORB_ICON, SUMMON_ICON, SUBDUE_ICON):
                with self.subTest(icon=icon.name, variant=variant_name(kind, value)):
                    self.assertEqual(ActionIconState.ABSENT, detector.detect(frame, icon).state)


if __name__ == "__main__":
    unittest.main()
