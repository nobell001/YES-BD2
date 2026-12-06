"""每周跑图 says which card and map step it is on (当前阶段).

Player via Leo 2026-12-05 「跑图一直卡」: the home page showed 每周跑图 4:41,
「寻找快速切换按钮」, while the character stood on the teleport circle of
雷瓦汀's lava camp and the log went on (21:37:27 closed a teleport page left
open, 21:37:44 派遣 looked at, 21:37:50 walked to the circle by the area
map).  The card entry sets 当前阶段 to 「寻找快速切换按钮」 and nothing in the
map run set it again, so every walk, teleport and skill of the card showed
that step, on the home page and as 「停在」 in the 问题摘要.

The step is the tool's own words (no game text is read), so 繁中 and 简中
game clients show the same; both are run below to keep it so.
"""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import SkillExecutionResult
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from tests.helpers.map_trade import _seed_action_records

ENTERED = CollectionCardSelectionResult(
    CollectionCardSelectionOutcome.ENTERED, NavigationResult(True, ScreenState.SANDBOX)
)
QUICK_SWITCH_STEP = "寻找快速切换按钮"


class MapRunStageTest(unittest.TestCase):
    def _run(self, card_id, language, *, fail_first_go=False):
        info: dict[str, object] = {}
        seen: list[tuple[str, str]] = []
        failed = []
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 5, 21, 37, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            task = SimpleNamespace(
                config={"卡带单步重试次数": 2, "游戏语言": language},
                log_warning=lambda *_a, **_k: None,
                info_set=lambda key, value: info.__setitem__(key, value),
            )

            def select(card_id, *, enter_visually_complete):
                # As BaseBD2Task.open_cartridge_quick_switcher leaves it.
                info["当前阶段"] = QUICK_SWITCH_STEP
                return ENTERED

            def advance(card_id, current, target):
                seen.append(("go", str(info.get("当前阶段"))))
                if fail_first_go and not failed:
                    failed.append(target.key)
                    return NavigationResult(False, ScreenState.SANDBOX, "传送页没打开")
                return NavigationResult(True, ScreenState.SANDBOX)

            def use_actions(actions, *, card_id, map_role):
                seen.append(("skills", str(info.get("当前阶段"))))
                _seed_action_records(progress, card_id, map_role.value)
                return SkillExecutionResult(True)

            def prepare(card_id, **_kwargs):
                seen.append(("town", str(info.get("当前阶段"))))
                return NavigationResult(True, ScreenState.SANDBOX)

            navigator = SimpleNamespace(
                select_collection_card=select,
                current_collection_target=lambda card: card.targets[0].key,  # in the town
                prepare_collection_main_area=prepare,
                advance_collection_map=advance,
                return_home=lambda: NavigationResult(True, ScreenState.HOME),
                open_story_quick_switcher_from_sandbox=lambda **_kwargs: NavigationResult(
                    True, ScreenState.CARD_MENU
                ),
                inspect_collection_card_completion=lambda card_id: CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.VISUALLY_COMPLETE,
                    NavigationResult(True, ScreenState.CARD_MENU),
                ),
            )
            collector = Collector(task, object(), navigator, progress)
            collector._absorb_used_up = lambda **_kwargs: None
            collector._ensure_search = lambda **_kwargs: None
            collector._use_actions = use_actions
            collector._suppress_first = lambda *_a, **_k: SkillExecutionResult(True)
            card = CARD_BY_ID[card_id]
            with patch("src.tasks.map_trade.collector.COLLECTABLE_CARDS", (card,)):
                result = collector.run()
        return card, result, seen

    def test_no_map_step_shows_the_quick_switch_step(self):
        for language in ("zh_cn", "zh_tw"):
            for card_id in ("Q_sp9", "Q_ep2"):
                with self.subTest(card=card_id, language=language):
                    card, result, seen = self._run(card_id, language)
                    self.assertTrue(result.success, result.message)
                    self.assertTrue(seen)
                    for _kind, stage in seen:
                        self.assertNotIn(QUICK_SWITCH_STEP, stage)
                        self.assertTrue(stage.startswith(f"地图采集：{card.label}"), stage)

    def test_each_step_names_the_map(self):
        card, _result, seen = self._run("Q_sp9", "zh_cn")
        town, first, second = (target.title for target in card.targets)
        self.assertEqual(("skills", f"地图采集：{card.label}：在{town}按技能"), seen[0])
        self.assertIn(("go", f"地图采集：{card.label}：前往{first}"), seen)
        self.assertIn(("skills", f"地图采集：{card.label}：在{first}按技能"), seen)
        self.assertIn(("go", f"地图采集：{card.label}：前往{second}"), seen)

    def test_a_failed_move_says_it_goes_back_to_the_town(self):
        card, _result, seen = self._run("Q_sp9", "zh_tw", fail_first_go=True)
        first = card.targets[1].title
        self.assertIn(("town", f"地图采集：{card.label}：前往{first}没成功，回主城重来"), seen)


if __name__ == "__main__":
    unittest.main()
