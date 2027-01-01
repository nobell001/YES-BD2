"""Nothing that ships with the tool is found by listing a folder (YES-BD2
#157/#158, v0.5.59 12-19; Leo 「下次注意一點 不要再犯這種錯誤」).

An update adds and changes files on a player's PC but never removes one a
newer version stopped shipping.  第十一赛季 shipped nine 塔洛斯 stages and
dropped 第十赛季's 塔洛斯-关卡10~16; the folders stayed on players' PCs, the
tool listed them, counted 16 stages and skipped 塔洛斯 every run.

So shipped data is named (a tuple in code, a manifest such as talos'
source.json), and every folder listing in src/ is on the list below with why
it is safe: it lists the player's own files (logs, reports, pictures the
tool wrote, shortcuts), never the tool's shipped ones.  A new listing fails
this test until it is added here with its reason; one that went away fails
too, so the list stays true.
"""

import ast
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LISTING_CALLS = {"iterdir", "glob", "rglob", "iglob", "scandir", "listdir", "walk"}

# file::function → why the folder it lists can't hold a file an update left.
ALLOWED = {
    # Lists the launcher's git copy (git takes removed files out of it), to
    # compare with and repair working/; nothing is loaded from the list.
    "src/compat/file_repair.py::shipped_files": "the launcher's own git copy",
    "src/compat/launcher_shortcut.py::extra_launcher_shortcuts": "the player's desktop shortcuts",
    "src/compat/launcher_shortcut.py::shortcuts_signature": "the player's shortcut folders",
    "src/compat/launcher_swap.py::clean_leftovers": "removes the launcher's own .old/.new copies",
    # Not our data: every tbbbind*.dll there has to go, a left-over one too.
    "src/compat/ocr_arm_pc.py::set_layout_files_aside": "OpenVINO's own DLL folder, only on an ARM PC",
    "src/tasks/fiend_hunt/saves.py::list_saves": "the player's own saved fights",
    "src/tasks/fiend_hunt/screen.py::_keep_newest": "prunes pictures the tool wrote",
    "src/tasks/problem_report.py::_prune": "problem reports the tool wrote",
    "src/tasks/problem_report.py::_trim_to_size": "problem reports the tool wrote",
    "src/tasks/problem_report.py::_drop_empty_days": "problem reports the tool wrote",
    "src/tasks/problem_report.py::records": "problem reports the tool wrote",
    "src/tasks/run_alive.py::_run_lines": "the tool's logs",
    "src/tasks/run_alive.py::crash_log": "the tool's crash logs",
    "src/tasks/run_report.py::_prune_old_days": "run pictures the tool wrote",
    "src/tasks/run_report.py::_trim_pictures": "run pictures the tool wrote",
    "src/ui/shell/report_page.py::today_pictures": "run pictures the tool wrote",
    "src/utils/clone_desktop.py::startup_programs": "the player's Windows startup folder",
    "src/utils/clone_desktop.py::_startup_entries": "the player's Windows startup folder",
    "src/utils/disk_cleanup.py::_files": "cleans files the tool wrote",
    "src/utils/report_github.py::recent_logs": "the tool's logs",
    # Shipped data, counted from its manifest first: the folders only when
    # source.json has no stage count (#870, this issue).
    "src/tasks/talos/stages.py::stage_count": "talos source.json decides; folders only without it",
}


def listings() -> set[str]:
    found = set()
    for path in sorted((ROOT / "src").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(ROOT).as_posix()

        def visit(node, name):
            for child in ast.iter_child_nodes(node):
                inner = name
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    inner = f"{name}.{child.name}" if name else child.name
                if (
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Attribute)
                    and child.func.attr in LISTING_CALLS
                ):
                    found.add(f"{rel}::{inner or '<module>'}")
                visit(child, inner)

        visit(tree, "")
    return found


class FolderListingTest(unittest.TestCase):
    def test_every_listing_is_known_safe(self):
        unknown = sorted(listings() - set(ALLOWED))
        self.assertEqual(
            [],
            unknown,
            "New folder listing: shipped files must be named, not listed (an update "
            "leaves removed files on players' PCs). If it lists only the player's own "
            "files, add it to ALLOWED with why.",
        )

    def test_the_list_has_no_stale_entries(self):
        self.assertEqual([], sorted(set(ALLOWED) - listings()))


class RobotPicturesTest(unittest.TestCase):
    def test_the_named_pictures_are_the_folder(self):
        from src.tasks.fiend_hunt import vision

        shipped = sorted(path.name for path in (vision.DATA / "robot").glob("*.png"))
        self.assertEqual(shipped, sorted(vision.ROBOT_FILES))

    def test_a_picture_left_by_an_update_is_not_loaded(self):
        import cv2
        import numpy as np

        from src.tasks.fiend_hunt import vision

        with tempfile.TemporaryDirectory() as folder:
            robot = Path(folder) / "robot"
            robot.mkdir()
            picture = np.zeros((8, 8, 3), np.uint8)
            for name in (*vision.ROBOT_FILES, "self_old_dropped.png"):
                cv2.imwrite(str(robot / name), picture)
            vision._robot_bank.cache_clear()
            try:
                with mock.patch.object(vision, "DATA", Path(folder)):
                    self.assertEqual(len(vision.ROBOT_FILES), len(vision._robot_bank()))
            finally:
                vision._robot_bank.cache_clear()


if __name__ == "__main__":
    unittest.main()
