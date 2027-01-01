"""YES-BD2 #210 (2027-01-01): the PC went black and started again while the
桌面分身 opened; after that the tool did not open any more:
「SyntaxError: source code string cannot contain null bytes」 out of
``from src.utils import (…)``.  A file the update had just written was zeros."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main
from src.compat import file_repair
from src.utils import gpu_facts, report_github

ROOT = Path(__file__).resolve().parents[1]
GOOD = b"VALUE = 7\n"


class Install:
    """<root>/data/apps/yes-bd2/{repo,working} the way the launcher leaves it."""

    def __init__(self, folder):
        self.app = Path(folder) / "data" / "apps" / "yes-bd2"
        self.repo, self.working = self.app / "repo", self.app / "working"
        (self.repo / ".git").mkdir(parents=True)
        (self.app / "app.json").write_text(json.dumps({"current_version": "v0.6.28"}), encoding="utf-8")
        self.put("main.py", b"import src\n")
        self.put("src/__init__.py", b"")
        self.put("src/config.py", b"version = 'v0.6.28'\n")
        self.put("src/utils/title_screen.py", GOOD)
        self.put("assets/a.png", b"\x89PNG\0\0\0\rIHDR" + b"\0" * 50)

    def put(self, name, data, where=None):
        for root in (self.repo, self.working) if where is None else (where,):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


class Case(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.install = Install(holder.name)
        self.working, self.repo = self.install.working, self.install.repo
        self.asked = []

    def opener(self, answer):
        def opener(url, timeout):
            self.asked.append(url)
            if answer is None:
                raise OSError("no network")
            return io.BytesIO(answer)
        return opener

    def cut_off(self):
        """The PC went down while the first start was still writing."""
        file_repair._save(self.working, file_repair._mark_of(self.working), False)
        path = self.install.app / file_repair.MARK_NAME
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["pc_started"] -= 3600
        path.write_text(json.dumps(saved), encoding="utf-8")

    def start(self, answer=None):
        thread = file_repair.before_start(self.working, {}, self.opener(answer))
        if thread is not None:
            thread.join(30)
        return thread

    def title_screen(self, root=None):
        return ((root or self.working) / "src/utils/title_screen.py").read_bytes()


class BlankFiles(Case):
    def test_blank_file_is_put_back_from_the_launchers_copy(self):
        for name, size in (("src/utils/title_screen.py", len(GOOD)), ("assets/a.png", 62)):
            self.install.put(name, b"\0" * size, self.working)
        self.install.put("src/config.py", b"", self.working)
        (self.working / "main.py").unlink()
        self.assertIsNotNone(self.start())
        self.assertEqual([], file_repair.damaged(self.working, self.repo))
        self.assertEqual(GOOD, self.title_screen())
        self.assertEqual([], self.asked)
        log = (self.working / "logs" / file_repair.LOG_NAME).read_text(encoding="utf-8")
        self.assertIn("src/utils/title_screen.py", log)

    def test_blank_in_both_copies_is_downloaded_from_the_same_version(self):
        self.install.put("src/utils/title_screen.py", b"\0" * len(GOOD))
        self.start(GOOD)
        self.assertEqual(GOOD, self.title_screen())
        self.assertEqual(GOOD, self.title_screen(self.repo))
        self.assertEqual(
            ["https://raw.githubusercontent.com/nobell001/YES-BD2-update/v0.6.28/src/utils/title_screen.py"],
            self.asked,
        )

    def test_without_network_the_player_is_told_what_to_press(self):
        self.install.put("src/utils/title_screen.py", b"\0" * len(GOOD))
        self.install.put("src/utils/other.py", b"\0" * 9)
        words = file_repair.after_failure(self.working, {}, self.opener(None))
        self.assertIn("2 个文件", words)
        self.assertIn("更改版本", words)
        self.assertEqual(1, len(self.asked))  # the first failure is enough
        # Gone from the launcher's copy: git writes it again on 更改版本.
        self.assertFalse((self.repo / "src/utils/title_screen.py").exists())

    def test_blank_only_in_the_launchers_copy(self):
        self.install.put("src/utils/title_screen.py", b"\0" * len(GOOD), self.repo)
        self.start()
        self.assertEqual(GOOD, self.title_screen(self.repo))
        self.assertEqual(GOOD, self.title_screen())

    def looked_first(self):
        """Were the files looked at before the tool goes on opening?"""
        with (
            mock.patch.object(file_repair.threading, "Thread") as thread,
            mock.patch.object(file_repair, "_look") as look,
        ):
            self.opened = file_repair.before_start(self.working, {})
        self.assertEqual(self.opened is not None, thread.called)
        return look.called

    def test_an_update_does_not_make_the_player_wait(self):
        # 2K live: reading 1,668 new files took 8 to 15 s, with no window yet.
        self.assertFalse(self.looked_first())
        self.assertIsNotNone(self.opened)
        # Closed early, or started again as Administrator: not a crash.
        self.assertFalse(self.looked_first())
        self.assertIsNotNone(self.opened)

    def test_cut_off_while_writing_is_looked_at_first(self):
        self.cut_off()
        self.assertTrue(self.looked_first())

    def test_once_on_the_disk_the_next_start_does_nothing(self):
        self.assertIsNotNone(self.start())
        self.assertFalse(self.looked_first())
        self.assertIsNone(self.opened)
        # After an update it starts over.
        self.install.put("src/config.py", b"version = 'v0.6.29-'\n")
        self.assertFalse(self.looked_first())
        self.assertIsNotNone(self.opened)

    def test_every_program_file_is_written_out(self):
        flushed = []
        with mock.patch.object(file_repair, "_flush_file", side_effect=flushed.append):
            self.start()
        for root in (self.working, self.repo):
            self.assertIn(root / "src/utils/title_screen.py", flushed)
        self.assertFalse([path for path in flushed if ".git" in path.parts])

    def test_the_model_is_written_before_the_tool_goes_on(self):
        # A program that opens it so that nobody may hold it for writing is
        # refused while a flush in the background has it (2K: error 32).
        self.install.put("assets/ocr/rec.onnx", b"\x08\x07onnx")
        flushed = []
        with (
            mock.patch.object(file_repair, "_flush_file", side_effect=flushed.append),
            mock.patch.object(file_repair.threading, "Thread") as thread,
        ):
            file_repair.before_start(self.working, {})
            self.assertEqual([self.working / "assets/ocr/rec.onnx"], flushed)
            flushed.clear()
            with mock.patch.object(file_repair, "_look"):
                thread.call_args.kwargs["target"]()
        self.assertNotIn(self.working / "assets/ocr/rec.onnx", flushed)
        self.assertIn(self.repo / "assets/ocr/rec.onnx", flushed)

    def test_other_failures_and_a_source_checkout(self):
        self.assertIsNone(file_repair.after_failure(self.working, {}, self.opener(None)))
        self.assertIsNone(file_repair.before_start(ROOT))
        self.assertIsNone(file_repair.after_failure(ROOT))

    def test_no_shipped_file_looks_blank(self):
        names = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
        ).stdout.decode("utf-8").split("\0")
        blank = [name for name in names if name and (ROOT / name).is_file() and file_repair._bad(ROOT / name)]
        self.assertEqual([], blank)


class Start(Case):
    """main.py itself, in an install like the player's."""

    def setUp(self):
        super().setUp()
        self.install.put("main.py", (ROOT / "main.py").read_bytes())
        for name in ("file_repair.py", "own_python.py", "__init__.py"):
            self.install.put(f"src/compat/{name}", (ROOT / "src/compat" / name).read_bytes())
        self.install.put("src/compat/elevate.py", b"raise RuntimeError('got past')\n")
        self.install.put("src/compat/elevate.py", b"\0" * 31, self.working)

    def run_main(self):
        path = str(self.working / "main.py")
        code = (
            "import ctypes, runpy, sys\n"
            # Windows: the real message would wait on the desktop of whoever
            # runs the tests (2K 2027-01-01: 120 s, then a failure).
            "if hasattr(ctypes, 'windll'):\n"
            "    ctypes.windll.user32.MessageBoxW = lambda *args: 1\n"
            f"sys.argv = [{path!r}]\n"
            f"sys.path[0] = {str(self.working)!r}\n"
            f"runpy.run_path({path!r}, run_name='__main__')\n"
        )
        return subprocess.run(
            [sys.executable, "-c", code],
            cwd=self.working, capture_output=True, text=True, timeout=120,
            env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        ).stderr

    def test_start_after_the_black_screen(self):
        self.cut_off()
        errors = self.run_main()
        self.assertNotIn("null bytes", errors)
        self.assertIn("got past", errors)

    def test_first_failure_repairs_for_the_next_start(self):
        # Nothing says the PC went down: looked at once the start failed.
        file_repair._save(self.working, file_repair._mark_of(self.working), True)
        self.assertIn("null bytes", self.run_main())
        self.assertIn("got past", self.run_main())


