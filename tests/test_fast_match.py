"""fast_match gives the full match's answer, only sooner."""

from __future__ import annotations

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.utils import fast_match, image_utils

ROOT = Path(__file__).resolve().parents[1]


def _scenery(height=720, width=1280, seed=3):
    """Smooth random scenery, so nothing in it looks like an icon."""
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 256, (height // 40, width // 40), dtype=np.uint8)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)


def _icon(size=60):
    icon = np.full((size, size), 40, dtype=np.uint8)
    cv2.circle(icon, (size // 2, size // 2), size // 3, 230, -1)
    cv2.line(icon, (8, 8), (size - 9, size - 9), 120, 7)
    return icon


class FastMatchTest(unittest.TestCase):
    def _both(self, search, icon, mask=None, floor=0.8, shape=None, pixel=0.0):
        gates = {"template_threshold": floor, "pixel_threshold": pixel, "zncc_threshold": shape}
        full = image_utils.template_match_response(search, icon, mask)
        fast = fast_match.response_above(
            search, icon, mask, floor, image_utils.template_match_response, shape
        )
        found = None
        if fast is not None:
            self.assertEqual(full.shape, fast.shape)
            found = image_utils.best_pixel_valid_match(fast, search, icon, mask, **gates)
        return image_utils.best_pixel_valid_match(full, search, icon, mask, **gates), found

    def test_an_icon_anywhere_is_found_at_the_same_pixel(self):
        icon = _icon()
        rng = np.random.default_rng(1)
        # The corners too: the last rows and columns are not whole cells.
        places = [(0, 0), (720 - 60, 1280 - 60), (0, 1220), (660, 0)]
        places += [(int(rng.integers(0, 660)), int(rng.integers(0, 1220))) for _ in range(20)]
        for top, left in places:
            with self.subTest(top=top, left=left):
                search = _scenery()
                search[top : top + 60, left : left + 60] = icon
                full, fast = self._both(search, icon)
                self.assertEqual((left, top), full.location)
                self.assertEqual(full.location, fast.location)
                self.assertAlmostEqual(full.score, fast.score, places=4)

    def test_a_faded_noisy_masked_icon_is_found_too(self):
        icon = _icon()
        mask = np.zeros_like(icon)
        cv2.circle(mask, (30, 30), 26, 255, -1)
        rng = np.random.default_rng(2)
        for _ in range(12):
            search = _scenery()
            top, left = int(rng.integers(0, 660)), int(rng.integers(0, 1220))
            under = search[top : top + 60, left : left + 60].astype(float)
            shown = icon * 0.8 + under * 0.2 + rng.normal(0, 8, icon.shape)
            shown = np.where(mask > 0, shown, under)
            search[top : top + 60, left : left + 60] = np.clip(shown, 0, 255)
            full, fast = self._both(search, icon, mask, 0.88, shape=0.78, pixel=0.7)
            self.assertIsNotNone(full)
            self.assertEqual(full.location, fast.location)

    def test_no_icon_is_no_match_without_a_full_look(self):
        def full_match(*_args):
            self.fail("the shrunk look already ruled everything out")

        search = np.full((720, 1280), 90, dtype=np.uint8)
        search[100:200, 100:900] = 140
        self.assertIsNone(fast_match.response_above(search, _icon(), None, 0.9, full_match))

    def test_a_flat_or_black_screen_does_not_crash(self):
        for value in (0, 255):
            search = np.full((720, 1280), value, dtype=np.uint8)
            self.assertEqual((None, None), self._both(search, _icon()))

    def test_left_to_the_full_match(self):
        search, icon, mask = _scenery(), _icon(), np.full((60, 60), 255, dtype=np.uint8)
        # A mask with no shape floor, a floor too low to tell, a tiny icon, a
        # small area.
        self.assertIsNone(fast_match.spots(search, icon, mask, 0.9))
        self.assertIsNone(fast_match.spots(search, icon, None, 0.35))
        self.assertIsNone(fast_match.spots(search, icon[:20, :20], None, 0.9))
        self.assertIsNone(fast_match.spots(search[:150, :150], icon, None, 0.9))


class CheaperGatesTest(unittest.TestCase):
    """image_utils' 8-bit shortcuts give what the float sums gave."""

    def test_same_numbers_as_on_float_copies(self):
        rng = np.random.default_rng(7)
        for _ in range(200):
            height, width = rng.integers(6, 60, 2)
            region = rng.integers(0, 256, (height, width), dtype=np.uint8)
            icon = rng.integers(0, 256, (height, width), dtype=np.uint8)
            mask = (rng.random((height, width)) < 0.5).astype(np.uint8) * 255
            for used in (None, mask):
                fast = image_utils.pixel_similarity(region, icon, used)
                slow = image_utils.pixel_similarity(
                    region.astype(np.float32), icon.astype(np.float32), used
                )
                self.assertAlmostEqual(slow, fast, places=5)
                fast = image_utils.masked_contrast_ratio(region, icon, used)
                slow = image_utils.masked_contrast_ratio(
                    region.astype(np.float32), icon.astype(np.float32), used
                )
                self.assertAlmostEqual(slow, fast, places=4)

    def test_an_empty_mask_is_no_match(self):
        icon, nothing = _icon(), np.zeros((60, 60), dtype=np.uint8)
        self.assertEqual(-1.0, image_utils.pixel_similarity(icon, icon, nothing))
        self.assertEqual(0.0, image_utils.masked_contrast_ratio(icon, icon, nothing))

    def test_undefined_scores_are_no_match(self):
        response = np.array([[0.5, np.nan, np.inf], [-np.inf, 1.0, 1.1]], dtype=np.float32)
        image_utils.sanitize_template_response(response)
        np.testing.assert_array_equal(
            np.array([[0.5, -1, -1], [-1, 1, -1]], dtype=np.float32), response
        )


if __name__ == "__main__":
    unittest.main()
