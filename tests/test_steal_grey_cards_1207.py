"""每周偷窃 「天赋技能里没有偷窃卡」 with steal cards there (player 2026-12-07).

Player v0.5.27, 简中, game 1920x1080 windowed: 第6章魔塔见习魔法师 and
第7章悠闲的渡船船夫 logged 「天赋技能里没有偷窃卡」, the 船夫 right after
按偷窃卡 → 按偷窃 (so a steal card and its popup were there), and 偷窃次数
stayed 0.  罗戴夫征税官's three grey 「6天」 cards (his last frame) were read as
done.  The panel was judged by 选择 under each card and 「偷」 in its word only,
and a steal counted only when the ~0.8 s gold banner was read or the card
showed its time on ONE look right after.

Covered here (each failed before the fix):
- a card is placed by any word of its column (time, talent word, 选择, level):
  grey cards with only 「6天」 read are used steal cards;
- a time that lost its digit (「天」, live 1080 read of 4K 简中 frames) is a time;
- 「俞窃」「愉窃」「箭窃」 (live 1080 frames read blurred/scaled, diag
  steal-1080-1207 reread) are steal cards; a word that is neither steal nor
  砍价 is pressed after the known cards and its popup decides;
- a look that sees the panel title but no card is not 「no steal card」, and
  the row is read only once it stops changing (live 4K 桌面分身 1920x1080,
  diag steal-1080-1207/anim: the title shows 110-260 ms after F, the cards
  fade in until 350-510 ms; every F had 3-5 frames with title and no card);
- no banner read: the card's time decides, looked for a little while.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks.steal import panel as screen
from src.tasks.steal import runner as steal_runner
from src.tasks.steal.runner import NpcOutcome
from src.utils import npc_panel
from tests.test_steal import Scripted, cn, fake_clock, make_runner, target

# Live 1080p 简中 boxes (diag steal-1080-1207 c8d5bf1a, 4K 桌面分身 at
# 1920x1080, 2026-12-07): 魔塔见习魔法师's three grey 「6天」 cards.
LIVE_GREY = cn(
    (169, 699, "天赋技能"),
    (188, 910, "6天"), (188, 930, "偷窃"), (313, 910, "6天"), (314, 932, "偷窃"), (437, 910, "6天"), (437, 932, "偷窃"),
    (188, 955, "选择"), (313, 955, "选择"), (436, 955, "选择"),
    (189, 1000, "传说"), (313, 1000, "传说"), (434, 999, "达人"),
)


def without(boxes, *texts):
    return [box for box in boxes if box.text not in texts]


class GreyCardPanelTest(unittest.TestCase):
    def test_live_grey_cards_are_done(self):
        panel = screen.read_panel(LIVE_GREY)
        self.assertEqual(["6天"] * 3, [card.cooldown for card in panel.cards])
        self.assertTrue(panel.has_steal)
        self.assertEqual((), panel.usable)
        self.assertEqual((), panel.unread)

    def test_grey_cards_with_only_their_time_read_are_done(self):
        # Neither 选择 nor 偷窃 read on the grey cards: before, no card at all.
        for lost in (("选择", "偷窃"), ("选择", "偷窃", "传说", "达人"), ("选择",)):
            panel = screen.read_panel(without(LIVE_GREY, *lost))
            self.assertEqual(3, len(panel.cards), lost)
            self.assertTrue(panel.has_steal, lost)
            self.assertEqual((), panel.usable, lost)
            self.assertEqual((), panel.unread, lost)

    def test_time_without_its_digit(self):
        # Live 4K 简中 c7_all_used read at 1080: the middle 「1天」 came as 「天」.
        boxes = cn(
            (169, 699, "天赋技能"), (192, 910, "1天"), (318, 910, "天"), (438, 910, "1天"),
            (189, 932, "偷窃"), (313, 931, "偷窃"), (436, 930, "偷窃"),
            (188, 954, "选择"), (312, 954, "选择"), (436, 954, "选择"),
        )
        panel = screen.read_panel(boxes)
        self.assertEqual(["1天", "天", "1天"], [card.cooldown for card in panel.cards])
        self.assertEqual((), panel.usable)
        self.assertEqual((), panel.unread)

    def test_misread_steal_glyph_on_free_cards(self):
        free = without(LIVE_GREY, "6天", "偷窃")
        for word in ("俞窃", "愉窃", "箭窃"):
            panel = screen.read_panel(free + cn((188, 930, word), (313, 931, "偷窃"), (437, 931, "偷窃")))
            self.assertEqual(3, len(panel.usable), word)

    def test_word_that_is_neither_steal_nor_bargain_is_pressed_last(self):
        panel = screen.read_panel(without(LIVE_GREY, "6天", "偷窃") + cn((188, 930, "俞穷"), (313, 931, "偷窃")))
        self.assertEqual([313], [round(card.x) for card in panel.usable])
        self.assertEqual([188, 436], [round(card.x) for card in panel.unread])  # 436: only 选择 read

    def test_bargain_only_still_has_no_steal_card(self):
        panel = screen.read_panel(cn((169, 699, "天赋技能"), (188, 929, "讨价还价"), (189, 954, "选择"), (189, 998, "传说")))
        self.assertTrue(panel.shown)
        self.assertFalse(panel.has_steal)
        self.assertEqual((), panel.unread)

    def test_field_noise_places_no_card(self):
        boxes = cn((662, 806, "水"), (613, 852, "福"), (486, 973, "5"), (739, 779, "D"))
        panel = screen.read_panel(boxes)
        self.assertEqual((), panel.cards)
        self.assertFalse(panel.shown)

    def test_npc_panel_safety_net_sees_grey_cards(self):
        texts = [box.text for box in without(LIVE_GREY, "选择", "偷窃", "传说", "达人")]
        self.assertTrue(npc_panel.talent_panel_shown(texts))
        self.assertFalse(npc_panel.talent_panel_shown(["6天", "偷窃"]))  # no title: not the panel


class GreyScripted(Scripted):
    """Grey used cards read with their time only; the gold banner never reads;
    after F and after each steal the title reads ``late`` looks before the
    cards; a used card shows its time ``time_late`` looks after the steal."""

    def __init__(self, cards, *, late=0, time_late=0, banner=False, fade=False, **kwargs):
        super().__init__(cards, **kwargs)
        self.fade = fade  # after F the cards come one more per look (fade-in)
        self.fading = None
        self.late = late
        self.time_late = time_late
        self.show_banner = banner
        self.title_only = 0
        self.fresh_used = {}

    def boxes(self):
        if not self.show_banner:
            self.banner = 0
        if not self.panel_open:
            return super().boxes()
        rows = [(1140, 330, "好奇的青年"), (170, 700, "天赋技能")]
        if self.title_only > 0:
            self.title_only -= 1
        else:
            cards = self.cards
            if self.fading is not None:
                self.fading += 1
                cards = self.cards[: self.fading]
                if self.fading >= len(self.cards):
                    self.fading = None
            for card in cards:
                waiting = self.fresh_used.get(card["x"], 0)
                if card["used"] and waiting <= 0:
                    rows.append((card["x"], 909, "6天"))  # grey: only its time reads
                    continue
                if waiting > 0:
                    self.fresh_used[card["x"]] = waiting - 1
                rows += [(card["x"], 929, card["label"]), (card["x"], 955, "选择")]
        rows += [row for row in self._popup_rows()]
        return [SimpleNamespace(name=text, x=x - 20, y=y - 10, width=40, height=20) for x, y, text in rows]

    def _popup_rows(self):
        if self.popup_for is not None:
            return [(960, 390, "好奇的青年拥有物清单"), (960, 428, "偷窃成功机率100%"), (819, 679, "取消"), (1052, 679, "偷窃4")]
        return []

    def key(self, key):
        opening = key == "F" and not self.panel_open
        super().key(key)
        if opening:
            self.title_only = self.late
            self.fading = 0 if self.fade else None

    def click(self, x, y):
        before = self.steals
        super().click(x, y)
        if self.steals > before:
            self.title_only = self.late
            for card in self.cards:
                if card["used"] and card["x"] not in self.fresh_used:
                    self.fresh_used[card["x"]] = self.time_late


class GreyLoopTest(unittest.TestCase):
    def run_npc(self, scripted):
        runner = make_runner(scripted)
        outcome = NpcOutcome(target("好奇青年"))
        with mock.patch.object(steal_runner, "monotonic", fake_clock()):
            self.assertTrue(runner.open_panel(target("好奇青年")))
            runner.steal_all(target("好奇青年"), outcome)
            runner.close_panel()
        return outcome

    def test_all_grey_is_done_not_no_steal_card(self):
        scripted = GreyScripted([(189, "偷窃", True), (313, "偷窃", True), (437, "偷窃", True)])
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual([], scripted.clicks)

    def test_title_before_cards_is_looked_at_again(self):
        scripted = GreyScripted([(189, "偷窃", True), (313, "偷窃", True), (437, "偷窃", False)], late=2)
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(1, scripted.steals)

    def test_steal_without_banner_counts_by_the_card_time(self):
        # 渡船船夫: two grey, one free; the banner never read, the card greys a
        # moment after the popup goes, the title shows before the cards again.
        scripted = GreyScripted(
            [(189, "偷窃", True), (313, "偷窃", True), (437, "偷窃", False)], late=1, time_late=2
        )
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(1, outcome.stolen)
        self.assertEqual(1, scripted.steals)

    def test_cards_fading_in_one_by_one_are_not_judged_early(self):
        # Live anim frames: the row fills in over ~200 ms.  The first card
        # alone (used) must not make the NPC 「done」 with a free card coming.
        scripted = GreyScripted([(189, "偷窃", True), (313, "偷窃", True), (437, "偷窃", False)], late=1, fade=True)
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(1, scripted.steals)

    def test_half_faded_steal_word_read_wrong(self):
        # Live anim: a half-faded 「偷窃」 read 「愉窃」 4 times in 10.
        scripted = GreyScripted([(189, "愉窃", False), (313, "偷窃", True), (437, "偷窃", True)])
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(1, scripted.steals)

    def test_no_card_read_at_all_says_so(self):
        scripted = GreyScripted([(189, "偷窃", True)], late=10_000)
        outcome = self.run_npc(scripted)
        self.assertFalse(outcome.ok)
        self.assertNotIn("没有偷窃卡", outcome.why)
        self.assertIn("一张卡都没读到", outcome.why)


if __name__ == "__main__":
    unittest.main()
