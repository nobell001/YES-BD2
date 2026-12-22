import json
import tempfile
import unittest
from pathlib import Path

from src.ui.shell import update_notes


class UpdateNotesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "update_notes.json"
        self.path.write_text(
            json.dumps(
                {
                    "versions": [
                        {"version": "v0.1.18", "notes": [f"改动{i}" for i in range(65)]},
                        {"version": "v0.1.17", "notes": ["甲", "乙"]},
                        {"version": "v0.1.16", "notes": ["丙"]},
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.versions = update_notes.load(self.path)

    def test_every_note_of_the_update_not_just_ten(self):
        notes = update_notes.notes_between(self.versions, "v0.1.17", "v0.1.18")
        self.assertEqual(65, len(notes))

    def test_skipped_versions_are_listed_newest_first(self):
        notes = update_notes.notes_between(self.versions, "v0.1.15", "v0.1.18")
        self.assertEqual(68, len(notes))
        self.assertEqual("改动0", notes[0])
        self.assertEqual("丙", notes[-1])
        self.assertEqual(notes, update_notes.notes_between(self.versions, "v0.1.18", "0.1.15"))

    def test_one_version_alone(self):
        self.assertEqual(["甲", "乙"], update_notes.notes_between(self.versions, None, "v0.1.17"))
        self.assertEqual(
            ["甲", "乙"], update_notes.notes_between(self.versions, "v0.1.17", "v0.1.17")
        )

    def test_unknown_version_keeps_the_launcher_lines(self):
        self.assertIsNone(update_notes.notes_between(self.versions, "v0.1.18", "v0.1.19"))
        self.assertIsNone(update_notes.notes_between(self.versions, None, "dev"))

    def test_missing_or_broken_file_is_empty(self):
        self.assertEqual({}, update_notes.load(self.path.with_name("none.json")))
        self.path.write_text("{", encoding="utf-8")
        self.assertEqual({}, update_notes.load(self.path))
        self.path.write_text('{"versions": 3}', encoding="utf-8")
        self.assertEqual({}, update_notes.load(self.path))

    def test_launcher_bullets_are_dropped(self):
        self.assertEqual(["一", "二"], update_notes.split_lines("• 一\n\n• 二\n• 一"))

    def test_a_titled_note_is_split_and_a_plain_one_is_not(self):
        """Leo 2026-12-22 「沒有寫具體變化」: what changed, then how."""
        cut = update_notes.title_and_change
        self.assertEqual(
            ("报表直接标出结果", "以前要读文字，现在是绿色勾。"),
            cut("报表直接标出结果：以前要读文字，现在是绿色勾。"),
        )
        for plain in ("修正跑商会卡住的问题。", "推剧情页换成新版面，新增：预设队伍", "跑"):
            self.assertEqual(("", plain), cut(plain))


if __name__ == "__main__":
    unittest.main()
