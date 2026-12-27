"""设置「桌面分身画面更顺」 (Leo 2026-12-24 「桌面分身fps能提升嗎」): off unless
turned on; then the 桌面分身 window shares the clone's picture memory
(EnableFrameBufferRedirection) from its next connect."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.utils import clone_desktop, clone_smooth

REPO = Path(__file__).resolve().parents[1]
VIEWER_SOURCE = REPO / "tools" / "clone_desktop" / "CloneDesktop.cs"


class SettingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.settings = root / "configs" / "clone_smooth.json"
        self.flag = root / "clone-desktop" / clone_smooth.VIEWER_FLAG_NAME
        for patch in (
            mock.patch.object(clone_smooth, "SETTINGS_FILE", self.settings),
            mock.patch.object(clone_smooth, "viewer_flag", lambda: self.flag),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_off_unless_turned_on(self):
        self.assertFalse(clone_smooth.enabled())
        clone_smooth.sync_viewer()
        self.assertFalse(self.flag.exists())

    def test_turning_on_and_off_tells_the_viewer(self):
        clone_smooth.set_enabled(True)
        self.assertTrue(clone_smooth.enabled())
        self.assertTrue(self.flag.exists())
        clone_smooth.set_enabled(False)
        self.assertFalse(clone_smooth.enabled())
        self.assertFalse(self.flag.exists())

    def test_broken_file_reads_as_off(self):
        self.settings.parent.mkdir(parents=True)
        for text in ("{not json", "[]", '"on"'):
            self.settings.write_text(text, encoding="utf-8")
            self.assertFalse(clone_smooth.enabled(), text)

    def test_opening_the_clone_passes_the_setting_first(self):
        # The viewer reads the flag when it connects, so it has to be there
        # before the viewer starts.
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text('{"smooth_view": true}', encoding="utf-8")
        seen = []

        def start(*_args, **_kwargs):
            seen.append(self.flag.exists())

        with (
            mock.patch.object(clone_desktop, "update_viewer"),
            mock.patch.object(clone_desktop, "write_viewer_language"),
            mock.patch.object(clone_desktop, "write_startup_list"),
            mock.patch.object(clone_desktop, "pause_startup_programs", return_value=[]),
            mock.patch.object(clone_desktop, "unpaused_in_real_registry", return_value=[]),
            mock.patch.object(clone_desktop, "viewer_running", return_value=True),
            mock.patch.object(clone_desktop, "saved_sign_in", return_value=True),
            mock.patch.object(clone_desktop, "is_admin", return_value=True),
            mock.patch.object(clone_desktop.subprocess, "Popen", side_effect=start),
            mock.patch("src.utils.tray_mode.sync_viewer"),
            mock.patch.object(clone_desktop, "LAUNCH_RESULT", self.flag.with_name("a")),
            mock.patch.object(clone_desktop, "END_REQUEST", self.flag.with_name("b")),
        ):
            self.assertTrue(clone_desktop.open_viewer(launch_tool=False))
        self.assertEqual(seen, [True])


class ViewerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = VIEWER_SOURCE.read_text(encoding="utf-8")
        cls.connect = cls.source.split("Action connect = delegate", 1)[1].split("};", 1)[0]

    def test_same_flag_name_as_the_tool(self):
        name = re.search(r'smoothPath = Path\.Combine\(dataDir, "([^"]+)"\)', self.source)
        self.assertEqual(name.group(1), clone_smooth.VIEWER_FLAG_NAME)

    def test_asked_before_connecting_and_only_with_the_setting(self):
        ask = self.connect.index('put_Property("EnableFrameBufferRedirection"')
        self.assertLess(self.connect.index("File.Exists(smoothPath)"), ask)
        self.assertLess(self.connect.index("if (smooth || smoothAsked)"), ask)
        self.assertLess(ask, self.connect.index("ocx.Connect()"))

    def test_a_refusal_does_not_stop_the_connect(self):
        after = self.connect.split('put_Property("EnableFrameBufferRedirection"', 1)[1]
        self.assertLess(after.index("catch (Exception ex)"), after.index("ocx.Connect()"))


if __name__ == "__main__":
    unittest.main()
