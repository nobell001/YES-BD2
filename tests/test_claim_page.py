import unittest

import numpy as np

from src.tasks.claim_page import SETTLED_BRIGHTNESS_RATIO, ClaimButton, ClaimPageMixin


def frame(title_level: int, body_level: int, height: int = 2160, width: int = 3840):
    image = np.full((height, width, 3), body_level, dtype=np.uint8)
    image[: round(110 / 1080 * height), : round(760 / 1920 * width)] = title_level
    return image


class SettleBrightnessTest(unittest.TestCase):
    def test_emptied_page_content_does_not_count_as_an_overlay(self):
        # Claiming all mail darkens the list area but not the title bar.
        before = ClaimPageMixin._frame_brightness(frame(title_level=36, body_level=60))
        after = ClaimPageMixin._frame_brightness(frame(title_level=36, body_level=20))
        self.assertGreaterEqual(after, before * SETTLED_BRIGHTNESS_RATIO)

    def test_overlay_dimming_the_title_bar_is_detected(self):
        before = ClaimPageMixin._frame_brightness(frame(title_level=74, body_level=56))
        dimmed = ClaimPageMixin._frame_brightness(frame(title_level=15, body_level=25))
        self.assertLess(dimmed, before * SETTLED_BRIGHTNESS_RATIO)

    def test_works_at_1080p_too(self):
        self.assertAlmostEqual(
            ClaimPageMixin._frame_brightness(frame(40, 90, 1080, 1920)),
            ClaimPageMixin._frame_brightness(frame(40, 10, 2160, 3840)),
            delta=1.0,
        )


