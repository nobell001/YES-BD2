"""桌面分身 「出现身份验证错误。无法连接到本地安全机构」 (player 2026-11-13).

Remote Desktop showed its own box over the clone, one vague text for several
causes (expired password, a company or school account that cannot reach its
server, a bare e-mail without 「MicrosoftAccount\\」 ...).  The viewer now
closes that box, asks Windows itself why the account was refused and tells
the player in plain words.  The viewer is C# built on the player's PC, so
these tests read its source; the real run is checked on Windows.
"""

import unittest
from pathlib import Path

from src.ui.shell import clone_guide_page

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


class SignInProblemTextTest(unittest.TestCase):
    def test_each_windows_answer_has_player_words(self):
        body = _method("SignInProblem")
        # expired, must change, no password, disabled, account expired,
        # locked, no company server, policy
        for code in (1330, 1907, 1327, 1331, 1793, 1909, 1311, 1385):
            self.assertRegex(body, rf"case {code}:", code)

    def test_wrong_password_keeps_the_usual_text(self):
        self.assertRegex(_method("SignInProblem"), r"case 1326: return null;")

    def test_never_asks_for_logs_or_antivirus(self):
        body = _method("SignInProblem")
        self.assertNotIn("viewer.log", body)
        self.assertNotIn("防毒", body)


class FailureFlowTest(unittest.TestCase):
    def test_windows_is_asked_again_after_the_clone_refused(self):
        # Before the clone opens (CheckBeforeSignIn, player 2026-12-03) and
        # again after a refused sign-in, for the reason.
        flow = SOURCE[SOURCE.index("first logon failed, not retrying") :]
        self.assertIn("int check = CheckSignIn(account, password);", flow)

    def test_saved_password_forgotten_only_when_windows_rejects_it(self):
        self.assertIn("if (fromSaved && check != 0 && problem == null) ForgetSaved();", SOURCE)
        self.assertNotIn("if (fromSaved) ForgetSaved();", SOURCE)

    def test_remote_desktop_box_is_closed_and_logged(self):
        body = _method("CloseRdpDialogs")
        self.assertIn('"#32770"', body)
        self.assertIn("caption.ToString() == Title", body)  # never the clone's own message
        self.assertIn("closed Remote Desktop box", body)
        self.assertIn("CloseRdpDialogs(form.Handle", SOURCE)

    def test_windows_password_box_over_the_clone_is_cancelled(self):
        body = _method("CloseRdpDialogs")
        # Elevated, the box has no owner: found by class, process, session,
        # only while signing in and only if it is new (live 2026-11-13).
        self.assertIn("!CredentialBoxesBefore.Contains(window)", body)
        self.assertIn('"Credential Dialog Xaml Host"', _method("IsCredentialBox"))
        self.assertIn("SessionId", _method("IsCredentialBox"))
        self.assertIn("!everConnected && last == 2", SOURCE)

    def test_typed_account_is_normalized(self):
        body = _method("NormalizeAccount")
        self.assertIn('"MicrosoftAccount\\\\" + account', body)
        self.assertIn("account = NormalizeAccount(account);", SOURCE)


class GuidePageTest(unittest.TestCase):
    def test_question_for_this_box(self):
        questions = [q for q, _steps, _f in clone_guide_page.QUESTIONS]
        self.assertIn("提示「身份验证错误」「无法连接到本地安全机构」", questions)


class MicrosoftAccountPasswordTest(unittest.TestCase):
    """Player 2026-11-30: Windows' 「你的凭据不工作」「登录没有成功」 box for
    MicrosoftAccount\\<e-mail> with the right password.  A Microsoft account
    that only signs in with a PIN has no password Windows can check; the
    clone now does Microsoft's runas fix itself once and signs in again."""

    def test_check_is_the_runas_sign_in(self):
        body = _method("RefreshMicrosoftPassword")
        # interactive (2) like runas, with runas' 「MicrosoftAccount」 domain first
        self.assertIn('LogonUser(user, "MicrosoftAccount", password, 2, 0, out token)', body)
        # a wrong password is tried once only, so it never locks the account
        self.assertIn("if (code == 1326) return code;", body)

    def test_only_microsoft_accounts_and_only_once(self):
        flow = SOURCE[SOURCE.index("first logon failed, not retrying") :]
        self.assertIn("if (!microsoftRetried && IsMicrosoftAccount(account))", flow)
        retry = flow[flow.index("if (!microsoftRetried") : flow.index("int check = CheckSignIn")]
        self.assertIn("microsoftRetried = true;", retry)
        self.assertIn("connect();", retry)
        # the box text of the first try must not end up in the second try's message
        self.assertIn("rdpBoxText = null;", retry)

    def test_retry_comes_after_connect_failures(self):
        flow = SOURCE[SOURCE.index("first logon failed, not retrying") :]
        self.assertLess(flow.index("IsConnectFailure(reason)"), flow.index("RefreshMicrosoftPassword("))

    def test_right_password_is_kept_and_explained(self):
        flow = SOURCE[SOURCE.index("first logon failed, not retrying") :]
        self.assertIn("if (microsoftCheck == 0 && problem == null)", flow)
        # a password Windows confirmed is never forgotten: problem is set
        self.assertLess(
            flow.index("if (microsoftCheck == 0 && problem == null)"),
            flow.index("if (fromSaved && check != 0 && problem == null) ForgetSaved();"),
        )
        self.assertIn("if (microsoftCheck == 1326) check = 1326;", flow)

    def test_microsoft_account_detection(self):
        self.assertIn('StartsWith("MicrosoftAccount\\\\", StringComparison.OrdinalIgnoreCase)', _method("IsMicrosoftAccount"))

    def test_checked_before_the_first_sign_in(self):
        # Leo 2026-11-30 「不能直接修好？」: the player should never see the
        # box.  Since 2026-12-03 the check runs right after the sign-in box,
        # before the clone window opens (CheckBeforeSignIn).
        self.assertIn("IsMicrosoftAccount(account) ? RefreshMicrosoftPassword(account, password)", _method("CheckBeforeSignIn"))
        run = _method("Run")
        self.assertLess(run.index("CheckBeforeSignIn("), run.index("new Form"))
        # the runas retry after a refusal only when the check accepted it
        self.assertIn("bool microsoftRetried = !(IsMicrosoftAccount(account) && preCheck == 0);", run)

    def test_guide_page_has_the_runas_steps(self):
        found = {q: steps for q, steps, _f in clone_guide_page.QUESTIONS}
        steps = found["提示「你的凭据不工作」「登录没有成功」（微软帐户）"]
        self.assertTrue(any("runas /u:MicrosoftAccount\\" in step for step in steps))
        self.assertTrue(any("不是 PIN" in step for step in steps))


if __name__ == "__main__":
    unittest.main()
