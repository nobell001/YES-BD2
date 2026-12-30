"""The game's server-wait ring: clicks wait for it to go (YES-BD2 #138).

Player v0.5.55 (桌面分身 1080p, 跑商 卖): for about 40 s the game ignored every
click while Esc still worked; all five pictures of the report show the ring
(navy disk, white icon, turning grey arc) at x 960, y 420.  Live 4K 桌面分身
2026-12-19: a click while the ring was up was ignored 6 of 6 times.  Leo
2026-12-19 「那就改 但也不能無限等下去吧」: wait, but WAIT_MAX_SECONDS at most.
"""

import inspect
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import BaseBD2Task as base_module
from src.tasks.BaseBD2Task import BaseBD2Task
from src.utils import server_wait

FIXTURES = Path(__file__).parent / "fixtures"
RING_PICTURES = (
    "server_wait/ring_sell_cn_player_1080_v0555.jpg",
    "server_wait/ring_sell_cn_player_1080_v0555_b3.jpg",
    # An older shop capture had it too (part of the page, 1440x810).
    "map_trade/trade_shop/before_purchase.png",
    "map_trade/cooking_batch_done_cn_issue192_1080.jpg",  # YES-BD2 #192
)


# Live 4K 桌面分身 2026-12-19, 84x84 around (960, 420) of the 1080p picture:
# beside 洛兹 in 梦幻广场 (orange house behind: the disk shows no navy at all)
# and the dark 价目表 page.
LIVE_CROPS = (
    "server_wait/ring_square_beside_roz_live_4k_clone_1080_crop84.png",
    "server_wait/ring_price_list_live_4k_clone_1080_crop84.png",
)


def _read(name):
    frame = cv2.imread(str(FIXTURES / name))
    assert frame is not None, name
    return frame


def _placed(name):
    """A live crop back in its place on a black 1920x1080 picture."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[378:462, 918:1002] = _read(name)
    return frame


class RingShownTest(unittest.TestCase):
    def test_players_pictures(self):
        for name in RING_PICTURES:
            with self.subTest(name):
                self.assertTrue(server_wait.ring_shown(_read(name)), server_wait.scores(_read(name)))

    def test_live_crops_bright_backdrop_too(self):
        for name in LIVE_CROPS:
            with self.subTest(name):
                self.assertTrue(server_wait.ring_shown(_placed(name)))
        # Beside 洛兹 it has no navy: only its shape tells it.
        square = _placed(LIVE_CROPS[0])
        self.assertLess(server_wait.scores(square)[0], server_wait.DISK_NAVY_MIN)
        self.assertGreaterEqual(server_wait.shape_share(square), server_wait.RAY_SHARE_MIN)

    def test_any_window_size(self):
        for frame in (_read(RING_PICTURES[0]), _placed(LIVE_CROPS[0])):
            for size in ((1280, 720), (1600, 900), (2560, 1440), (3840, 2160)):
                with self.subTest(size):
                    self.assertTrue(server_wait.ring_shown(cv2.resize(frame, size, interpolation=cv2.INTER_AREA)))

    def test_no_other_page_has_it(self):
        # Every page picture the look-alike test knows, both clients.
        pages = json.loads((FIXTURES / "pages.json").read_text(encoding="utf-8"))["pages"]
        seen = 0
        for name in pages:
            if name in RING_PICTURES or not name.lower().endswith((".png", ".jpg", ".jpeg")):
                continue
            frame = cv2.imread(str(FIXTURES / name))
            if frame is None:
                continue
            seen += 1
            with self.subTest(name):
                self.assertFalse(server_wait.ring_shown(frame), server_wait.scores(frame))
        self.assertGreater(seen, 100)

    def test_bright_band_alone_is_not_it(self):
        # 主页 art gave the arc's band 0.47-0.51 light with no ring (live
        # 4K): a bright band with no icon in the middle is not the ring.
        frame = np.full((1080, 1920, 3), 90, np.uint8)
        cv2.circle(frame, (960, 420), 21, (200, 200, 200), 4)
        self.assertFalse(server_wait.ring_shown(frame))
        cv2.circle(frame, (960, 420), 2, (230, 230, 230), -1)
        self.assertTrue(server_wait.ring_shown(frame))  # icon + arc = the shape

    def test_ring_gone_is_not_it(self):
        frame = _read(RING_PICTURES[0]).copy()
        height, width = frame.shape[:2]
        cx, cy = int(width * 0.5), int(height * 420 / 1080)
        frame[cy - 30 : cy + 31, cx - 30 : cx + 31] = (40, 30, 28)  # the shop's dark backdrop
        self.assertFalse(server_wait.ring_shown(frame))

    def test_no_frame(self):
        self.assertFalse(server_wait.ring_shown(None))


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _task(frames, clock):
    frames = iter(frames)
    lines = []
    task = SimpleNamespace(
        info_set=lambda key, value: lines.append(("info", key, value)),
        log_info=lambda text, *a, **k: lines.append(("info_log", text)),
        log_warning=lambda text, *a, **k: lines.append(("warning", text)),
        sleep=clock.sleep,
        _ring_frame=lambda: next(frames, None),
    )
    return task, lines


class WaitBeforeClickTest(unittest.TestCase):
    def setUp(self):
        self.ring = _read(RING_PICTURES[0])
        self.clear = self.ring.copy()
        height, width = self.clear.shape[:2]
        cx, cy = int(width * 0.5), int(height * 420 / 1080)
        self.clear[cy - 30 : cy + 31, cx - 30 : cx + 31] = (40, 30, 28)
        self.clock = _Clock()
        patcher = mock.patch.object(base_module.time, "monotonic", self.clock.monotonic)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_ring_clicks_at_once(self):
        task, lines = _task([self.clear], self.clock)
        self.assertFalse(BaseBD2Task._wait_server_ring(task, "MAX"))
        self.assertEqual(self.clock.now, 1000.0)
        self.assertEqual(lines, [])

    def test_waits_for_the_ring_to_go(self):
        task, lines = _task([self.ring] * 9 + [self.clear], self.clock)
        self.assertFalse(BaseBD2Task._wait_server_ring(task, "MAX"))
        waited = self.clock.now - 1000.0
        self.assertAlmostEqual(waited, 9 * server_wait.LOOK_EVERY_SECONDS)
        self.assertTrue(any(line[0] == "info_log" and "转圈" in line[1] for line in lines))
        self.assertFalse(any(line[0] == "warning" for line in lines))

    def test_never_waits_forever(self):
        task, lines = _task([self.ring] * 1000, self.clock)
        self.assertTrue(BaseBD2Task._wait_server_ring(task, "MAX"))
        waited = self.clock.now - 1000.0
        # The same picture each time: nothing turns, so it may be the page's own.
        self.assertGreaterEqual(waited, server_wait.UNPROVEN_WAIT_SECONDS)
        self.assertLess(waited, server_wait.UNPROVEN_WAIT_SECONDS + 1.0)
        warnings = [line[1] for line in lines if line[0] == "warning"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("可能网络卡", warnings[0])

    def test_no_picture_never_waits(self):
        task, lines = _task([], self.clock)
        self.assertFalse(BaseBD2Task._wait_server_ring(task, "MAX"))
        self.assertEqual(self.clock.now, 1000.0)

    def test_every_click_looks_first(self):
        source = inspect.getsource(BaseBD2Task.operate_click)
        self.assertLess(source.index("_wait_server_ring"), source.index("self.operate("))


if __name__ == "__main__":
    unittest.main()
