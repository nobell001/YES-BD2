"""ListEnd: a list is at its end only after two scrolls in a row left its text
unchanged, so one dropped wheel event is tried again (Codex on PR #722)."""

import unittest

from src.utils.list_end import STILL_SCROLLS_AT_END, ListEnd


class ListEndTest(unittest.TestCase):
    def test_one_unchanged_read_is_not_the_end(self):
        end = ListEnd("火之洞穴 水之洞穴")
        self.assertFalse(end.reached("火之洞穴 水之洞穴"))  # wheel dropped
        self.assertTrue(end.reached("火之洞穴 水之洞穴"))
        self.assertEqual(2, STILL_SCROLLS_AT_END)

    def test_a_move_resets_the_count(self):
        end = ListEnd("a")
        self.assertFalse(end.reached("a"))
        self.assertFalse(end.reached("b"))  # it moved after all
        self.assertFalse(end.reached("b"))
        self.assertTrue(end.reached("b"))

    def test_first_read_with_no_text_before(self):
        end = ListEnd()
        self.assertFalse(end.reached("狩獵場 哥布林遺跡"))
        self.assertFalse(end.reached("狩獵場 哥布林遺跡"))
        self.assertTrue(end.reached("狩獵場 哥布林遺跡"))


if __name__ == "__main__":
    unittest.main()
