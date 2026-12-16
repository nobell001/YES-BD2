"""回报问题 records never take more than KEEP_BYTES on the player's PC
(Leo 2026-12-16 「不要越存越多东西堆在用户的电脑上」): the oldest records
go first, each with its pictures and log, the newest always stays."""

import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from src.tasks import problem_report
from tests.test_problem_report import Task


def noisy(seed):
    return np.random.default_rng(seed).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)


class SizeCapTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        problem_report.set_root(self.folder.name)
        problem_report.install_log_ring()

    def tearDown(self):
        import logging

        logging.getLogger("ok").removeHandler(problem_report._ring)
        problem_report._ring = None
        problem_report._drop()
        problem_report._last_written.clear()
        problem_report.set_root(None)
        self.folder.cleanup()

    def fail_once(self, seed):
        task = Task(stage=f"第{seed}步")
        with problem_report.run_scope(task) as scope:
            now = time.time()
            for back in (6, 4, 2):
                problem_report.note_frame(noisy(seed * 10 + back), now=now - back)
            problem_report.note_problem(task, "fail", f"fail {seed}")
            scope.result = False
        time.sleep(0.01)

    def files(self):
        return [path for path in Path(self.folder.name).glob("*/*") if path.is_file()]

    def test_oldest_records_go_with_their_pictures(self):
        self.fail_once(1)
        one = sum(path.stat().st_size for path in self.files())
        self.assertGreater(one, 1_000_000)  # noise frames: big on purpose
        old = problem_report._trim_to_size
        try:
            problem_report._trim_to_size = lambda limit=None: old(int(one * 2.5))
            for seed in range(2, 6):
                self.fail_once(seed)
        finally:
            problem_report._trim_to_size = old
        self.assertLessEqual(sum(path.stat().st_size for path in self.files()), int(one * 2.5))
        records = problem_report.records()
        self.assertEqual(2, len(records))
        self.assertEqual(["fail 5", "fail 4"], [r["problem"]["note"] for r in records])
        # Nothing left behind of the records that went: every file is one of
        # the two records' own.
        kept = set()
        for record in records:
            path = Path(record["path"])
            kept.add(path.name)
            kept.add(record.get("log_file") or "")
            kept.update(problem_report._frame_files(record))
        self.assertEqual(sorted(kept - {""}), sorted(path.name for path in self.files()))

    def test_the_newest_record_stays_even_alone_over_the_limit(self):
        self.fail_once(1)
        problem_report._trim_to_size(1)
        self.assertEqual(1, len(problem_report.records()))

    def test_under_the_limit_nothing_goes(self):
        self.fail_once(1)
        self.fail_once(2)
        problem_report._trim_to_size()
        self.assertEqual(2, len(problem_report.records()))
        self.assertEqual(100 * 1024 * 1024, problem_report.KEEP_BYTES)

    def test_emptied_day_folders_go(self):
        # ok's own 7-day clean-up deletes files, not folders (2K 2026-12-16:
        # 7 empty day folders).
        for day in ("2026-10-16", "2026-12-09"):
            (Path(self.folder.name) / day).mkdir()
        self.fail_once(1)
        self.assertEqual(1, len([p for p in Path(self.folder.name).iterdir() if p.is_dir()]))


if __name__ == "__main__":
    unittest.main()
