"""「第一次设置」 closed at once with nothing said (YES-BD2 PR #120, KADGang).

Windows PowerShell 5.1's Add-Type takes the C# compiler's warnings for errors.
A folder that is gone in the LIB variable (left by an old Visual Studio or
Windows SDK) is one (CS1668), and setup.ps1 stopped there, before its own
try/catch: no setup.log line, no 「按 Enter 關閉」.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SETUP = Path(__file__).resolve().parents[1] / "tools" / "clone_desktop" / "setup.ps1"


def _add_type_block() -> str:
    """setup.ps1's own lines, from the try around Add-Type to its catch."""
    text = SETUP.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    start = text.index("try {\n    Add-Type ")
    return text[start : text.index("function Test-ChildSessions", start)]


class AddTypeBlockTest(unittest.TestCase):
    def test_warnings_do_not_stop_it(self):
        self.assertIn("Add-Type -IgnoreWarnings ", _add_type_block())

    def test_a_real_error_is_said_and_the_window_waits(self):
        caught = _add_type_block().split("} catch {", 1)[1]
        self.assertIn("Say ('出錯：'", caught)
        self.assertLess(caught.index("Say ("), caught.index("Read-Host"))
        self.assertIn("exit 1", caught)

    def test_it_is_the_only_add_type(self):
        text = SETUP.read_text(encoding="utf-8-sig")
        lines = [line.strip() for line in text.splitlines()]
        self.assertEqual(1, sum(line.startswith("Add-Type") for line in lines))


@unittest.skipIf(shutil.which("powershell") is None, "Windows PowerShell 5.1 is not here")
class AddTypeRunTest(unittest.TestCase):
    """The block run by Windows PowerShell with LIB naming a folder that is gone."""

    def _run(self, block: str) -> subprocess.CompletedProcess:
        temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, temp, True)
        script = "\n".join(
            [
                "$ErrorActionPreference = 'Stop'",
                "$NoPause = $true",
                "$AdminPart = $false",
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8",
                "function Say([string]$text) { Write-Output ('SAID=' + $text) }",
                block,
                "'READY=' + [bool]('Bd2Auto.ChildSessions' -as [type])",
            ]
        )
        path = temp / "run.ps1"
        path.write_text(script, encoding="utf-8-sig")
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env={**os.environ, "LIB": str(temp / "gone")},
        )

    def test_a_gone_lib_folder_does_not_stop_it(self):
        result = self._run(_add_type_block())
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("READY=True", result.stdout)

    def test_it_did_before_the_fix(self):
        result = self._run(_add_type_block().replace(" -IgnoreWarnings", ""))
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("SAID=出錯：", result.stdout)

    def test_a_real_error_ends_with_the_reason(self):
        result = self._run(_add_type_block().replace("out uint sessionId", "out nothing sessionId"))
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("SAID=出錯：", result.stdout)
        self.assertNotIn("READY=", result.stdout)


if __name__ == "__main__":
    unittest.main()