class Words(unittest.TestCase):
    def test_message_says_what_happened_instead_of_the_log(self):
        box = mock.MagicMock()
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch("ctypes.windll", box, create=True),
            mock.patch("src.utils.clone_desktop.in_clone", return_value=False),
        ):
            main._show_startup_error("x.log", file_repair.REPAIRED_TEXT.format(count=1))
        self.assertIn("再打开一次", box.user32.MessageBoxW.call_args.args[1])

    def test_blue_screen_code_is_in_the_report(self):
        event = (
            "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
            "<Provider Name='Microsoft-Windows-Kernel-Power'/><EventID>41</EventID>"
            "<TimeCreated SystemTime='2027-01-01T05:50:00.0Z'/></System><EventData>"
            "<Data Name='BugcheckCode'>{code}</Data></EventData></Event>"
        )
        for code, words in ((278, "0x00000116"), (0, "没有正常关机")):
            read = lambda log, query, count, code=code: (
                event.format(code=code) if "Kernel-Power" in query else ""
            )
            with self.subTest(code=code):
                self.assertIn(words, gpu_facts.text(registry=mock.MagicMock(OpenKey=mock.Mock(side_effect=OSError)), read=read))

    def test_start_logs_are_in_the_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in report_github.START_LOGS:
                (Path(folder) / name).write_text("SyntaxError", encoding="utf-8")
            names = [name for name, _ in report_github.recent_logs(Path(folder))]
        self.assertEqual([f"logs/{name}" for name in report_github.START_LOGS], names)


if __name__ == "__main__":
    unittest.main()
