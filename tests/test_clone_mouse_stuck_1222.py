"""YES-BD2 #173 (v0.5.70, 2026-12-23): with the 桌面分身 open, clicks on title
bars and other programs did nothing on the main desktop until Ctrl+Alt+Del,
and Alt+F4 went into the clone, where the game closed.

A mouse button whose up never reaches Windows looks like that, and the tool's
own mouse hook could cause it: the player presses, the tool takes the mouse,
and the release was kept off with the rest.  CloneDesktop.cs is built on the
player's PC; its side is checked as text."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from src.tasks import takeover
from src.utils import mouse_guard

SOURCE = (Path(__file__).resolve().parents[1] / "tools" / "clone_desktop" / "CloneDesktop.cs").read_text(
    encoding="utf-8"
)
DOWN, UP, RIGHT_DOWN, RIGHT_UP, MOVE = 0x0201, 0x0202, 0x0204, 0x0205, 0x0200


class Kept(Exception):
    pass


def _reset():
    while mouse_guard.active():
        mouse_guard.stop()
    mouse_guard.set_hooked(False)


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        _reset()
        self.addCleanup(_reset)
        mouse_guard.set_hooked(True)
        executor = SimpleNamespace(current_task=None, onetime_tasks=[])
        self.monitor = takeover.TakeoverMonitor(executor)
        self.monitor.in_clone = False
        self.monitor._listeners = [SimpleNamespace(suppress_event=self._keep)]

    @staticmethod
    def _keep():
        raise Kept()

    def kept(self, msg, flags=0) -> bool:
        data = SimpleNamespace(flags=flags, pt=SimpleNamespace(x=10, y=10))
        try:
            self.monitor.on_mouse(msg, data)
        except Kept:
            return True
        return False

    def test_a_button_pressed_before_the_tool_took_the_mouse_is_released(self):
        for down, up in ((DOWN, UP), (RIGHT_DOWN, RIGHT_UP)):
            with self.subTest(down=hex(down)):
                self.assertFalse(self.kept(down))
                mouse_guard.start((10, 10))
                self.assertTrue(self.kept(MOVE))
                self.assertFalse(self.kept(up), "Windows would think the button is held for ever")
                mouse_guard.stop()

    def test_a_press_kept_off_keeps_its_release_off_too(self):
        mouse_guard.start((10, 10))
        self.assertTrue(self.kept(DOWN))
        mouse_guard.stop()
        self.assertTrue(self.kept(UP))
        self.assertFalse(self.kept(DOWN))
        self.assertFalse(self.kept(UP))

    def test_a_kept_press_without_a_release_does_not_eat_the_next_one(self):
        mouse_guard.start((10, 10))
        self.assertTrue(self.kept(DOWN))
        mouse_guard.stop()
        self.assertFalse(self.kept(DOWN))
        self.assertFalse(self.kept(UP))

    def test_the_tools_own_press_is_not_the_players(self):
        self.assertFalse(self.kept(DOWN, takeover.LLMHF_INJECTED))
        mouse_guard.start((10, 10))
        self.assertTrue(self.kept(UP))


class ViewerSourceTest(unittest.TestCase):
    def _body(self, start: str, end: str) -> str:
        at = SOURCE.index(start)
        return SOURCE[at:SOURCE.index(end, at)]

    def test_the_mouse_is_let_go_only_without_focus_and_buttons(self):
        body = self._body("public static void LookAtCapture(Form form)", "static bool KeyHeld()")
        self.assertIn("ours || Pressed() ? IntPtr.Zero", body)
        self.assertIn("CaptureLooks", body)
        self.assertLess(body.index("ours || Pressed()"), body.index("CancelMode"))

    def test_buttons_are_looked_at_often_enough_to_see_each_release(self):
        # 2K 2026-12-23: looked at every 2 s, a few normal clicks read as one
        # press of 24 s.
        self.assertIn("FastLookMs = 50;", SOURCE)
        self.assertIn("Interval = InputWatch.FastLookMs", SOURCE)
        self.assertIn("LookAtButtons(front)", self._body("public static void Look(Form form)", "static bool hookFailed"))

    def test_the_hook_goes_on_again_after_the_picture_got_the_focus(self):
        # 2K 2026-12-23: Alt+F4 up to 1.6 s after a click into the picture
        # still went into the clone.
        body = self._body("public static void Look(Form form)", "static bool hookFailed")
        self.assertLess(body.index("focus != lastFocus"), body.index("SetWindowsHookEx("))
        self.assertLess(body.index("SetWindowsHookEx("), body.index("UnhookWindowsHookEx(old)"))

    def test_alt_f4_held_down_asks_once(self):
        # 2K 2026-12-23: held for 1.5 s it asked and cancelled 8 times.
        body = self._body("static IntPtr OnKey", "static class Program")
        self.assertLess(body.index("else if (held)"), body.index("viewer.Close()"))
        self.assertIn("if (!KeyHeld()) StopKeys();", self._body("public static void Look(Form form)", "InfoOf("))

    def test_the_question_stays_until_the_key_that_answered_it_is_up(self):
        # 2K 2026-12-23: the second Alt+F4 cancelled the question, F4's up went
        # into the clone and the main desktop read F4 as held (7 of 7).
        body = self._body("static string AskClose", "static bool IsElevated")
        self.assertLess(body.index("InputWatch.KeyDown()"), body.index("e.Cancel = true"))
        self.assertLess(body.index("box.FormClosing +="), body.index("box.ShowDialog(owner)"))
        self.assertIn("TotalSeconds > 3", body)

    def test_the_log_names_no_window_titles(self):
        body = self._body("static class InputWatch", "static class Program")
        self.assertNotIn("GetWindowText", body)

    def test_alt_f4_asks_and_never_reaches_the_game(self):
        body = self._body("static IntPtr OnKey", "static class Program")
        self.assertIn("viewer.Close()", body)
        self.assertIn("return (IntPtr)1", body)

    def test_the_hook_is_off_before_the_slow_sign_out(self):
        for start, end in (("form.FormClosing +=", "timer.Tick +="), ("end asked by the tool", "form.Close();")):
            with self.subTest(start=start):
                body = self._body(start, end)
                self.assertLess(body.index("stopInput()"), body.index("SignOutChild("))
        body = self._body("Action stopInput", "form.FormClosing +=")
        self.assertIn("inputTimer.Stop()", body)
        self.assertIn("InputWatch.StopKeys()", body)


if __name__ == "__main__":
    unittest.main()
