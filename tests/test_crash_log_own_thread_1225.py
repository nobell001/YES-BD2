"""YES-BD2 #183 (v0.6.5, 2026-12-25): the crash log itself closed the tool.

Windows named python312.dll +0x27e9a7 = inside ``_Py_DumpTracebackThreads``:
faulthandler was writing every thread's stack while those threads ran on.
"""

import ast
import subprocess
import sys
import unittest
from pathlib import Path

from src.tasks import run_alive

REPO = Path(__file__).resolve().parents[1]

# What a crash log looks like now, after 0x8001010e on close and a real crash.
OWN = (
    "Windows fatal exception: access violation\n\n"
    "Stack (most recent call first):\n"
    '  File "D:\\yes-bd2\\working\\src\\ui\\shell\\sidebar.py", line 263 in paintEvent\n'
    '  File "D:\\yes-bd2\\working\\ok\\__init__.py", line 484 in exec\n'
)
COM = (
    "Windows fatal exception: code 0x8001010e\n\n"
    "Stack (most recent call first):\n"
    '  File "D:\\yes-bd2\\working\\ok\\rotypes\\idldsl.py", line 93 in func\n'
)


class OwnThreadOnlyTest(unittest.TestCase):
    def test_no_enable_writes_the_other_threads(self):
        found = 0
        for path in [REPO / "main.py", *sorted((REPO / "src").rglob("*.py"))]:
            text = path.read_text(encoding="utf-8")
            if "faulthandler" not in text:
                continue
            for node in ast.walk(ast.parse(text)):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("enable", "register")
                    and getattr(node.func.value, "id", "") == "faulthandler"
                ):
                    found += 1
                    every = {word.arg: word.value for word in node.keywords}.get("all_threads")
                    # Python's own default is True.
                    self.assertIsInstance(every, ast.Constant, f"{path}:{node.lineno}")
                    self.assertIs(every.value, False, f"{path}:{node.lineno}")
        self.assertGreaterEqual(found, 1)

    def test_a_real_crash_still_says_where(self):
        code = (
            "import faulthandler, sys, threading, time\n"
            "threading.Thread(target=time.sleep, args=(30,), daemon=True).start()\n"
            "faulthandler.enable(file=sys.stderr, all_threads=False)\n"
            "def paint():\n"
            "    faulthandler._sigsegv()\n"
            "paint()\n"
        )
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60)
        self.assertNotEqual(0, done.returncode)
        text = done.stderr.decode("utf-8", "replace").replace("\r\n", "\n")
        self.assertNotIn("Thread 0x", text)
        cause = run_alive.crash_cause(text)
        self.assertIsNotNone(cause, text)
        self.assertIn("paint", cause["frames"][0])


class ReadTheNewLogTest(unittest.TestCase):
    def test_the_crashing_line_is_named(self):
        cause = run_alive.crash_cause(OWN)
        self.assertEqual("access violation", cause["kind"])
        self.assertEqual("sidebar.py:263 paintEvent", cause["frames"][0])

    def test_a_dump_never_borrows_the_next_ones_lines(self):
        # A thread Python does not know leaves no lines of its own.
        text = "Windows fatal exception: access violation\n\n" + COM
        self.assertEqual({"kind": "access violation", "frames": []}, run_alive.crash_cause(text))

    def test_com_codes_are_not_a_crash(self):
        self.assertIsNone(run_alive.crash_cause(COM))
        self.assertIsNone(run_alive.crash_cause(COM.replace("0x8001010e", "0x800401f0")))


if __name__ == "__main__":
    unittest.main()
