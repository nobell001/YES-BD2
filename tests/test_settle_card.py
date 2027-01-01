"""每日结算 card (Leo 2026-12-03 「抽抽樂 快速狩獵 公會酒館 這三個設定和卡片可以
結合成 每日結算」, 「還有任務獎勵也是」): one card, one tick, each item still runs
at its own place in 一键日常; 人气投票's card goes away once the event is over
(Leo 「123可以做」)."""

import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.ui.shell import data


def _child(key, included=True, task=None):
    return data.Child(key, task, key, key, "mail", "claim", included)


ORDER = (
    "快速狩猎",
    "公会、小屋、酒馆",
    "领取常客圣石",
    "自动PVP",
    "爛装强化分解",
    "跑商",
    "领取任务奖励",
    "领取通行证",
)


def _children(off=()):
    return [_child(key, key not in off) for key in ORDER]


class CardsTest(unittest.TestCase):
    def test_settle_items_make_one_card_first(self):
        # Leo 2026-12-03 「每日結算先好了」: the card where it starts.
        cards = data.cards_of(_children())
        # Leo 12-03 「裡面的 公會酒館 常客 已經可以都拿掉了」: 公会签到 its own card.
        self.assertEqual(
            ["每日结算", "公会、小屋、酒馆", "领取常客圣石", "自动PVP", "爛装强化分解", "跑商", "领取通行证"],
            [card.key for card in cards],
        )
        card = cards[0]
        self.assertEqual("每日结算", card.short)
        self.assertEqual(data.SETTLE_PARTS, tuple(part.key for part in card.parts))
        # Leo 12-03 「抽抽樂也可以移除了」: 快速狩猎's 一键进行 does it.
        self.assertNotIn("免费抽抽乐", data.SETTLE_PARTS)
        self.assertTrue(card.included)

    def test_card_ticked_while_any_item_is(self):
        off = set(data.SETTLE_PARTS) - {"领取任务奖励"}
        card = data.cards_of(_children(off))[0]
        self.assertTrue(card.included)
        # Leo 12-03 「結算裡面的不要給各自關了」: every item counts.
        self.assertEqual(data.SETTLE_PARTS, tuple(p.key for p in data.live_parts(card)))
        card = data.cards_of(_children(set(data.SETTLE_PARTS)))[0]
        self.assertFalse(card.included)
        self.assertEqual(2, len(data.live_parts(card)))

    def test_ticking_the_card_ticks_every_item(self):
        batch = SimpleNamespace(config={})
        data.set_included(batch, "每日结算", False)
        self.assertEqual({key: False for key in data.SETTLE_PARTS}, batch.config)
        data.set_included(batch, "跑商", True)
        self.assertTrue(batch.config["跑商"])
        ticks = data.expand_ticks({"每日结算": True, "跑商": False})
        self.assertEqual(False, ticks["跑商"])
        self.assertTrue(all(ticks[key] for key in data.SETTLE_PARTS))

    def test_counts_and_slot_lists(self):
        self.assertEqual(2, data.count_cards(["快速狩猎", "领取任务奖励", "跑商"]))
        card = data.cards_of(_children())[0]
        self.assertTrue(data.card_on(card, {"领取任务奖励"}))
        self.assertFalse(data.card_on(card, {"公会、小屋、酒馆"}))
        self.assertFalse(data.card_on(card, {"跑商"}))

    def test_done_when_every_item_is(self):
        card = data.cards_of(_children(off={"领取任务奖励"}))[0]
        done = {"快速狩猎"}
        with mock.patch.object(data, "done_today", lambda name: name in done):
            self.assertFalse(data.child_done(card))  # an old lone off counts too
            done.add("领取任务奖励")
            self.assertTrue(data.child_done(card))

    def test_record_and_days_of_the_card(self):
        card = data.cards_of(_children())[0]
        runs = {
            "快速狩猎": {"finished": 100.0, "duration": 30.0, "ok": True},
            "领取任务奖励": {"finished": 200.0, "duration": 12.0, "ok": True},
        }
        with mock.patch.object(data, "last_run", lambda name: runs.get(name)):
            record = data.child_record(card)
            self.assertEqual({"finished": 200.0, "duration": 42.0, "ok": True}, record)
            self.assertEqual(list(data.SETTLE_PARTS), data.child_names(card))
        days = {
            "快速狩猎": [None, True, True, False],
            "领取任务奖励": [None, None, True, True],
        }
        with mock.patch.object(data, "recent_days", lambda name: days[name]):
            self.assertEqual([None, False, True, False], data.child_recent_days(card))