class TitleWaitTest(unittest.TestCase):
    """Live 2026-09-27: 17 s of an unchanged 消耗品 page looked like a freeze."""

    def _task(self, titles):
        from types import SimpleNamespace
        from unittest.mock import patch

        clock = [0.0]
        reads = iter(titles)
        task = object.__new__(ClaimPageMixin)
        task.config = {}
        task.claim_log_name = "test"
        task.capture_frame = lambda: None
        task._page_title_text = lambda _f, _l: next(reads)
        task._match = lambda *_a: SimpleNamespace(score=-1.0)
        task.info_set = lambda *_a: None
        task.log_info = lambda *_a, **_k: None
        task._save_flow_diagnostic = lambda *_a: None
        task.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        patcher = patch("src.tasks.claim_page.monotonic", lambda: clock[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        return task, clock

    def test_unchanged_other_title_stops_the_wait_early(self):
        task, clock = self._task(["消耗品149/320"] * 40)
        self.assertFalse(task._wait_for_title("装备", ("装备",)))
        self.assertLessEqual(clock[0], 4.0)

    def test_loading_without_a_title_waits_for_the_page(self):
        task, _clock = self._task([""] * 12 + ["装备450/800"])
        self.assertTrue(task._wait_for_title("装备", ("装备",)))

    def test_title_changing_during_a_transition_is_not_cut_short(self):
        task, _clock = self._task(["消耗品"] * 5 + [""] * 4 + ["装备"])
        self.assertTrue(task._wait_for_title("装备", ("装备",)))


class ClaimAllConfirmTest(unittest.TestCase):
    """A swallowed 全部领取 press left the page unchanged, which read as
    「无新奖励或已直接领取」 with the rewards still there (press audit 10-09)."""

    BUTTON = ClaimButton((1200, 930, 720, 150), ("全部领取",))

    def _task(self, lands=(1,), popup_hides_button=False):
        from types import SimpleNamespace

        from src.tasks.RewardClaimTasks import MailRewardTask
        from src.utils.press_confirm import press_and_confirm

        game = {"lit": True, "presses": 0, "settled": 0}
        clock = [0.0]
        box = SimpleNamespace(name="全部领取", x=1500, y=980, width=200, height=50)

        def capture():
            image = np.zeros((1080, 1920, 3), dtype=np.uint8)
            image[980:1030, 1500:1700] = 252 if game["lit"] else 127
            return image

        def press(_target, **_kwargs):
            game["presses"] += 1
            if game["presses"] in lands:
                game["lit"] = False

        task = object.__new__(MailRewardTask)
        task.claim_log_name = "test"
        task.info = {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda *_a, **_k: None
        task.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        task.capture_frame = capture
        task._roi_boxes = lambda *_a: [] if popup_hides_button and not game["lit"] else [box]
        task._click_box = press
        task._sleep_after_recognition = lambda: None
        task._save_flow_diagnostic = lambda *_a: None
        task._settle_after_claim = lambda *_a: game.__setitem__("settled", 1) or True
        task.press_and_confirm = lambda label, do, confirmed, **options: press_and_confirm(
            label, do, confirmed, sleep=task.sleep, log=task.log_info, clock=lambda: clock[0],
            **options,
        )
        return task, game

    def test_swallowed_press_is_pressed_again_then_reported_as_failure(self):
        task, game = self._task(lands=())
        self.assertFalse(task._claim_all("普通邮箱", self.BUTTON, ("邮箱",)))
        self.assertEqual(2, game["presses"])
        self.assertEqual(0, game["settled"])
        self.assertIn("未领到", task.info["普通邮箱结果"])

    def test_button_turning_grey_is_claimed_with_one_press(self):
        task, game = self._task(lands=(1,))
        self.assertTrue(task._claim_all("普通邮箱", self.BUTTON, ("邮箱",)))
        self.assertEqual((1, 1), (game["presses"], game["settled"]))

    def test_first_press_lost_second_lands(self):
        task, game = self._task(lands=(2,))
        self.assertTrue(task._claim_all("每日任务", self.BUTTON, ("每日任务",)))
        self.assertEqual((2, 1), (game["presses"], game["settled"]))

    def test_reward_popup_covering_the_button_counts(self):
        task, game = self._task(lands=(1,), popup_hides_button=True)
        self.assertTrue(task._claim_all("普通邮箱", self.BUTTON, ("邮箱",)))
        self.assertEqual(1, game["presses"])


class SettleEscapeTest(unittest.TestCase):
    """Player 2026-10-12 (特别赛季通行证, 2560x1440 window): after the first
    claim an overlay stayed through three blank-space taps and the run
    stopped.  Leo 「關不掉 就按ESC做備案」: one Esc after the taps."""

    def _task(self, closes_on_escape):
        from types import SimpleNamespace
        from unittest.mock import patch

        from src.tasks import claim_page

        clock = [0.0]
        patcher = patch.object(claim_page, "monotonic", lambda: clock[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        state = {"overlay": True}
        presses = []

        def sleep(seconds=0.0):
            clock[0] += max(seconds, 0.3)

        def tap_escape(after_sleep=0.0):
            presses.append("esc")
            if closes_on_escape:
                state["overlay"] = False
            sleep(after_sleep)
            return True

        task = SimpleNamespace(
            config={},
            info_set=lambda *a, **k: None,
            log_info=lambda *a, **k: None,
            capture_frame=lambda: None,
            _roi_boxes=lambda *a, **k: [],
            _boxes_text=lambda boxes: "",
            _box_with=lambda boxes, keywords: None,
            _frame_brightness=lambda frame: 20.0 if state["overlay"] else 80.0,
            _title_visible=lambda *a: not state["overlay"],
            _click_reference=lambda *a, **k: (
                presses.append("tap") or sleep(k.get("after_sleep", 0))
            ),
            sleep=sleep,
            tap_escape=tap_escape,
            _note_why=lambda *a: None,
            _save_flow_diagnostic=lambda *a: None,
            claim_log_name="pass",
        )
        return task, presses

    def test_an_overlay_the_taps_leave_is_closed_by_escape(self):
        task, presses = self._task(closes_on_escape=True)
        self.assertTrue(ClaimPageMixin._settle_after_claim(task, "通行证", ("通行证",), 80.0))
        self.assertEqual(["tap", "tap", "tap", "esc"], presses)

    def test_escape_is_pressed_once_only(self):
        task, presses = self._task(closes_on_escape=False)
        self.assertFalse(ClaimPageMixin._settle_after_claim(task, "通行证", ("通行证",), 80.0))
        self.assertEqual(1, presses.count("esc"))


if __name__ == "__main__":
    unittest.main()


class SettleSlowPcTest(unittest.TestCase):
    """Player 4K v0.4.1 2026-11-19, 沙漠之花席比雅角色通行证: each full-screen
    look took ~2.6 s; the reward popup closed 3 s into the 10 s, a look or
    two after it still read covered (a fading banner), and the run stopped
    with the page open: 「领取后未能回到页面」."""

    LOOK_SECONDS = 2.6

    def _task(self, covered_after_close: float):
        from types import SimpleNamespace
        from unittest.mock import patch

        from src.tasks import claim_page

        clock = [0.0]
        patcher = patch.object(claim_page, "monotonic", lambda: clock[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        state = {"popup": True, "closed_at": None}
        presses = []
        popup_box = SimpleNamespace(name="点击画面即可返回")

        def sleep(seconds=0.0):
            clock[0] += max(seconds, 0.0)

        def capture():
            clock[0] += self.LOOK_SECONDS
            return None

        def covered():
            if state["popup"]:
                return True
            return clock[0] - state["closed_at"] < covered_after_close

        def click_box(_box, after_sleep=0.0):
            presses.append("close")
            state["popup"] = False
            sleep(after_sleep)
            state["closed_at"] = clock[0]

        task = SimpleNamespace(
            config={},
            info_set=lambda *a, **k: None,
            log_info=lambda *a, **k: None,
            capture_frame=capture,
            _roi_boxes=lambda *a, **k: [popup_box] if state["popup"] else [],
            _boxes_text=lambda boxes: " ".join(b.name for b in boxes),
            _box_with=lambda boxes, keywords: next(
                (b for b in boxes if any(k in b.name for k in keywords)), None
            ),
            _save_reward_picture=lambda *a, **k: None,
            _click_box=click_box,
            _frame_brightness=lambda frame: 20.0 if covered() else 80.0,
            _title_visible=lambda *a: not covered(),
            _click_reference=lambda *a, **k: presses.append("tap") or sleep(k.get("after_sleep", 0)),
            sleep=sleep,
            tap_escape=lambda after_sleep=0.0: presses.append("esc") or True,
            _note_why=lambda *a: None,
            _save_flow_diagnostic=lambda *a: None,
            claim_log_name="pass",
        )
        return task, presses

    def test_page_back_after_a_covered_look_on_a_slow_pc(self):
        task, presses = self._task(covered_after_close=6.0)
        self.assertTrue(ClaimPageMixin._settle_after_claim(task, "席比雅", ("通行证",), 80.0))
        self.assertEqual(["close"], presses)

    def test_page_covered_for_good_still_fails(self):
        task, presses = self._task(covered_after_close=10_000.0)
        self.assertFalse(ClaimPageMixin._settle_after_claim(task, "席比雅", ("通行证",), 80.0))
        self.assertEqual(1, presses.count("esc"))


class OverrideSignatureTest(unittest.TestCase):
    """Live 2026-09-28: a shared helper added to ClaimPageMixin had the name
    of CraftGearTask's own method, and craft gear crashed on the bag page."""

    def test_task_overrides_keep_the_mixin_signatures(self):
        import importlib
        import inspect
        import pkgutil

        import src.tasks as tasks_pkg

        for module_info in pkgutil.iter_modules(tasks_pkg.__path__):
            importlib.import_module(f"src.tasks.{module_info.name}")

        def subclasses(cls):
            for sub in cls.__subclasses__():
                yield sub
                yield from subclasses(sub)

        shared = {
            name: member
            for name, member in vars(ClaimPageMixin).items()
            if inspect.isfunction(member)
        }
        for cls in set(subclasses(ClaimPageMixin)):
            for name, base in shared.items():
                override = vars(cls).get(name)
                if override is None or not inspect.isfunction(override):
                    continue
                with self.subTest(cls=cls.__name__, method=name):
                    self.assertEqual(
                        list(inspect.signature(base).parameters),
                        list(inspect.signature(override).parameters),
                    )

    def test_test_fakes_keep_the_mixin_signatures(self):
        """12-03 #676 and 12-04 #703: a fake in another test file overrode a
        ClaimPageMixin method with other parameter names. The check above only
        sees classes that are loaded, so the per-file gate passed and the
        one-batch YES-BD2 Build failed. Read every test file's source instead."""
        import ast
        import importlib
        import inspect
        import pkgutil
        from pathlib import Path

        import src.tasks as tasks_pkg

        for module_info in pkgutil.iter_modules(tasks_pkg.__path__):
            importlib.import_module(f"src.tasks.{module_info.name}")

        def subclasses(cls):
            for sub in cls.__subclasses__():
                yield sub
                yield from subclasses(sub)

        claim_names = {"ClaimPageMixin"} | {c.__name__ for c in subclasses(ClaimPageMixin)}
        shared = {
            name: list(inspect.signature(member).parameters)
            for name, member in vars(ClaimPageMixin).items()
            if inspect.isfunction(member)
        }

        def base_name(node):
            if isinstance(node, ast.Attribute):
                return node.attr
            if isinstance(node, ast.Name):
                return node.id
            return None

        def params(func):
            a = func.args
            names = [p.arg for p in a.posonlyargs + a.args]
            if a.vararg:
                names.append(a.vararg.arg)
            names += [p.arg for p in a.kwonlyargs]
            if a.kwarg:
                names.append(a.kwarg.arg)
            return names

        files = {
            path.stem: ast.parse(path.read_text(encoding="utf-8"))
            for path in sorted(Path(__file__).resolve().parent.glob("test_*.py"))
        }
        classes = {
            stem: [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)] for stem, tree in files.items()
        }
        # 12-30 v0.6.20: a fake built on a fake of another test file passed the
        # per-file gate and failed the Build.  {local name: (file, its name)}.
        borrowed = {
            stem: {
                name.asname or name.name: (node.module.rpartition(".")[2], name.name)
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module
                for name in node.names
            }
            for stem, tree in files.items()
        }
        fakes = {stem: set() for stem in files}

        def is_fake(stem, name):
            origin, theirs = borrowed[stem].get(name, ("", ""))
            return name in claim_names or name in fakes[stem] or theirs in fakes.get(origin, ())

        grew = True
        while grew:  # a fake may subclass another fake, here or in another file
            grew = False
            for stem, found in classes.items():
                for cls in found:
                    if cls.name not in fakes[stem] and any(is_fake(stem, base_name(b)) for b in cls.bases):
                        fakes[stem].add(cls.name)
                        grew = True
        self.assertIn("StageFlow", fakes["test_hunt_stage_locked_1230"])  # one of another file's
        for stem, found in classes.items():
            for cls in found:
                if cls.name not in fakes[stem]:
                    continue
                for func in cls.body:
                    if isinstance(func, ast.FunctionDef) and func.name in shared:
                        with self.subTest(file=f"{stem}.py", cls=cls.name, method=func.name):
                            self.assertEqual(shared[func.name], params(func))
