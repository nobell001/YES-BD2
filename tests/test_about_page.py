import gettext
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QWidget

from src.ui import quest_theme
from src.ui.shell import about_page, update_notes
from src.ui.shell.about_page import (
    CREDITS,
    NOTICE,
    AboutHero,
    CreditsDialog,
    LegalCard,
    LinksCard,
    NotesDialog,
    souseha_url,
)
from src.ui.shell.widgets import Text

CATALOG_ROOT = Path(__file__).resolve().parents[1] / "i18n"


class _FakeUpdateCard(QWidget):
    update_available_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.checks = 0

    def check_for_updates(self):
        self.checks += 1


class _FakeCombo:
    def __init__(self, text):
        self.text = text

    def currentText(self):
        return self.text


class _NotesUpdateCard(_FakeUpdateCard):
    """The parts of ok's UpdateCard that show release notes."""

    def __init__(self):
        super().__init__()
        self.current_version = "v0.1.18"
        self.version_combo = _FakeCombo("v0.1.18")
        self.notes_edit = QWidget(self)

    def _set_notes(self, text):
        self.notes_edit.setVisible(bool(text))


class _FakeItem(QObject):
    def __init__(self):
        super().__init__()
        self.badge = ""

    def set_badge(self, text, kind=""):
        self.badge = text


class AboutPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        # The offscreen platform has no fonts at all on the Windows runner:
        # empty boxes would be measured instead of letters.
        quest_theme.apply_app_font("zh_CN")

    def test_credits_name_what_the_tool_uses(self):
        # Leo (2026-10-05): BetterGI, souseha's 图鉴 and 時樂淵's 跑商 sheet.
        names = {credit.name for credit in CREDITS}
        for name in ("ok-bd2", "ok-script", "BetterGI", "ChildStream", "MaaBD2", "BD2DB 图鉴"):
            self.assertIn(name, names)
        sheet = next(credit for credit in CREDITS if credit.name == "跑商售卖物品表")
        self.assertIn("時樂淵", sheet.who)
        self.assertEqual(sheet.url, "https://space.bilibili.com/14949646")

    def test_souseha_opens_in_the_ui_language(self):
        self.assertEqual(souseha_url("zh_TW"), "https://browndust2-db.souseha.com/tw/")
        self.assertEqual(souseha_url("zh_CN"), "https://browndust2-db.souseha.com/cn/")
        self.assertEqual(souseha_url("en_US"), "https://browndust2-db.souseha.com/en/")
        self.assertEqual(souseha_url("ja_JP"), "https://browndust2-db.souseha.com/ja/")
        self.assertEqual(souseha_url("ko_KR"), "https://browndust2-db.souseha.com/ko/")
        self.assertEqual(souseha_url("fr_FR"), "https://browndust2-db.souseha.com/")

    def test_notice_and_credits_follow_every_language(self):
        texts = list(NOTICE) + [credit.what for credit in CREDITS]
        texts += ["关于", "版本、更新和致谢", "使用须知", "致谢（参考或使用了这些项目）"]
        texts += ["BD2DB 图鉴", "跑商售卖物品表", "思源黑体 Noto Sans", "版本 {version}"]
        texts += ["切换版本", "包含测试版", "检查更新", "BD2 自动日常"]
        for language in ("en_US", "ja_JP", "ko_KR"):
            catalog = gettext.translation("ok", CATALOG_ROOT, languages=[language])
            for text in texts:
                self.assertNotEqual(catalog.gettext(text), text, (language, text))

    def test_update_controls_move_to_the_new_page(self):
        card = _FakeUpdateCard()
        window = SimpleNamespace(about_tab=SimpleNamespace(update_card=card))
        item = _FakeItem()
        sidebar = SimpleNamespace(items={"settings": item})
        page = AboutHero(window, sidebar)
        self.assertIs(page.update_card, card)
        self.assertTrue(page.isAncestorOf(card))
        page.check_for_updates()
        self.assertEqual(card.checks, 1)
        card.update_available_changed.emit(True)
        self.assertTrue(item.badge)
        self.assertTrue(page.update_chip.text())
        self.assertFalse(page.update_chip.isHidden())
        card.update_available_changed.emit(False)
        self.assertEqual(item.badge, "")

    def _notes_file(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "update_notes.json"
        path.write_text(
            json.dumps(
                {
                    "versions": [
                        {"version": "v0.1.18", "notes": [f"改动{i}" for i in range(65)]},
                        {"version": "v0.1.17", "notes": ["甲"]},
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return path

    def test_update_notes_show_once_scroll_and_list_every_line(self):
        # Leo 2026-10-10: 「更新內容 要可以滾動 然後每行前面要有 小圓點 不要重複」
        path = self._notes_file()
        card = _NotesUpdateCard()
        window = SimpleNamespace(about_tab=SimpleNamespace(update_card=card))
        change = SimpleNamespace(
            from_version="v0.1.17", to_version="v0.1.18", content="\n".join("abcdefghij")
        )
        with mock.patch.object(update_notes, "NOTES_FILE", path), mock.patch(
            "ok.ui.qt.util.pyappify_startup.get_startup_version_change", return_value=change
        ):
            page = AboutHero(window)
        page.resize(1200, 900)
        page.show()
        self.app.processEvents()
        box = NotesDialog(*page.notes())
        self.addCleanup(box.close)
        box.resize(1200, 900)
        box.show()
        self.app.processEvents()
        self.assertEqual("v0.1.17 → v0.1.18", box.sub.text())
        self.assertEqual(65, len(box.rows))
        self.assertEqual("改动0", box.rows[0].text())
        # every line has its own dot; the list scrolls inside a fixed height
        dots = [label for label in box.findChildren(Text) if label.text() == "•"]
        self.assertEqual(65, len(dots))
        self.assertLessEqual(box.scroll.height(), box.MAX_LIST_HEIGHT)
        self.assertGreater(box.scroll.verticalScrollBar().maximum(), 0)

        # Checking for updates lands its notes in the same box, not a second list.
        card.version_combo.text = "v0.1.19"
        card._set_notes("• 新一\n• 新二")
        self.assertFalse(card.notes_edit.isVisible())
        self.assertEqual(("v0.1.18 → v0.1.19", ["新一", "新二"]), page.notes())
        card.version_combo.text = "v0.1.17"
        card._set_notes("• 甲")
        self.assertEqual("v0.1.18 → v0.1.17", page.notes()[0])
        self.assertEqual(65, len(page.notes()[1]))
        card._set_notes("")
        self.assertEqual("v0.1.17 → v0.1.18", page.notes()[0])
        page.close()

    def test_a_note_shows_what_changed_over_how(self):
        box = NotesDialog("v0.5.69", ["报表直接标出结果：以前要读文字。", "修正卡住的问题。"])
        self.addCleanup(box.close)
        self.assertEqual(1, len(box.heads))
        self.assertEqual("报表直接标出结果", box.heads[0].text())
        self.assertEqual(["以前要读文字。", "修正卡住的问题。"], [row.text() for row in box.rows])

    def test_a_note_about_a_place_in_the_game_shows_it(self):
        # Leo 2027-01-01: 「能夠用個遊戲中的截圖指出來 比較好看」
        line = "活动剧情自动看完：跑活动战斗时，有新剧情会先看完并领奖励。默认打开，可在活动战斗的设置里关掉「自动过剧情」。"
        for locale, name in (
            ("zh_CN", "update_event_story_cn.jpg"),
            ("en_US", "update_event_story_cn.jpg"),
            ("zh_TW", "update_event_story_tw.jpg"),
        ):
            with mock.patch("src.ui.shell.about_page._locale", return_value=locale):
                plain = NotesDialog("v0.6.30", ["修正卡住的问题。"])
                box = NotesDialog("v0.6.30", ["修正卡住的问题。", line])
            self.addCleanup(plain.close)
            self.addCleanup(box.close)
            self.assertEqual([], plain.pictures)
            self.assertEqual([name], [Path(one._path).name for one in box.pictures])
            self.assertGreater(box.scroll.height(), plain.scroll.height() + 200)

    def test_a_note_whose_picture_is_missing_still_shows(self):
        with mock.patch.object(
            update_notes, "PICTURES", (("自动过剧情", "no.jpg", "no.jpg"),)
        ):
            box = NotesDialog("v0.6.30", ["自动过剧情"])
        self.addCleanup(box.close)
        self.assertEqual([], box.pictures)
        self.assertEqual(1, len(box.rows))

    def test_every_note_picture_is_shipped(self):
        from src.ui.shell.guide_page import picture_path

        for _words, *names in update_notes.PICTURES:
            for name in names:
                self.assertTrue(Path(picture_path(name)).is_file(), name)

    def test_a_measure_queued_before_closing_does_nothing(self):
        import shiboken6

        box = NotesDialog("v0.5.69", ["修正卡住的问题。"])
        self.addCleanup(box.close)
        shiboken6.delete(box.scroll)
        box._place()

    def test_without_an_update_the_box_shows_this_version(self):
        path = self._notes_file()
        card = _NotesUpdateCard()
        window = SimpleNamespace(about_tab=SimpleNamespace(update_card=card))
        with mock.patch.object(update_notes, "NOTES_FILE", path), mock.patch(
            "ok.ui.qt.util.pyappify_startup.get_startup_version_change", return_value=None
        ):
            page = AboutHero(window)
        self.assertEqual("v0.1.18", page.notes()[0])
        self.assertEqual(65, len(page.notes()[1]))

    def test_source_checkout_has_no_update_controls(self):
        page = AboutHero(SimpleNamespace(about_tab=None))
        self.assertIsNone(page.update_card)
        self.assertTrue(page.check_button.isHidden())
        self.assertEqual(about_page.PROJECT_URL, "https://github.com/nobell001/YES-BD2")
        dialog = CreditsDialog()
        self.addCleanup(dialog.close)
        self.assertEqual([credit.url for credit in CREDITS], [tile.url for tile in dialog.tiles])
        self.assertNotIn("", [tile.url for tile in dialog.tiles])
        with mock.patch.object(about_page, "open_url") as opened:
            dialog.tiles[0].click()
        opened.assert_called_once_with(CREDITS[0].url)

    def test_links_are_together_in_their_own_card(self):
        # Leo 2027-01-02 「github b站 愛發電 都不要放上面」「用個額外區塊 有icon 放一起」.
        from src.ui.shell import icons

        self.assertEqual("https://space.bilibili.com/141516781", about_page.BILIBILI_URL)
        self.assertEqual("https://afdian.com/a/Hooooooocha", about_page.AFDIAN_URL)
        card = LinksCard()
        self.addCleanup(card.close)
        urls = {
            "github": about_page.PROJECT_URL,
            "bilibili": about_page.BILIBILI_URL,
            "afdian": about_page.AFDIAN_URL,
        }
        self.assertEqual(urls, {name: tile.url for name, tile in card.tiles.items()})
        for name, tile in card.tiles.items():
            self.assertTrue((icons.ICON_DIR / f"{name}.svg").is_file(), name)
            with mock.patch.object(about_page, "open_url") as opened:
                tile.click()
            opened.assert_called_once_with(urls[name])

    def test_link_logo_and_name_share_one_middle(self):
        # Leo 2027-01-02 「圖示和字沒有水平對齊」; measured on the drawn tile.
        card = LinksCard()
        self.addCleanup(card.close)
        card.resize(900, card.sizeHint().height())
        card.show()
        QApplication.processEvents()
        for name, tile in card.tiles.items():
            image = tile.grab().toImage()
            ratio = image.devicePixelRatio()
            left = (tile.width() - tile.LOGO - tile.GAP - tile._words()) / 2
            start = left + tile.LOGO + tile.GAP / 2
            back = image.pixelColor(int(start * ratio), image.height() // 2)
            rows = [
                y
                for y in range(image.height())
                if any(
                    abs(image.pixelColor(x, y).lightness() - back.lightness()) > 60
                    for x in range(int(start * ratio), image.width() - 12)
                )
            ]
            middle = (rows[0] + rows[-1] + 1) / 2 / ratio
            self.assertAlmostEqual(tile.height() / 2, middle, delta=1.0, msg=name)

    def test_banner_has_no_links(self):
        page = AboutHero(SimpleNamespace(about_tab=None))
        self.addCleanup(page.close)
        words = {chip.text() for chip in page.findChildren(about_page.ChipButton)}
        self.assertTrue(words.isdisjoint({"GitHub", "B站首页", "爱发电"}), words)

    def test_link_without_a_url_is_left_out(self):
        with mock.patch.object(about_page, "BILIBILI_URL", ""):
            card = LinksCard()
        self.addCleanup(card.close)
        self.assertEqual(["github", "afdian"], list(card.tiles))

    def test_logos_are_filled_in_the_colour_asked_for(self):
        from PySide6.QtGui import QColor

        from src.ui.shell import icons

        for name in ("github", "bilibili", "afdian"):
            for alpha in (255, 128):
                drawn = icons.pixmap(name, QColor(255, 0, 0, alpha), 24).toImage()
                seen = [
                    drawn.pixelColor(x, y)
                    for x in range(drawn.width())
                    for y in range(drawn.height())
                ]
                strongest = max(seen, key=QColor.alpha)
                self.assertAlmostEqual(alpha, strongest.alpha(), delta=3, msg=name)
                self.assertGreater(strongest.red(), 250, name)

    def test_scam_notice_is_on_the_page(self):
        # Leo 2026-12-08 「多一個備註在稍微顯眼處」.
        card = LegalCard()
        self.assertEqual(about_page.SCAM_NOTICE, card.scam_text.text())
        for words in ("Github", "攻略网", "电商平台", "被骗", "中毒", "开源并永久免费"):
            self.assertIn(words, card.scam_text.text())
        for line in NOTICE:
            self.assertIn(line, card.notice_text.text())

    def test_scam_notice_keeps_leos_traditional_words(self):
        catalog = gettext.translation("ok", CATALOG_ROOT, languages=["zh_TW"])
        self.assertEqual(
            "如果你是從Github以外之來源獲得此程式(軟件)，包含但不限於任何攻略網和電商平台"
            "(如X魚，X多)，都是被騙，且您的電腦有可能會有中毒風險，請盡速刪除本程式(軟件)"
            "並從Github下載，此軟件開源並永久免費",
            catalog.gettext(about_page.SCAM_NOTICE),
        )
        for language in ("en_US", "ja_JP", "ko_KR"):
            catalog = gettext.translation("ok", CATALOG_ROOT, languages=[language])
            for text in (about_page.SCAM_NOTICE, "B站首页"):
                shown = catalog.gettext(text)
                self.assertNotEqual(shown, text, (language, text))
            self.assertIn("GitHub", catalog.gettext(about_page.SCAM_NOTICE), language)

    def test_ok_update_controls_sit_in_the_update_card(self):
        # Leo 2026-10-14 (方案 B): status by the 检查更新 button, 切换版本 below,
        # no greyed 「目前版本」 button.
        from ok.ui.qt.about.UpdateCard import UpdateCard

        launcher = SimpleNamespace(
            app_version="v0.1.34",
            get_version_list=lambda **_: [],
            is_greater_version=lambda a, b: a > b,
            calculate_update_notes=lambda *_: ["新"],
        )
        card = UpdateCard("v0.1.34", launcher)
        window = SimpleNamespace(about_tab=SimpleNamespace(update_card=card))
        page = AboutHero(window)
        page.resize(1200, 900)
        page.show()
        self.app.processEvents()
        self.assertTrue(page.isAncestorOf(card))
        self.assertFalse(card.isVisible())
        for widget in (card.version_combo, card.test_version_checkbox):
            self.assertTrue(page.version_strip.isAncestorOf(widget))
        self.assertFalse(page.status_text.isVisible())

        card._apply_versions((True, [{"version": "v0.1.35"}, {"version": "v0.1.34"}]))
        self.app.processEvents()
        self.assertTrue(page.update_chip.isVisible())
        self.assertTrue(page.apply_button.isVisible())
        self.assertEqual(card.update_button.text(), page.apply_button.text())
        self.assertTrue(card.version_combo.isVisible())
        with mock.patch.object(card, "update_to_selected_version") as update:
            card.update_button.clicked.disconnect()
            card.update_button.clicked.connect(update)
            page.apply_button.click()
        update.assert_called_once()
        card.version_combo.setCurrentIndex(1)
        self.app.processEvents()
        self.assertFalse(page.apply_button.isVisible())

        card._apply_versions((True, [{"version": "v0.1.34"}]))
        self.app.processEvents()
        self.assertEqual("ok", page.status_text.property("role"))
        self.assertTrue(page.status_text.isVisible())
        self.assertTrue(page.status_icon.isVisible())
        self.assertFalse(page.error_text.isVisible())

        card._apply_versions((False, "boom"))
        self.app.processEvents()
        self.assertTrue(page.error_text.isVisible())
        self.assertIn("boom", page.error_text.text())
        self.assertFalse(page.status_text.isVisible())
        self.assertFalse(page.status_icon.isVisible())
        page.close()


if __name__ == "__main__":
    unittest.main()