class HomeTest(unittest.TestCase):
    """今天: one row 每日结算, its items' settings beside it."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _task(self, name, config=None):
        return SimpleNamespace(
            name=name,
            description="",
            config=dict(config or {}),
            default_config=dict(config or {}),
            config_type={},
            config_description={},
        )

    def setUp(self):
        from ok import og

        from src.ui.shell import actions, clone_flow, home

        self.tasks = {key: self._task(key) for key in ORDER}
        self.tasks["快速狩猎"] = self._task("快速狩猎", {"狩猎场难度": "极难"})
        self.batch = SimpleNamespace(config={}, name=data.DAILY_BATCH, info={})
        children = lambda batch: [  # noqa: E731
            data.Child(key, self.tasks[key], key, key, "mail", "claim", bool(self.batch.config.get(key, True)))
            for key in ORDER
        ]
        for patch in (
            mock.patch.object(data, "task_by_name", lambda name: self.batch),
            mock.patch.object(data, "batch_children", children),
            mock.patch.object(data, "done_today", lambda name: False),
            mock.patch.object(data, "last_run", lambda name: None),
            mock.patch.object(data, "recent_days", lambda name: [None] * 7),
            mock.patch.object(clone_flow, "available", lambda: False),
            mock.patch.object(actions, "can_start", lambda: True),
            mock.patch.object(og, "app", SimpleNamespace(tr=lambda text: text), create=True),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.page = home.HomePage(lambda *_a: None, lambda *_a: None)
        self.addCleanup(self.page.deleteLater)

    def test_one_row_one_switch_for_every_item(self):
        # Leo 12-03 「結算裡面的不要給各自關了 沒意義 而且沒有全開 就不能點一鍵了」.
        self.page.select("每日结算")
        self.assertIn("每日结算", self.page._rows)
        for key in data.SETTLE_PARTS:
            self.assertNotIn(key, self.page._rows)
        self.page.pane.include.setChecked(False)
        self.assertTrue(all(self.batch.config[key] is False for key in data.SETTLE_PARTS))
        self.page.pane.include.setChecked(True)
        self.assertTrue(all(self.batch.config[key] is True for key in data.SETTLE_PARTS))

    def test_an_item_asked_for_opens_the_card_with_its_settings(self):
        self.page.select("快速狩猎")
        self.assertEqual("每日结算", self.page._selected)
        self.assertIs(self.page.form, self.page.pane.forms["快速狩猎"])

    def test_run_once_runs_all_its_items(self):
        from src.ui.shell import actions
        from src.utils import scheduled_start

        self.batch.config["领取任务奖励"] = False
        self.page.select("每日结算")
        self.addCleanup(scheduled_start.set_run_tasks, None)
        with mock.patch.object(actions, "start", return_value=True) as start:
            self.page._rows["每日结算"].play.click()
        start.assert_called_once()
        self.assertEqual(list(data.SETTLE_PARTS), scheduled_start.take_run_tasks())
        # Refused (another run going): nothing left for the next run.
        with mock.patch.object(actions, "start", return_value=False):
            self.page._rows["每日结算"].play.click()
        self.assertIsNone(scheduled_start.take_run_tasks())


class GuildCardTest(unittest.TestCase):
    """Leo 12-03 「把工會簽到拆出來一個小卡 預設打開」「不要跑在裡面每日結算
    裡面 因為他們是不同東西」: the card signs in at the guild and, since
    12-29 (「那就把進小屋加進日常裡面」), opens 我的小屋 once."""

    def test_saved_switches_from_before_become_guild_only(self):
        from src.tasks.BaseBD2Task import BaseBD2Task
        from src.tasks.DailyTask import DailyTask

        task = DailyTask.__new__(DailyTask)
        task.config = {"执行公会签到": False, "执行一键收菜": True, "执行游戏内容奖励": True}
        with mock.patch.object(BaseBD2Task, "load_config", lambda self: None):
            DailyTask.load_config(task)
        self.assertEqual(
            {
                "执行公会签到": True,
                "执行我的小屋": True,
                "执行一键收菜": False,
                "执行游戏内容奖励": False,
            },
            task.config,
        )

    def test_guild_is_its_own_card_on_by_default(self):
        self.assertEqual("公会签到", data.CHILD_META["公会、小屋、酒馆"][0])
        self.assertNotIn("公会、小屋、酒馆", data.SETTLE_PARTS)
        self.assertNotIn("领取常客圣石", data.SETTLE_PARTS)
        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN, DailyBatchTask

        keys = [child.config_key for child in DAILY_BATCH_CHILDREN]
        self.assertNotIn("领取常客圣石", keys)
        self.assertEqual(["快速狩猎", "公会、小屋、酒馆"], keys[:2])
        task = DailyBatchTask.__new__(DailyBatchTask)
        task._slot_ticks = None
        task.config = {}
        self.assertTrue(task._ticked("公会、小屋、酒馆"))


def _ts(day: str) -> float:
    # 12:00 Beijing on that day: inside its game day.
    return datetime.fromisoformat(f"{day}T04:00:00").replace(tzinfo=timezone.utc).timestamp()


class VoteEventOverTest(unittest.TestCase):
    def test_missing_icon_hides_the_card_only_late_in_the_event(self):
        from src.tasks.RewardClaimTasks import note_vote_entry, vote_event_over

        config = {}
        for day in ("2026-12-10", "2026-12-11", "2026-12-12"):
            note_vote_entry(config, False, _ts(day))
        self.assertFalse(vote_event_over(config, _ts("2026-12-12")))  # a popup, early on
        note_vote_entry(config, True, _ts("2026-12-26"))
        self.assertEqual("", config["_人气投票没入口的日子"])
        note_vote_entry(config, False, _ts("2026-12-30"))
        self.assertFalse(vote_event_over(config, _ts("2026-12-30")))
        note_vote_entry(config, False, _ts("2026-12-30"))  # same day twice: one day
        self.assertFalse(vote_event_over(config, _ts("2026-12-30")))
        note_vote_entry(config, False, _ts("2026-12-31"))
        self.assertTrue(vote_event_over(config, _ts("2026-12-31")))

    def test_gone_for_everybody_from_2027_01_01(self):
        # Leo 2027-01-01 「今天人氣投票沒了 可以關掉了」.
        from src.tasks.RewardClaimTasks import vote_event_over

        self.assertFalse(vote_event_over({}, _ts("2026-12-31")))
        self.assertTrue(vote_event_over({}, _ts("2027-01-01")))

    def test_an_ended_vote_is_not_named_as_left_out(self):
        from src.tasks.DailyBatchTask import DailyBatchTask

        for slot in (None, {"领取邮件"}):
            for over in (True, False):
                with self.subTest(slot=slot, over=over):
                    task = DailyBatchTask.__new__(DailyBatchTask)
                    task.config = {"领取人气投票": True}
                    task._slot_ticks = slot
                    lines = []
                    task.log_info = lines.append
                    with mock.patch.object(DailyBatchTask, "_vote_over", return_value=over):
                        task._log_left_out(["领取人气投票", "领取活动奖励"])
                    self.assertIn("领取活动奖励", "".join(lines))
                    self.assertEqual(not over, "人气投票" in "".join(lines))

    def test_ended_event_is_not_shown_nor_run(self):
        from src.tasks.DailyBatchTask import DailyBatchTask

        ended = SimpleNamespace(name="领取人气投票", event_over=lambda: True)
        with (
            mock.patch.object(data, "onetime_tasks", lambda: [ended]),
            mock.patch.object(data, "CHILD_META", data.CHILD_META),
        ):
            batch = SimpleNamespace(
                config={},
                child_tasks=(SimpleNamespace(config_key="领取人气投票", task_class=SimpleNamespace),),
            )
            # type(candidate) is child.task_class: match the stand-in's class.
            batch.child_tasks[0].task_class = SimpleNamespace
            self.assertEqual([], data.batch_children(batch))
        task = DailyBatchTask.__new__(DailyBatchTask)
        task.config = {"领取人气投票": True}
        task._slot_ticks = None
        with mock.patch.object(DailyBatchTask, "_vote_over", lambda self: True):
            self.assertFalse(task._ticked("领取人气投票"))
        with mock.patch.object(DailyBatchTask, "_vote_over", lambda self: False):
            self.assertTrue(task._ticked("领取人气投票"))


class SettleOneSwitchTest(unittest.TestCase):
    def test_an_item_off_alone_still_runs_with_the_card(self):
        from src.tasks.DailyBatchTask import SETTLE_CHILD_KEYS, DailyBatchTask

        self.assertEqual(data.SETTLE_PARTS, SETTLE_CHILD_KEYS)
        task = DailyBatchTask.__new__(DailyBatchTask)
        task._slot_ticks = None
        task.config = {"领取任务奖励": False, "跑商": False}
        self.assertTrue(task._ticked("领取任务奖励"))  # old config: lone off
        self.assertFalse(task._ticked("跑商"))
        task.config = {key: False for key in SETTLE_CHILD_KEYS}
        self.assertFalse(task._ticked("快速狩猎"))
        task._slot_ticks = ["领取任务奖励", "跑商"]  # an old 定时启动 list
        self.assertTrue(task._ticked("快速狩猎"))
        task._slot_ticks = ["跑商"]
        self.assertFalse(task._ticked("领取任务奖励"))


if __name__ == "__main__":
    unittest.main()
