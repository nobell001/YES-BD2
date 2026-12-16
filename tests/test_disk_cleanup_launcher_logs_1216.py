"""The 启动器's day logs (<安装根>\\logs\\app.YYYY-MM-DD[.txt]) stop piling
up (Leo 2026-12-16 「不要越存越多东西堆在用户的电脑上」: 46 of them on his PC,
one a day since the install)."""

import os
import tempfile
import time
import unittest
from pathlib import Path

from src.utils import disk_cleanup


class LauncherLogsTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.install = Path(self.folder.name) / "yes-bd2"
        self.working = self.install / "data" / "apps" / "yes-bd2" / "working"
        self.working.mkdir(parents=True)
        (self.install / "yes-bd2.exe").write_bytes(b"MZ")
        (self.install / "logs").mkdir()

    def tearDown(self):
        self.folder.cleanup()

    def log(self, name, age_days):
        path = self.install / "logs" / name
        path.write_bytes(b"x" * 1000)
        stamp = time.time() - age_days * 86400
        os.utime(path, (stamp, stamp))
        return path

    def test_old_day_logs_go_recent_and_other_files_stay(self):
        old = [self.log("app.2026-10-08", 69), self.log("app.2026-11-01.txt", 45)]
        recent = self.log("app.2026-12-10.txt", 6)
        current = self.log("app.txt", 60)
        other = self.log("notes.2026-10-01.txt", 70)
        freed = disk_cleanup.clean_up(self.working)
        self.assertEqual(2000, freed)
        self.assertFalse(any(path.exists() for path in old))
        self.assertTrue(recent.exists() and current.exists() and other.exists())

    def test_a_source_checkout_touches_nothing(self):
        checkout = Path(self.folder.name) / "bd2-auto"
        (checkout / "logs").mkdir(parents=True)
        stray = checkout / "logs" / "app.2026-10-08.txt"
        stray.write_bytes(b"x")
        os.utime(stray, (0, 0))
        disk_cleanup.clean_up(checkout)
        self.assertTrue(stray.exists())
        self.assertEqual(0, disk_cleanup.trim_launcher_logs(checkout))

    def test_no_launcher_exe_means_not_an_install(self):
        (self.install / "yes-bd2.exe").unlink()
        old = self.log("app.2026-10-08", 69)
        disk_cleanup.clean_up(self.working)
        self.assertTrue(old.exists())


if __name__ == "__main__":
    unittest.main()
