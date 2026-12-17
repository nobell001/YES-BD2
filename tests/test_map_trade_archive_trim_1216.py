"""跑图 progress file stops piling up archived action records (Leo
2026-12-16 「不要越存越多东西堆在用户的电脑上」): Leo's own file kept 196
archived records back to 10-23, and every load wrapped the set-aside ones in
one more 「quarantine|」."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from src.tasks.map_trade.models import CollectionMapRole
from src.tasks.map_trade.progress import (
    ARCHIVE_KEEP_DAYS,
    ARCHIVE_UNDATED_KEEP,
    STATE_SCHEMA_VERSION,
    UTC_PLUS_8,
    ProgressStore,
    daily_cycle_key,
    weekly_cycle_key,
)

ROLE = CollectionMapRole.MAIN_AREA.value


def archived(day, card="Q_sp1", action="吸收"):
    return "|".join((day, card, ROLE, action)), {
        "daily_key": day,
        "card_id": card,
        "map_role": ROLE,
        "action": action,
        "state": "archived",
        "status": "archived",
        "reservation": False,
    }


class ArchiveTrimTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "progress.json"
        self.now = datetime(2026, 12, 16, 12, tzinfo=UTC_PLUS_8)
        self.day = daily_cycle_key(self.now)

    def tearDown(self):
        self.folder.cleanup()

    def write(self, archive, action_records=None, daily_key=None, weekly_key=None):
        self.path.write_text(json.dumps({
            "schema_version": STATE_SCHEMA_VERSION,
            "weekly_key": weekly_key or weekly_cycle_key(self.now),
            "daily_key": daily_key or self.day,
            "action_records": action_records or {},
            "archived_action_records": archive,
        }, ensure_ascii=False), encoding="utf-8")

    def load(self):
        store = ProgressStore(self.path, lambda: self.now)
        state = store.load()
        store.save()
        return state

    def test_old_archived_records_go_recent_ones_stay(self):
        archive = dict([
            archived("2026-10-23"),
            archived("2026-11-30", card="Q_sp2"),
            archived("2026-12-02", card="Q_sp3"),
            archived("2026-12-15", card="Q_sp4"),
        ])
        self.write(archive)
        kept = self.load().archived_action_records
        self.assertEqual(14, ARCHIVE_KEEP_DAYS)
        # 12-16 minus 14 days = 12-02: that day and later stay.
        self.assertEqual(
            {"2026-12-02|Q_sp3|main_area|吸收", "2026-12-15|Q_sp4|main_area|吸收"},
            {key.replace(ROLE, "main_area") for key in kept},
        )

    def test_a_week_rollover_trims_too(self):
        self.write(dict([archived("2026-10-23"), archived("2026-12-08", card="Q_sp2")]),
                   weekly_key="2026-12-07", daily_key="2026-12-13")
        kept = self.load().archived_action_records
        self.assertEqual(["2026-12-08"], [record["daily_key"] for record in kept.values()])

    def test_set_aside_records_keep_one_prefix_however_often_loaded(self):
        key, record = archived("2026-12-15")
        self.write({"quarantine|quarantine|quarantine|" + key: record,
                    "quarantine|" + archived("2026-12-14", card="Q_sp2")[0]:
                        archived("2026-12-14", card="Q_sp2")[1]})
        for _ in range(4):
            state = self.load()
        self.assertEqual(
            sorted(["quarantine|" + key, "quarantine|" + archived("2026-12-14", card="Q_sp2")[0]]),
            sorted(state.archived_action_records),
        )

    def test_yesterdays_unresolved_records_are_set_aside_once(self):
        key, record = archived("2026-12-15")
        record = dict(record, state="pending", status="pending", reservation=True)
        self.write({}, action_records={key: record}, daily_key="2026-12-15")
        self.load()
        for _ in range(3):
            state = self.load()
        self.assertEqual(["quarantine|" + key], list(state.archived_action_records))
        self.assertEqual("archived", state.archived_action_records["quarantine|" + key]["state"])

    def test_undated_broken_values_are_capped(self):
        self.write({f"quarantine|broken-{index}": {"raw": "x", "key": f"broken-{index}"}
                    for index in range(50)})
        kept = self.load().archived_action_records
        self.assertEqual(ARCHIVE_UNDATED_KEEP, len(kept))
        self.assertIn("quarantine|broken-49", kept)

    def test_the_file_stops_growing(self):
        archive = dict(archived(f"2026-10-{day:02d}", card=f"Q_sp{day % 9 + 1}") for day in range(1, 31))
        self.write(archive)
        self.load()
        size = self.path.stat().st_size
        for _ in range(5):
            self.load()
        self.assertLessEqual(self.path.stat().st_size, size)
        self.assertEqual({}, json.loads(self.path.read_text(encoding="utf-8"))["archived_action_records"])


if __name__ == "__main__":
    unittest.main()
