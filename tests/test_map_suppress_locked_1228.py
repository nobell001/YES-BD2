"""跑图: a grey 压制 with monsters left on the map was not done.

2K 2026-12-28: 第1章's replay had been left half way.  压制 was grey on both
battle areas at 0/80, the run said 「这张图本周已做过」 and the card counted as
done with its red skull still at 10.  The replay played to its end, 压制 lit up
and both presses worked (scratch-1222/round11/ch1-after).
"""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.map_trade import collector_skills, monster_badge
from src.tasks.map_trade.action_icons import ActionIconDetection, ActionIconState
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import ABSORB_ACTION, SUPPRESS_ACTION
from src.tasks.map_trade.models import CollectionMapRole
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from src.utils.vision_models import MatchResult

FIXTURES = Path(__file__).parent / "fixtures" / "map_trade"
LEFT, TOP = 120, 270  # where the badge crops were cut


def field(name: str, size=(1920, 1080)):
    crop = cv2.imread(str(FIXTURES / "monster_badge" / f"{name}.png"))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[TOP : TOP + crop.shape[0], LEFT : LEFT + crop.shape[1]] = crop
    return frame if size == (1920, 1080) else cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


class BadgeTest(unittest.TestCase):
    def test_monsters_left(self):
        for name in ("suppress_grey_battle1", "suppress_grey_battle2", "suppress_grey_three_counts"):
            for size in ((1920, 1080), (1600, 900), (1280, 720), (2560, 1440), (3840, 2160)):
                with self.subTest(name=name, size=size):
                    self.assertTrue(monster_badge.monsters_left(field(name, size)))

    def test_none_left(self):
        self.assertFalse(monster_badge.monsters_left(field("after_suppress")))
        self.assertFalse(monster_badge.monsters_left(None))

    def test_a_chest_is_not_a_skull(self):
        frame = cv2.imread(str(FIXTURES / "skill_bar" / "empty_bar_square_issue168_1080.jpg"))
        self.assertEqual((1080, 1920), frame.shape[:2])
        self.assertFalse(monster_badge.monsters_left(frame))

    def test_other_maps_badge(self):
        frame = cv2.imread(str(FIXTURES / "field_circle_subway_leo_tw.jpg"))
        self.assertTrue(monster_badge.monsters_left(frame))


class GreySuppressTest(unittest.TestCase):
    def _grey(self, frames, action=SUPPRESS_ACTION, count=(0, 80)):
        """Both battle areas of 第1章, each arriving on a grey icon."""
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 28, 9, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            collector = object.__new__(Collector)
            collector.progress = progress
            said, warned, notes = [], [], []
            collector._status = lambda key, value: said.append(value)
            collector.task = SimpleNamespace(log_warning=warned.append)
            shown = iter(frames)
            collector.vision = SimpleNamespace(capture=lambda: next(shown))
            collector._read_count = lambda _action: count
            collector._card_now = SimpleNamespace(label="第1章")
            used = ActionIconDetection(
                ActionIconState.USED, MatchResult(0.98, (1, 1), (5, 5)), stable=True
            )
            with mock.patch.object(collector_skills.run_report, "add_current_note", notes.append):
                results = [
                    collector._resolve_preexisting_used(action, used, card_id="Q_sp1", map_role=role)
                    for role in (CollectionMapRole.BATTLE_AREA_1, CollectionMapRole.BATTLE_AREA_2)
                ]
            self.assertTrue(all(result.completed for result in results))
            return said, warned, notes

    def test_told_once_a_card_and_not_called_done(self):
        said, warned, notes = self._grey([field("suppress_grey_three_counts"), field("suppress_grey_battle2")])
        self.assertEqual(1, len(notes))
        self.assertEqual(1, len(warned))
        self.assertIn("第1章压制没做到", notes[0])
        self.assertIn("还没打完", notes[0])
        self.assertFalse(any("本周已做过" in text for text in said))

    def test_used_up_today_says_so(self):
        _said, _warned, notes = self._grey(
            [field("suppress_grey_battle1"), field("suppress_grey_battle2")], count=(30, 30)
        )
        self.assertIn("次数用完了（30/30）", notes[0])

    def test_no_monsters_left_is_done_as_before(self):
        said, warned, notes = self._grey([field("after_suppress")] * 2)
        self.assertEqual(([], []), (warned, notes))
        self.assertEqual(2, sum("本周已做过" in text for text in said))

    def test_grey_absorb_is_not_judged_by_monsters(self):
        said, _warned, notes = self._grey([], action=ABSORB_ACTION)
        self.assertEqual([], notes)
        self.assertEqual(2, sum("本周已做过" in text for text in said))


if __name__ == "__main__":
    unittest.main()
