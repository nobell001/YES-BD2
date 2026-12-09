"""桌面分身「跑了沒反應」(Leo 4K 2026-12-08, v0.5.33, installed tool).

Two presses: the clone signed in, the viewer logged 「launch: run level
highest ... started」, and no pythonw ever showed in the clone (no log, no
crash file, no UAC).  The same installed pythonw sent into the same clone the
same way but without Administrator ran at once (probe A/B, session 3).  The
viewer said 「started」 as soon as Task Scheduler took the task and deleted the
task right away, so nothing checked that the tool was really there.

CloneDesktop.cs is built on the player's PC; its side is checked as text.
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SOURCE = (REPO / "tools" / "clone_desktop" / "CloneDesktop.cs").read_text(encoding="utf-8")


def _body(signature: str) -> str:
    start = SOURCE.index(signature)
    end = SOURCE.index("\n    }\n", start)
    return SOURCE[start:end]


class LaunchChecksTheToolTest(unittest.TestCase):
    def test_started_only_after_the_tool_showed(self):
        launch = _body("static string LaunchInClone(")
        # Every 「started」 comes right after a start that saw the tool.
        for line_number, line in enumerate(launch.splitlines()):
            if 'return "started"' in line:
                previous = launch.splitlines()[line_number - 1]
                self.assertIn("StartInSession(", previous)
        self.assertIn('return "failed 分身裡的工具沒有起來"', launch)

    def test_task_kept_until_the_tool_showed(self):
        start = _body("static bool StartInSession(")
        self.assertLess(start.index("ToolAppeared("), start.index("DeleteTask("))
        self.assertLess(start.index("RunEx("), start.index("ToolAppeared("))
        # Nothing showed: the task's own state and result go to viewer.log.
        self.assertIn("LastTaskResult", start)

    def test_ways_tried_in_order(self):
        launch = _body("static string LaunchInClone(")
        first = launch.index("StartInSession(type, exe, arguments, directory, id, elevated, name)")
        through_cmd = launch.index('"cmd.exe"')
        limited = launch.index("StartInSession(type, exe, arguments, directory, id, false, name)")
        self.assertLess(first, through_cmd)
        self.assertLess(through_cmd, limited)
        # The other ways only for an elevated viewer (a limited one already
        # started it the way that works).
        self.assertLess(launch.index("if (elevated)"), through_cmd)

    def test_only_a_new_process_in_the_clone_counts(self):
        appeared = _body("static bool ToolAppeared(")
        self.assertIn("process.SessionId != (int)id", appeared)
        self.assertIn("process.StartTime < since", appeared)

    def test_run_level_still_logged(self):
        self.assertIn('Log("launch: run level "', SOURCE)

    def test_player_told_why(self):
        from src.ui.shell.clone_flow import launch_failure_text

        text = launch_failure_text("failed 分身裡的工具沒有起來")
        self.assertIn("分身裡的工具沒有起來", text)


if __name__ == "__main__":
    unittest.main()
