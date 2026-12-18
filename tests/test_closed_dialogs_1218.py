"""YES-BD2 #140 (v0.5.51, 2026-12-17): the tool crashed in
run_confirm.content_height ← floating._place minutes into 一键完成日常, long
after the 一键完成日常 window was closed (same player: 12-14, 12-15, 12-17).

Each press left the closed window under the tool window (Qt keeps a child
dialog as long as its parent), still following the window and laying itself
out on every move, resize and style change.  Closed dialogs are now deleted,
and a hidden one never lays itself out."""

import ast
import os
import pathlib
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from src.ui.shell import data, floating
from src.ui.shell.run_confirm import RunConfirm

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _children():
    return [data.Child(k, None, k, k, "mail", "claim", True, False) for k in "abcd"]


class ClosedDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.window.resize(940, 600)
        self.window.show()
        self.addCleanup(self.window.deleteLater)

    def _confirm(self, accept=True):
        dialog = RunConfirm(_children(), dict.fromkeys("abcd", False), {}, False, self.window)
        QTimer.singleShot(20, dialog.accept if accept else dialog.reject)
        result = dialog.exec()
        # What ask() reads right after exec() is still there.
        return result, dialog.mode, dict(dialog.ticks)

    def test_closed_run_confirm_is_not_kept_under_the_window(self):
        for accept in (True, False, True):
            result, mode, ticks = self._confirm(accept)
            self.assertEqual(bool(result), accept)
            self.assertTrue(mode)
            self.assertEqual(set(ticks), set("abcd"))
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, 0)
        self.assertEqual([], self.window.findChildren(RunConfirm))

    def test_closed_window_never_lays_itself_out(self):
        calls = []
        original = RunConfirm.content_height

        def counted(dialog, width):
            calls.append(width)
            return original(dialog, width)

        RunConfirm.content_height = counted
        self.addCleanup(setattr, RunConfirm, "content_height", original)
        dialog = RunConfirm(_children(), dict.fromkeys("abcd", False), {}, False, self.window)
        dialog.show()
        QApplication.processEvents()
        self.assertTrue(calls)  # measured while open
        dialog.hide()
        calls.clear()
        for step in range(10):
            self.window.resize(940 + step, 600 + step)
            self.window.move(10 + step, 10)
            dialog._place()
            QApplication.processEvents()
        self.assertEqual([], calls)
        dialog.deleteLater()

    def test_picture_and_report_guide_are_deleted_when_closed(self):
        from src.ui.shell import problem_page
        from src.ui.shell.home import PictureDialog

        for make in (lambda: PictureDialog("", self.window), lambda: problem_page.GithubGuide(self.window)):
            dialog = make()
            QTimer.singleShot(20, dialog.reject)
            dialog.exec()
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, 0)
        self.assertEqual([], self.window.findChildren(QDialog))

    def test_every_tool_dialog_is_deleted_when_closed(self):
        # The whole class: a QDialog of ours either is a Floating (deleted in
        # Floating.__init__) or calls cover.delete_when_closed itself.
        missing = []
        for path in (ROOT / "src").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                bases = {getattr(b, "id", getattr(b, "attr", "")) for b in node.bases}
                if "QDialog" not in bases:
                    continue
                if "delete_when_closed" not in ast.unparse(node):
                    missing.append(f"{path.relative_to(ROOT)}:{node.name}")
        self.assertEqual([], missing)
        self.assertTrue(issubclass(floating.Floating, QDialog))


if __name__ == "__main__":
    unittest.main()
