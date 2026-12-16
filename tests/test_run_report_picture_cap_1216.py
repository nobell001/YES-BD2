"""今日报表 pictures never take more than KEEP_IMAGE_BYTES (Leo 2026-12-16
「不要越存越多东西堆在用户的电脑上」): oldest go first, the newest stays."""

import os
import tempfile
import time
import unittest
from pathlib import Path

from src.tasks import run_report


class PictureCapTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def picture(self, day, name, size, age):
        folder = self.root / day
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_bytes(b"x" * size)
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def test_oldest_pictures_go_until_it_fits(self):
        a = self.picture("2026-12-10", "settle-1.png", 400, 500)
        b = self.picture("2026-12-10", "settle-2.png", 400, 400)
        c = self.picture("2026-12-12", "mail-1.png", 400, 300)
        d = self.picture("2026-12-16", "talos-1.png", 400, 10)
        run_report._trim_pictures(self.root, 900)
        self.assertEqual([False, False, True, True], [p.exists() for p in (a, b, c, d)])

    def test_the_newest_stays_even_over_the_limit(self):
        d = self.picture("2026-12-16", "talos-1.png", 5000, 10)
        run_report._trim_pictures(self.root, 100)
        self.assertTrue(d.exists())

    def test_under_the_limit_nothing_goes(self):
        paths = [self.picture("2026-12-16", f"settle-{i}.png", 100, 10 - i) for i in range(3)]
        run_report._trim_pictures(self.root)
        self.assertTrue(all(p.exists() for p in paths))
        self.assertEqual(60 * 1024 * 1024, run_report.KEEP_IMAGE_BYTES)

    def test_emptied_day_folders_go(self):
        (self.root / "2026-10-16").mkdir()
        d = self.picture("2026-12-16", "settle-1.png", 100, 10)
        run_report._prune_old_days(self.root)
        self.assertEqual(["2026-12-16"], [p.name for p in self.root.iterdir()])
        self.assertTrue(d.exists())


if __name__ == "__main__":
    unittest.main()
