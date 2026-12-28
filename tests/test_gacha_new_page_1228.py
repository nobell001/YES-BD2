"""无限抽抽乐 stopped halfway (YES-BD2 #197 #198 #199, 2026-12-28).

The light that sweeps over 4★ and 5★ cards made the old result page look like
a new one right after 「再抽一次」, while its dialog was opening.  The dialog
then stood unanswered (「没认出结果页的 10 张卡」), or the next presses landed on
a card and its detail stayed open for 45 s.

The two "light" pictures are one page of a live run in the 4K PC's 桌面分身
(简中, 2026-12-05), moments apart.
"""

import unittest

import cv2
import numpy as np

import src.tasks.InfiniteGachaTask as task_file
from src.tasks import infinite_gacha as gacha
from tests.test_infinite_gacha import DETAIL, DetailGame, FakeGame, frame
from tests.test_infinite_gacha import fake_task as plain_task

LIGHT_A = "result_light_a_cn_1080"
LIGHT_B = "result_light_b_cn_1080"
PAGES = (
    "result_mamonir_tw_1440",
    "result_maria_tw_1440",
    "result_a_tw_1080",
    "result_stall_tw_1080",
    "result_anastasia_cn_1080",
    LIGHT_A,
)


def fake_task(game, goal):
    task = plain_task(game, goal)
    task._forget_buttons()  # as run() begins
    task._server_ring_up = lambda **_k: False
    return task


def faces(name):
    image = frame(name)
    page = gacha.read_page(image)
    assert page.complete, name
    return task_file.faces_signature(image, page)


class Clock:
    """The task's clock: every sleep and every look takes its time."""

    def __init__(self, test, step=0.05):
        self.now = 100.0
        self.step = step
        real = task_file.monotonic
        task_file.monotonic = self.read
        test.addCleanup(setattr, task_file, "monotonic", real)

    def read(self):
        self.now += self.step / 10
        return self.now

    def sleep(self, seconds=0.0, *_a):
        self.now += max(self.step, float(seconds or 0.0))


class SameFacesTest(unittest.TestCase):
    def test_the_light_on_four_cards_is_still_the_same_page(self):
        a, b = frame(LIGHT_A), frame(LIGHT_B)
        # The old rule: raw grey faces, 0.97, two may differ.
        differ = 0
        for x, y in zip(gacha.read_page(a).cards, gacha.read_page(b).cards):
            grey = []
            for image, card in ((a, x), (b, y)):
                face = gacha.face(gacha.work_image(image), card)
                grey.append(cv2.resize(cv2.cvtColor(face, cv2.COLOR_BGR2GRAY), (16, 24)))
            differ += float(np.corrcoef(grey[0].ravel(), grey[1].ravel())[0, 1]) < 0.97
        self.assertGreater(differ, 2)  # these pictures do show the bug
        self.assertTrue(task_file.same_faces(faces(LIGHT_A), faces(LIGHT_B)))

    def test_other_pages_are_other_pages(self):
        seen = {name: faces(name) for name in PAGES}
        for i, one in enumerate(PAGES):
            for two in PAGES[i + 1 :]:
                self.assertFalse(task_file.same_faces(seen[one], seen[two]), (one, two))

    def test_one_other_card_is_another_page(self):
        a, b = faces(LIGHT_A), faces(LIGHT_B)
        b[3] = faces("result_maria_tw_1440")[3]
        self.assertFalse(task_file.same_faces(a, b))


class LightGame(FakeGame):
    """The old page stays up, its light moving, for some looks after 再抽一次."""

    def __init__(self, traditional=True, looks=4):
        super().__init__(traditional)
        self.screens["result"] = frame(LIGHT_A)
        self.screens["light"] = frame(LIGHT_B)
        self.looks = looks
        self.opening = 0

    def capture(self):
        if self.opening:
            self.opening -= 1
            if not self.opening:
                self.now = "dialog"
            else:
                return self.screens["light"]
        return super().capture()

    def words(self, image, roi, name):
        if image is self.screens["light"]:
            image = self.screens["result"]
        return super().words(image, roi, name)

    def click(self, x, y, after_sleep=0.0):
        if self.now == "result" and abs(y - 1000) < 30 and x < 1575:
            self.clicks.append((x, y))
            self.opening = self.looks
            return
        super().click(x, y, after_sleep)


