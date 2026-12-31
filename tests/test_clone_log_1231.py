"""viewer.log in a public zip: times only, never the account (YES-BD2 #182)."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from src.utils import clone_log, report_github
from tests import test_report_github as github

setUpModule = github.setUpModule
NOW = datetime(2026, 12, 31, 10, 0)
LOG = """2026-12-20 09:00:00.000 event: connected
2026-12-31 09:35:59.100 viewer start, user MicrosoftAccount\\someone@example.com (typed Some One) (saved password)
2026-12-31 09:36:00.100 smooth view: on
2026-12-31 09:36:00.200 connecting
2026-12-31 09:36:03.000 event: login complete
2026-12-31 09:36:05.000 launch: up in the clone, pid 41340
2026-12-31 09:36:06.000 connecting as someone@example.com
2026-12-31 09:36:07.000 event sink failed: Someone
2026-12-31 09:48:08.000 signing out child session 70
2026-12-31 09:48:09.000 event: disconnected, reason 17
2026-12-31 09:48:09.500 viewer closing (UserClosing)
"""


class LinesTest(unittest.TestCase):
    def test_open_and_close_times_without_a_word_about_the_account(self):
        kept = clone_log.lines_of(LOG, NOW)
        self.assertEqual("2026-12-31 09:35:59.100 viewer start", kept[0])
        self.assertEqual(8, len(kept))
        self.assertNotIn("omeone", "\n".join(kept))
        self.assertIn("2026-12-31 09:36:00.100 smooth view: on", kept)
        self.assertIn("2026-12-31 09:48:09.000 event: disconnected, reason 17", kept)

    def test_no_more_than_the_last_lines(self):
        many = "\n".join("2026-12-31 09:36:00.200 connecting" for _ in range(1000))
        self.assertEqual(clone_log.LINES_KEPT, len(clone_log.lines_of(many, NOW)))

    def test_the_real_file_and_no_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "viewer.log"
            self.assertEqual("", clone_log.text(path))
            path.write_text(LOG, encoding="utf-8")
            self.assertIn("signing out child session 70", clone_log.text(path, NOW))

    def test_the_viewer_still_writes_these_lines(self):
        from src.utils import clone_desktop

        source = clone_desktop.VIEWER_SOURCE.read_text(encoding="utf-8-sig")
        for words in ("viewer start, user ", "smooth view: ", "event: disconnected, reason ",
                      "signing out child session ", "viewer closing (", "launch: up in the clone, pid "):
            self.assertIn(f'Log("{words}', source)


class ZipTest(github.Saved):
    def test_goes_into_the_zip(self):
        with mock.patch.object(clone_log, "text", return_value="2026-12-31 connecting\n"):
            path = self.out / "a.zip"
            self.assertTrue(report_github.save(None, path, logs=self.logs))
            self.assertIn(clone_log.FILE_NAME, self.unpack(path))


if __name__ == "__main__":
    unittest.main()
