"""还原桌面分身 puts back 「仅允许 Windows Hello 登录」 (YES-BD2 #161, Leo 2026-12-21).

「帮我关掉」 turned the setting off, but setup.ps1 -Undo only restored what the
first setup changed, so the player's Hello-only sign-in stayed off for good.
The tool now keeps the value found before the turn-off in hello-only-before.txt
and -Undo writes it back while the setting is still off.
"""

import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from src.utils import clone_desktop

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "tools" / "clone_desktop" / "setup.ps1"


class _Folder:
    """DATA_DIR and HELLO_BEFORE in a temp folder for one test."""

    def __init__(self, case: unittest.TestCase):
        temp = tempfile.TemporaryDirectory()
        case.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "clone-desktop"
        self.file = self.data / "hello-only-before.txt"
        for patcher in (
            mock.patch.object(clone_desktop, "DATA_DIR", self.data),
            mock.patch.object(clone_desktop, "HELLO_BEFORE", self.file),
        ):
            patcher.start()
            case.addCleanup(patcher.stop)


class RememberHelloBeforeTest(unittest.TestCase):
    def _remember(self, value):
        with mock.patch.object(clone_desktop, "_read_hklm", return_value=value):
            clone_desktop.remember_hello_before()

    def test_keeps_the_value_that_was_on(self):
        folder = _Folder(self)
        self._remember(2)
        self.assertEqual("2", folder.file.read_text(encoding="utf-8"))

    def test_nothing_kept_when_the_setting_was_off_or_missing(self):
        folder = _Folder(self)
        for value in (0, None, "2"):
            with self.subTest(value=value):
                self._remember(value)
                self.assertFalse(folder.file.exists())

    def test_first_value_is_never_overwritten(self):
        # 帮我关掉 → Windows confirmation 否 → press again: the file must still
        # hold the original value, not whatever reads now.
        folder = _Folder(self)
        self._remember(2)
        self._remember(1)
        self.assertEqual("2", folder.file.read_text(encoding="utf-8"))

    def test_write_failure_does_not_raise(self):
        _Folder(self)
        with mock.patch.object(Path, "write_text", side_effect=PermissionError("denied")):
            self._remember(2)

    def test_file_name_matches_setup_ps1(self):
        self.assertEqual("hello-only-before.txt", clone_desktop.HELLO_BEFORE.name)
        self.assertIn(
            "$helloBeforeFile = Join-Path $DataDir 'hello-only-before.txt'",
            SETUP.read_text(encoding="utf-8-sig"),
        )

    def test_not_the_setup_state_file(self):
        # SETUP_STATE existing means 「设定过」 (viewer_removed); 帮我关掉 can come
        # before the first setup, so the value must not go there.
        self.assertNotEqual(clone_desktop.SETUP_STATE, clone_desktop.HELLO_BEFORE)


class TurnOffKeepsValueFirstTest(unittest.TestCase):
    def test_value_kept_before_the_registry_write(self):
        folder = _Folder(self)
        registry = {"value": 2}
        seen_at_write = []

        class _Key:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def set_value(_key, name, _reserved, _kind, value):
            seen_at_write.append(folder.file.exists())
            registry["value"] = value

        fake = types.SimpleNamespace(
            HKEY_LOCAL_MACHINE="HKLM",
            KEY_SET_VALUE=2,
            REG_DWORD=4,
            CreateKeyEx=lambda *_a: _Key(),
            SetValueEx=set_value,
        )
        with (
            mock.patch.dict(sys.modules, {"winreg": fake}),
            mock.patch.object(clone_desktop, "is_admin", return_value=True),
            mock.patch.object(
                clone_desktop, "_read_hklm", side_effect=lambda *_a: registry["value"]
            ),
            mock.patch.object(clone_desktop, "microsoft_account", return_value=True),
        ):
            self.assertTrue(clone_desktop.turn_off_hello_only())
        self.assertEqual([True], seen_at_write)
        self.assertEqual(0, registry["value"])
        self.assertEqual("2", folder.file.read_text(encoding="utf-8"))


def _function(text: str, name: str) -> str:
    match = re.search(r"^function " + re.escape(name) + r"\b[^\n]*\{$.*?^\}$", text, re.S | re.M)
    assert match, name
    return match.group(0)


class SetupUndoSourceTest(unittest.TestCase):
    def test_undo_admin_part_restores_hello(self):
        text = SETUP.read_text(encoding="utf-8-sig")
        admin = _function(text, "Invoke-AdminPart")
        undo = admin[admin.index("if ($Undo) {") : admin.index("return", admin.index("if ($Undo) {"))]
        self.assertIn("Restore-HelloOnly", undo)


def _powershell() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipIf(_powershell() is None, "PowerShell is not installed")
class RestoreHelloOnlyRunTest(unittest.TestCase):
    """Runs setup.ps1's Restore-HelloOnly with the registry cmdlets faked."""

    def _run(self, before_text, now):
        temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, temp, True)
        before_file = temp / "hello-only-before.txt"
        if before_text is not None:
            before_file.write_text(before_text, encoding="utf-8")
        text = SETUP.read_text(encoding="utf-8-sig")
        now_ps = "$null" if now is None else str(now)
        script = "\n".join(
            [
                "$ErrorActionPreference = 'Stop'",
                f"$logFile = '{temp / 'setup.log'}'",
                # Never the real key, even if the fakes below were not used.
                "$helloKey = 'HKCU:\\Software\\bd2-auto-test-never-exists'",
                f"$helloBeforeFile = '{before_file}'",
                f"$script:now = {now_ps}",
                "$script:writes = @()",
                "function Get-ItemProperty {",
                "    if ($null -eq $script:now) { return $null }",
                "    [pscustomobject]@{ DevicePasswordLessBuildVersion = $script:now }",
                "}",
                "function Set-ItemProperty {",
                "    param($Path, $Name, $Value, $Type)",
                "    $script:now = $Value",
                "    $script:writes += \"$Name=$Value/$Type\"",
                "}",
                _function(text, "Say"),
                _function(text, "Restore-HelloOnly"),
                "Restore-HelloOnly | Out-Null",
                "'NOW=' + $script:now",
                "'WRITES=' + ($script:writes -join ';')",
                "'FILE=' + (Test-Path -LiteralPath $helloBeforeFile)",
            ]
        )
        path = temp / "run.ps1"
        path.write_text(script, encoding="utf-8-sig")
        result = subprocess.run(
            [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        lines = dict(
            line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
        )
        return lines["NOW"], lines["WRITES"], lines["FILE"]

    def test_puts_back_while_still_off(self):
        self.assertEqual(
            ("2", "DevicePasswordLessBuildVersion=2/DWord", "False"), self._run("2", 0)
        )

    def test_leaves_a_setting_changed_since(self):
        # Turned on again by the player, or the turn-off was declined.
        self.assertEqual(("2", "", "False"), self._run("2", 2))

    def test_leaves_a_missing_setting(self):
        self.assertEqual(("", "", "False"), self._run("2", None))

    def test_unreadable_file_changes_nothing(self):
        self.assertEqual(("0", "", "False"), self._run("abc", 0))

    def test_empty_file_changes_nothing(self):
        self.assertEqual(("0", "", "False"), self._run("", 0))

    def test_no_file_no_change(self):
        self.assertEqual(("0", "", "False"), self._run(None, 0))


if __name__ == "__main__":
    unittest.main()
