import gettext
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.ui.shell import guide_page
from src.ui.shell.guide_page import GuidePage, GuidePicture
from src.ui.shell.sidebar import Sidebar

CATALOG_ROOT = Path(__file__).resolve().parents[1] / "i18n"
PICTURES = ("skills", "battle_button", "battle_dialog")
SOURCE = Path(guide_page.__file__).read_text(encoding="utf-8")


class _Item:
    def __init__(self):
        self.badge = ""
        self.kind = ""

    def set_badge(self, text, kind=""):
        self.badge = text
        self.kind = kind


class GuidePageTest(unittest.TestCase):
    """Leo 2026-10-05: a picture guide in the sidebar for new players."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.mkdtemp()
        patcher = mock.patch.object(guide_page, "SEEN_FILE", Path(folder) / "ui_guide.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sidebar_lists_the_guide_above_settings(self):
        keys = [row[0] for row in Sidebar.PAGES if row]
        # Leo 2026-10-22: 使用说明 first of these; 2026-12-22 「回報問題要放回側邊欄」.
        self.assertEqual(["guide", "problem", "settings"], keys[-3:])

    def test_topics_wechat_first_and_the_clone_guide_last(self):
        # Leo 2026-10-22: the 微信通知 steps on top; 2026-12-22 the 桌面分身
        # page is one of the topics.
        page = GuidePage()
        self.assertEqual(["wechat", "start", "map", "clone"], list(page.panels))
        self.assertEqual("wechat", page.topic())
        page.close()

    def test_topics_turn_left_and_right_without_scrolling(self):
        # Leo 2026-10-22 「不要下拉 每個卡片左右切」.
        from src.ui.shell import clone_guide_page

        found = clone_guide_page.checks(
            supported=True, removed=False, ready=True, service="ok",
            microsoft=False, account="PC\\leo", hello_only=False,
        )
        patcher = mock.patch.object(clone_guide_page, "this_pc", lambda: found)
        patcher.start()
        self.addCleanup(patcher.stop)
        page = GuidePage()
        page.resize(1134, 876)
        page.show()
        for key in ("wechat", "start", "map", "clone"):
            self.app.processEvents()
            self.assertEqual(key, page.topic())
            self.assertEqual(key, page.tabs.value())
            shown = [name for name, panel in page.panels.items() if panel.isVisible()]
            self.assertEqual([key], shown)
            self.assertEqual(0, page.verticalScrollBar().maximum())
            page.go(1)
        self.assertEqual("clone", page.topic())  # the last one stays
        page.go(-1)
        self.assertEqual("map", page.topic())
        page.show_topic("clone")
        self.assertEqual("clone", page.topic())
        page.close()

    def test_every_picture_exists_and_loads(self):
        for name in PICTURES:
            with self.subTest(name=name):
                self.assertTrue(Path(guide_page.picture_path(name)).exists())
                self.assertTrue(GuidePicture(name, 300).has_picture())

    def test_badge_always_says_must_read(self):
        # Leo 2026-10-09: always marked 必看 (it used to go once opened).
        sidebar = SimpleNamespace(items={"guide": _Item()})
        navigated = []
        page = GuidePage(navigated.append, sidebar)
        self.assertEqual("必看", sidebar.items["guide"].badge)
        # Leo 2026-10-22: in the soft rose, not the plain grey chip.
        self.assertEqual("must", sidebar.items["guide"].kind)
        page.show()
        self.app.processEvents()
        self.assertEqual("必看", sidebar.items["guide"].badge)
        self.assertTrue(guide_page.seen())
        GuidePage(navigated.append, sidebar)
        self.assertEqual("必看", sidebar.items["guide"].badge)
        page.close()

    def test_settings_buttons_open_their_pages(self):
        navigated = []
        page = GuidePage(navigated.append)
        page._go("trade")
        self.assertEqual(["trade"], navigated)

    def test_guide_text_is_translated(self):
        # Every quoted Chinese line in the page has an English entry.
        import re

        catalog = gettext.translation("ok", CATALOG_ROOT, languages=["en_US"])
        texts = set(re.findall(r'"([^"\n]*[一-鿿][^"\n]*)"', SOURCE))
        texts = {text for text in texts if not text[:1].isascii()}  # docstrings
        missing = [text for text in texts if catalog.gettext(text) == text]
        self.assertEqual([], sorted(missing))

    def test_no_minimap_card(self):
        # Leo 2026-12-07 「把說明裡的 把地圖縮小那條移除」: the tool switches an
        # enlarged minimap back itself (ensure_small_minimap) before it needs
        # the ≡ button, so the player is not asked to.
        self.assertNotIn("保持小地图", SOURCE)
        self.assertNotIn("minimap_small", SOURCE)
        self.assertIn("四个技能放同一组", SOURCE)

    def test_map_topic_asks_for_a_cleared_story_and_open_circles(self):
        # Leo 2026-12-24 「跑圖的使用說明多一條:使用本功能建議須通關，且手動開啟
        # 所有傳送陣，否則高機率報錯」, in every interface language.  Put more
        # plainly with his go on 2027-01-02.
        from src.ui.traditional import to_traditional

        line = "用这个功能前，建议先通关，并手动开启所有传送阵，否则很容易出错"
        self.assertIn(f'"{line}"', SOURCE)
        self.assertLess(SOURCE.index("def _build_map"), SOURCE.index(line))
        self.assertLess(SOURCE.index(line), SOURCE.index("四个技能放同一组"))
        self.assertEqual(
            "用這個功能前，建議先通關，並手動開啟所有傳送陣，否則很容易出錯", to_traditional(line)
        )
        for lang in ("en_US", "ja_JP", "ko_KR"):
            with self.subTest(lang=lang):
                catalog = gettext.translation("ok", CATALOG_ROOT, languages=[lang])
                self.assertNotEqual(line, catalog.gettext(line))

    def test_map_skills_card_says_where_the_cooking_skill_goes(self):
        # Leo 2026-11-28: 跑商 kept failing with no cooking skill on the
        # bottom-right bar; the 跑图 skills card now says to put it there.
        from src.ui.traditional import to_traditional

        line = "跑商要做料理：料理技能也要放在右下角（哪一组、哪一格都可以）"
        self.assertIn(f'"{line}"', SOURCE)
        self.assertLess(SOURCE.index("四个技能放同一组"), SOURCE.index(line))
        self.assertLess(SOURCE.index(line), SOURCE.index("战场角色设置"))
        self.assertEqual(
            "跑商要做料理：料理技能也要放在右下角（哪一組、哪一格都可以）",
            to_traditional(line),
        )
        for lang in ("en_US", "ja_JP", "ko_KR"):
            with self.subTest(lang=lang):
                catalog = gettext.translation("ok", CATALOG_ROOT, languages=[lang])
                self.assertNotEqual(line, catalog.gettext(line))


if __name__ == "__main__":
    unittest.main()
