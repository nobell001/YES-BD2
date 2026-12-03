"""桌面分身 「输啥都是直接进去然后就报错了」 (player 2026-12-03, via Leo).

The sign-in box took any password: the clone window opened, Remote Desktop
tried it and only then failed, so a wrong password looked like 「进去了」.
A Microsoft account's check (#653) already knew the password was wrong
(1326) but still connected.  Now Windows checks the password right after the
box: wrong → the box asks again (a few tries only), no password on the
account → say so, other account problems → say why, all without opening the
clone.  The viewer's words follow the tool's language (简中 / 繁中).

The viewer is C# built on the player's PC, so these tests read its source;
the real run is checked on Windows.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.ui.traditional import to_simplified
from src.utils import clone_desktop

REPO = Path(__file__).resolve().parents[1]
SOURCE = (REPO / "tools" / "clone_desktop" / "CloneDesktop.cs").read_text(encoding="utf-8")


def _method(name: str) -> str:
    start = SOURCE.index(f" {name}(")
    depth, i = 0, SOURCE.index("{", start)
    for j in range(i, len(SOURCE)):
        depth += {"{": 1, "}": -1}.get(SOURCE[j], 0)
        if depth == 0:
            return SOURCE[i : j + 1]
    raise AssertionError(name)


def _mainland_words() -> list[tuple[str, str]]:
    table = SOURCE[SOURCE.index("MainlandWords =") : SOURCE.index("};", SOURCE.index("MainlandWords ="))]
    import re

    return re.findall(r'\{ "([^"]+)", "([^"]+)" \}', table)


def _say(text: str) -> str:
    """CloneDesktop.cs Say(): Taiwan words first, then the characters
    (LCMapStringEx there, OpenCC t2s here)."""
    for taiwan, mainland in _mainland_words():
        text = text.replace(taiwan, mainland)
    return to_simplified(text)


class CheckedBeforeTheCloneOpensTest(unittest.TestCase):
    def setUp(self):
        self.run_body = _method("Run")

    def test_password_is_checked_before_the_window_and_the_sign_in(self):
        self.assertLess(self.run_body.index("CheckBeforeSignIn(target, password)"), self.run_body.index("new Form"))
        self.assertLess(self.run_body.index("StopsBeforeSignIn(account, preCheck)"), self.run_body.index("new Form"))
        # Before the fix the first sign-in came with no check at all for a
        # local account, and a Microsoft account's 1326 still connected.
        self.assertNotIn("if (first == 1326)", SOURCE)

    def test_wrong_password_asks_again_in_the_box(self):
        loop = self.run_body[self.run_body.index("for (int tries = 1; ; tries++)") :]
        loop = loop[: loop.index("string typed = account;")]
        self.assertIn("if (preCheck != 1326) break;", loop)
        self.assertIn("authError = 1326;", loop)
        self.assertIn("PromptCredentials(IntPtr.Zero, ref account, out password, out saveAfterLogin, authError, note)", loop)
        # A few tries only, so wrong passwords never lock the account.
        self.assertIn("if (tries >= MaxPasswordTries) break;", loop)
        self.assertIn("const int MaxPasswordTries = 3;", SOURCE)
        self.assertIn("CredUIPromptForWindowsCredentials(ref info, authError,", _method("PromptCredentials"))

    def test_account_without_password_is_named(self):
        loop = self.run_body[self.run_body.index("for (int tries = 1; ; tries++)") :]
        # asked once, only after Windows refused the typed password
        self.assertIn("if (tries == 1 && HasNoPassword(target)) { noPassword = true; break; }", loop)
        body = _method("HasNoPassword")
        self.assertIn('CheckSignIn(account, "")', body)
        self.assertIn("return code == 0 || code == 1327;", body)
        # this PC's own accounts only: never a Microsoft or company account
        self.assertIn('if (!account.StartsWith(Environment.MachineName + "\\\\", StringComparison.OrdinalIgnoreCase)) return false;', body)
        self.assertIn("Tell(noPassword ? NoPasswordText", self.run_body)

    def test_account_problems_stop_before_the_clone(self):
        body = _method("StopsBeforeSignIn")
        for code in (1326, 1330, 1907, 1331, 1793, 1909):
            self.assertIn(f"case {code}:", body)
        # Company/school server or policy answers, and 1327 for a typed
        # password, may still sign in through Remote Desktop: as before.
        for code in (1311, 1385, 1786, 1327):
            self.assertNotIn(f"case {code}:", body)
        # A Microsoft account's 1326 comes from the runas-style check: after
        # the last try the clone still tries it (#653), never blocked.
        self.assertIn("case 1326: return !IsMicrosoftAccount(account);", body)
        stop = self.run_body[self.run_body.index("if (noPassword || StopsBeforeSignIn(account, preCheck))") :]
        stop = stop[: stop.index("return 1;")]
        self.assertIn('WriteLaunchResult("failed 沒有登入分身")', stop)

    def test_saved_password_that_stopped_working_is_asked_again(self):
        saved = self.run_body[self.run_body.index("if (ReadSaved(") : self.run_body.index("if (password == null)")]
        self.assertIn("CheckBeforeSignIn(NormalizeAccount(account), savedPassword)", saved)
        # a saved Microsoft account password is still tried by the clone (#653)
        self.assertIn("if (preCheck == 1326 && !IsMicrosoftAccount(NormalizeAccount(account)))", saved)
        self.assertIn("ForgetSaved();", saved)
        self.assertIn("savedRefused = true;", saved)

    def test_microsoft_check_is_not_done_twice_before_the_sign_in(self):
        self.assertEqual(1, SOURCE.count("CheckBeforeSignIn(target, password)"))
        start = SOURCE.index("timer.Start();")
        self.assertNotIn("RefreshMicrosoftPassword(", SOURCE[start : SOURCE.index("connect();", start)])


class SignInBoxTextTest(unittest.TestCase):
    def test_box_says_which_password(self):
        body = _method("PasswordHint")
        self.assertIn("微軟帳號的密碼", body)
        self.assertIn("不是開機用的 PIN", body)
        self.assertIn("電腦沒設密碼的話", body)
        self.assertIn("PasswordHint(account)", _method("PromptCredentials"))


class ViewerLanguageTest(unittest.TestCase):
    """简中 players got 繁中 errors (player 2026-12-03)."""

    def test_every_message_box_goes_through_say(self):
        import re

        for line in SOURCE.splitlines():
            if "MessageBox.Show(" in line and "static void Tell" not in line:
                self.assertRegex(line, r"MessageBox\.Show\((Say\(|$)", line)
        self.assertIn("MessageBox.Show(Say(text), Title", _method("Tell"))
        for line in SOURCE.splitlines():
            if "ShowBalloonTip(" in line:
                self.assertIn("Say(", line)
            if re.search(r'menu\.Items\.Add\("', line):
                self.fail(line)
        self.assertIn("Text = Say(label)", _method("AskClose"))

    def test_windows_settings_names_read_as_simplified_windows(self):
        self.assertEqual("请到「设置 > 账户 > 登录选项 > 密码」设一组密码", _say("請到「設定 > 帳戶 > 登入選項 > 密碼」設一組密碼"))
        self.assertIn("「更改密码」", _say("請按 Ctrl+Alt+Del，選「變更密碼」換一組新密碼"))
        self.assertIn("「远程桌面服务」", _say("Windows 的「遠端桌面服務」被停用了"))
        self.assertIn("账号或密码不对", _say("登入桌面分身失敗：帳號或密碼不對。"))

    def test_language_comes_from_the_tool(self):
        body = _method("Simplified")
        self.assertIn("languagePath", body)
        self.assertIn("CurrentUICulture", body)  # no file: Windows' own language
        self.assertIn('"zh-CN"', body)
        self.assertIn('Path.Combine(dataDir, "language.txt")', SOURCE)
        self.assertEqual("language.txt", clone_desktop.VIEWER_LANGUAGE.name)

    def test_tool_writes_its_language_for_the_viewer(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            with mock.patch.object(clone_desktop, "DATA_DIR", data), mock.patch.object(
                clone_desktop, "VIEWER_LANGUAGE", data / "language.txt"
            ):
                for name in ("zh_CN", "zh_TW"):
                    with mock.patch("src.ui.quest_theme._app_locale_name", return_value=name):
                        clone_desktop.write_viewer_language()
                    self.assertEqual(name, (data / "language.txt").read_text(encoding="utf-8"))
                with mock.patch("src.ui.quest_theme._app_locale_name", return_value=""):
                    clone_desktop.write_viewer_language()
                self.assertFalse(os.path.exists(data / "language.txt"))

    def test_open_viewer_writes_it_and_passes_no_new_argument(self):
        body = Path(clone_desktop.__file__).read_text(encoding="utf-8")
        start = body.index("def open_viewer(")
        flow = body[start : body.index("\ndef ", start + 1)]
        self.assertIn("write_viewer_language()", flow)
        # An older viewer that was not rebuilt stops on an unknown argument.
        self.assertNotIn('"-lang"', flow)


if __name__ == "__main__":
    unittest.main()