class DrawAgainTest(unittest.TestCase):
    def test_the_old_page_under_the_light_is_not_a_new_result(self):
        for traditional in (True, False):
            game = LightGame(traditional)
            task = fake_task(game, ("Maria_1",))
            task.sleep = Clock(self).sleep
            self.assertTrue(task.run())
            self.assertEqual(1, task.draws)
            self.assertIn("抽到了", task.info["状态"])
            self.assertEqual("new", game.now)
            self.assertEqual(1, sum(c == task_file.REROLL_POINT for c in game.clicks))
            self.assertEqual(1, sum(1000 <= x <= 1090 and 600 < y < 720 for x, y in game.clicks))

    def test_another_page_without_our_confirm_counts_only_when_it_stays(self):
        game = FakeGame()
        clock = Clock(self)
        shots = []

        def capture():
            shots.append(clock.now)
            now = game.now
            if now == "dialog" and len(shots) < 3:
                now = ("new", "result")[len(shots) - 1]
            return game.screens[now]

        task = fake_task(game, ("Maria_1",))
        task.capture_frame = capture
        task.sleep = clock.sleep
        self.assertTrue(task._draw_again(faces("result_mamonir_tw_1440")))
        self.assertEqual("new", game.now)  # through 確認 and the animation
        self.assertIn(task_file.SKIP_POINT, game.clicks)

        # The player drew by hand: the page stays, so it is the new one.
        game = FakeGame()
        game.click = lambda x, y, after_sleep=0.0: setattr(game, "now", "new")
        task = fake_task(game, ("Maria_1",))
        task.sleep = clock.sleep
        began = clock.now
        self.assertTrue(task._draw_again(faces("result_mamonir_tw_1440")))
        self.assertGreaterEqual(clock.now - began, task_file.NEW_PAGE_STEADY)

    def test_another_page_seen_twice_with_the_old_one_between_did_not_stay(self):
        game = FakeGame()
        clock = Clock(self)
        looks = ["new", "result", "new"]

        def capture():
            now = game.now
            if now == "dialog" and looks:
                now = looks.pop(0)
                if now == "result":
                    clock.now += task_file.NEW_PAGE_STEADY
            return game.screens[now]

        task = fake_task(game, ("Maria_1",))
        task.capture_frame = capture
        task.sleep = clock.sleep
        self.assertTrue(task._draw_again(faces("result_mamonir_tw_1440")))
        self.assertEqual([], looks)
        self.assertEqual("new", game.now)  # through 確認 and the animation
        self.assertIn(task_file.SKIP_POINT, game.clicks)


class StrayPopupTest(unittest.TestCase):
    def test_a_dialog_nobody_answers_is_cancelled(self):
        for traditional in (True, False):
            game = FakeGame(traditional)
            game.now = "dialog"

            def click(x, y, after_sleep=0.0, game=game):
                game.clicks.append((x, y))
                game.now = "result"

            game.click = click
            task = fake_task(game, ("Maria_1",))
            task.sleep = Clock(self).sleep
            self.assertIsNotNone(task._read_result())
            self.assertEqual(1, len(game.clicks))
            x, y = game.clicks[0]
            self.assertLess(abs(x - 874), 45)  # 取消, not 確認
            self.assertLess(abs(y - 674), 20)

    def test_a_dialog_that_will_not_close_is_not_pressed_for_ever(self):
        game = FakeGame()
        game.now = "dialog"
        game.click = lambda x, y, after_sleep=0.0: game.clicks.append((x, y))
        task = fake_task(game, ("Maria_1",))
        task.sleep = Clock(self).sleep
        self.assertIsNone(task._read_result())
        self.assertEqual(task_file.PRESSES_MAX, len(game.clicks))

    def test_a_card_detail_left_open_is_closed(self):
        for traditional in (True, False):
            game = DetailGame(traditional)
            game.now = "detail"
            task = fake_task(game, ("Maria_1",))
            task.sleep = Clock(self).sleep
            self.assertIsNotNone(task._read_result())
            self.assertEqual([task_file.DETAIL_CLOSE_POINT], game.clicks)

    def test_a_confirm_that_fell_on_a_card_is_closed_and_drawn_again(self):
        """#199: the dialog was closing, 確認 opened the card under it."""
        for traditional in (True, False):
            game = DetailGame(traditional)
            real, fell = game.click, []

            def click(x, y, after_sleep=0.0, game=game, real=real, fell=fell):
                if game.now == "dialog" and not fell:
                    fell.append((x, y))
                    game.now = "detail"
                elif game.now == "detail" and (x, y) == task_file.SKIP_POINT:
                    pass  # ⏭ does nothing over the detail
                else:
                    real(x, y, after_sleep)

            game.click = click
            task = fake_task(game, ("Maria_1",))
            clock = Clock(self)
            task.sleep = clock.sleep
            began = clock.now
            self.assertTrue(task._draw_again(faces("result_anastasia_cn_1080")))
            self.assertEqual("new", game.now)
            self.assertIn(task_file.DETAIL_CLOSE_POINT, game.clicks)
            self.assertLess(clock.now - began, 15)

    def test_the_presses_are_off_the_buy_corner(self):
        self.assertEqual((874, 674), task_file.cancel_point(None))
        self.assertFalse(task_file.in_buy_box(*task_file.cancel_point(None)))
        self.assertFalse(task_file.in_buy_box(*task_file.DETAIL_CLOSE_POINT))
        self.assertFalse(gacha.read_page(frame(DETAIL)).complete)


if __name__ == "__main__":
    unittest.main()
