"""回报到 GitHub (Leo 2026-12-15): a zip the player saves where they pick,
the folder with it selected, and a filled-in YES-BD2 new-issue page."""

import io
import logging
import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from src.tasks import problem_report
from src.ui.shell import problem_image
from src.utils import game_language, report_github
from tests.test_problem_image import record as summary_record
from tests.test_problem_report import Task


def setUpModule():
    # The picture is drawn with Qt fonts: a QApplication must exist.
    from PySide6.QtWidgets import QApplication

    global _APP
    _APP = QApplication.instance() or QApplication([])


def query(url: str) -> dict:
    parts = urlsplit(url)
    return {key: value[0] for key, value in parse_qs(parts.query).items()}


class Saved(unittest.TestCase):
    """A real saved 问题摘要 record, like the page shows."""

    def setUp(self):
        game_language.reset()
        self.addCleanup(game_language.reset)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        problem_report.set_root(str(Path(self.folder.name) / "reports"))
        problem_report.install_log_ring()
        log = logging.getLogger("ok")
        task = Task("广场女神像")
        with problem_report.run_scope(task) as scope:
            log.info("广场女神像：开始")
            log.warning("C:" + r"\Users\小明\AppData 没读到 「星光小队」")
            problem_report.note_problem(task, "fail")
            scope.result = False
        [self.record] = problem_report.records()
        self.logs = Path(self.folder.name) / "logs"
        self.logs.mkdir()
        self.out = Path(self.folder.name) / "out"
        self.out.mkdir()

    def tearDown(self):
        logging.getLogger("ok").removeHandler(problem_report._ring)
        problem_report._ring = None
        problem_report._drop()
        problem_report._last_written.clear()
        problem_report.set_root(None)

    def unpack(self, path: Path) -> dict:
        with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as archive:
            return {name: archive.read(name) for name in archive.namelist()}


class ZipTest(Saved):
    def test_zip_has_record_log_and_picture_without_user_name(self):
        path = self.out / "a.zip"
        self.assertTrue(report_github.save(self.record, path, logs=self.logs))
        files = self.unpack(path)
        self.assertEqual({"report.json", "log.txt", "问题摘要.png"}, {"report.json", "log.txt", "问题摘要.png"} & set(files))
        self.assertTrue(files["问题摘要.png"].startswith(b"\x89PNG"))
        everything = b"".join(files.values()).decode("utf-8", "replace")
        self.assertNotIn("小明", everything)  # public on GitHub: no user name
        self.assertIn("星光小队", files["log.txt"].decode("utf-8"))

    def test_crash_log_written_during_the_run_goes_in(self):
        crash = self.logs / "crash-20261215-1530.log"
        crash.write_text("Fatal Python error: Segmentation fault\n  File \"C:" + r"\Users\小明\x.py\"",
                         encoding="utf-8")
        moment = float(self.record["finished"])
        os.utime(crash, (moment, moment))
        empty = self.logs / "crash-20261215-1400.log"
        empty.write_text("", encoding="utf-8")
        os.utime(empty, (moment, moment))
        path = self.out / "a.zip"
        self.assertTrue(report_github.save(self.record, path, logs=self.logs))
        files = self.unpack(path)
        names = sorted(files)
        self.assertIn(f"logs/{crash.name}", names)
        self.assertNotIn(f"logs/{empty.name}", names)
        text = files[f"logs/{crash.name}"].decode("utf-8")
        self.assertIn("Segmentation fault", text)
        self.assertNotIn("小明", text)

    def test_crashed_run_takes_the_crash_log_it_names(self):
        # run_alive's record of a run the tool did not live to finish names it.
        crash = self.logs / "crash-20261214-0900.log"
        crash.write_text("Windows fatal exception: access violation", encoding="utf-8")
        os.utime(crash, (1.0, 1.0))  # written long before the record's times
        found = dict(self.record, problem=dict(self.record["problem"], crash_log=crash.name))
        self.assertEqual(crash.name, report_github.crash_file(found, self.logs)[0])

    def test_tool_logs_and_recent_crash_logs_go_in(self):
        # YES-BD2 #128: the player attached crash-*.log and ok-script.log by hand.
        (self.logs / "ok-bd2.log").write_text("INFO 跑图 C:" + r"\Users\小明\x" + "\n", encoding="utf-8")
        (self.logs / "ok-script.log").write_text("INFO ok\n", encoding="utf-8")
        (self.logs / "ok-bd2_error.log").write_text("", encoding="utf-8")  # empty: left out
        yesterday = self.logs / "ok-script.2026-12-14.log"  # before midnight
        yesterday.write_text("INFO 昨天\n", encoding="utf-8")
        older = self.logs / "ok-script.2026-12-01.log"
        older.write_text("INFO 两周前\n", encoding="utf-8")
        long_ago = time.time() - 14 * 86400
        os.utime(older, (long_ago, long_ago))
        recent = self.logs / "crash-20261215-092631.log"
        recent.write_text("Fatal Python error", encoding="utf-8")
        week_old = self.logs / "crash-20261208-090000.log"
        week_old.write_text("Fatal Python error", encoding="utf-8")
        old = time.time() - 7 * 86400
        os.utime(week_old, (old, old))
        path = self.out / "a.zip"
        self.assertTrue(report_github.save(self.record, path, logs=self.logs))
        files = self.unpack(path)
        names = sorted(files)
        self.assertIn("logs/ok-bd2.log", names)
        self.assertIn("logs/ok-script.log", names)
        self.assertNotIn("logs/ok-bd2_error.log", names)
        self.assertIn("logs/ok-script.2026-12-14.log", names)
        self.assertNotIn("logs/ok-script.2026-12-01.log", names)
        self.assertIn(f"logs/{recent.name}", names)  # any run picked carries it (#128)
        self.assertNotIn(f"logs/{week_old.name}", names)
        self.assertNotIn("小明", files["logs/ok-bd2.log"].decode("utf-8"))

    def test_big_log_keeps_its_end(self):
        big = self.logs / "ok-bd2.log"
        big.write_bytes(b"x" * (report_github.LOG_TAIL_BYTES + 1000) + "最后一行".encode("utf-8"))
        files = dict(report_github.recent_logs(self.logs))
        self.assertTrue(files["logs/ok-bd2.log"].endswith("最后一行"))
        self.assertLessEqual(len(files["logs/ok-bd2.log"].encode("utf-8")), report_github.LOG_TAIL_BYTES)

    def test_unwritable_place_says_no(self):
        self.assertFalse(report_github.save(self.record, self.out / "missing" / "a.zip", logs=self.logs))


class NameAndPageTest(unittest.TestCase):
    def setUp(self):
        game_language.reset()
        self.addCleanup(game_language.reset)

    def test_zip_name_simplified_and_traditional(self):
        found = summary_record()
        moment = time.strftime("%m%d-%H%M", time.localtime(found["finished"]))
        self.assertEqual(f"YES-BD2-回报-{moment}.zip", report_github.zip_name(found))
        found["problem"]["env"]["game_language"] = game_language.TRADITIONAL_LABEL
        self.assertEqual(f"YES-BD2-回報-{moment}.zip", report_github.zip_name(found))

    def test_issue_page_is_the_public_repo_with_title_and_body(self):
        found = summary_record()
        url = report_github.issue_url(found, "YES-BD2-回报-1215-1530.zip")
        self.assertTrue(url.startswith("https://github.com/nobell001/YES-BD2/issues/new?"))
        filled = query(url)
        self.assertEqual("停在：每周跑图 · 切换卡带找第 12 章 · 手动停止", filled["title"])
        body = filled["body"]
        self.assertIn("【YES-BD2 v0.1.11】一键完成日常", body)  # version
        self.assertIn("1467×824 窗口化", body)  # resolution
        self.assertIn("停在：每周跑图", body)  # step
        self.assertIn("YES-BD2-回报-1215-1530.zip", body)  # what to drag in

    def test_traditional_player_gets_traditional_page(self):
        found = summary_record()
        found["problem"]["env"]["game_language"] = game_language.TRADITIONAL_LABEL
        filled = query(report_github.issue_url(found, "x.zip"))
        self.assertTrue(filled["title"].startswith("停在：每週跑圖"), filled["title"])
        self.assertIn("請把剛儲存的 **x.zip** 拖到這個框裡", filled["body"])
        self.assertNotIn("请把", filled["body"])

    def test_logs_only_page(self):
        with mock.patch.object(report_github, "_version_text", lambda: "v0.5.48"):
            filled = query(report_github.issue_url(None, "x.zip"))
        self.assertEqual("问题回报（只附日志）", filled["title"])
        self.assertIn("【YES-BD2 v0.5.48】", filled["body"])
        self.assertIn("x.zip", filled["body"])

    def test_run_without_problem_has_a_title(self):
        found = summary_record(ended="done")
        found.pop("problem")
        self.assertEqual(f"一键完成日常 · {problem_image.ended_text(found)}", report_github.title(found))

    def test_long_summary_is_cut_to_a_safe_address(self):
        found = summary_record()
        found["problem"]["logs"] = [
            {"at": found["finished"], "level": 30, "text": "很长的警告" * 400, "count": 1}
        ]
        found["problem"]["stage"] = "卡住" * 200
        url = report_github.issue_url(found, "x.zip")
        self.assertLessEqual(len(url), report_github.MAX_URL)
        filled = query(url)
        self.assertLessEqual(len(filled["title"]), report_github.TITLE_CHARS)
        self.assertIn("【YES-BD2 v0.1.11】", filled["body"])
        self.assertIn("x.zip", filled["body"])


# An absolute folder on the system the test runs on: "/tmp/x" has no drive on
# Windows, where Path.as_uri() refuses it (the YES-BD2 Build runs these on Windows).
FOLDER = Path(tempfile.gettempdir()) / "x"


class OpenTest(unittest.TestCase):
    def test_windows_selects_the_zip_in_explorer(self):
        calls = []
        with mock.patch.object(report_github.sys, "platform", "win32"):
            report_github.show_in_folder(Path("C:/Users/a b/Desktop/YES-BD2-回报.zip"), popen=calls.append)
        [command] = calls
        self.assertTrue(command.startswith('explorer /select,"'), command)
        self.assertIn("YES-BD2-回报.zip", command)

    def test_explorer_failing_opens_the_folder(self):
        def broken(_command):
            raise OSError("no explorer")

        opened = []
        with mock.patch.object(report_github.sys, "platform", "win32"):
            report_github.show_in_folder(FOLDER / "a.zip", popen=broken, open_url=opened.append)
        self.assertEqual([FOLDER.as_uri()], opened)

    def test_other_systems_open_the_folder(self):
        opened = []
        with mock.patch.object(report_github.sys, "platform", "linux"):
            report_github.show_in_folder(FOLDER / "a.zip", popen=None, open_url=opened.append)
        self.assertEqual([FOLDER.as_uri()], opened)


class OneClickTest(Saved):
    """Press → save window → folder and page open by themselves → a small card
    says where the file is (Leo 2026-12-15 「你這也不是一鍵阿…只要告訴用戶存好檔後，
    瀏覽器會自動打開，然後把檔案放上去就好」)."""

    def card(self, picked: str, browser=True):
        from src.ui.shell import problem_page

        self.opened = {"folder": [], "page": []}
        patches = [
            mock.patch.object(problem_page, "ask_zip_path", lambda _parent, start: picked),
            mock.patch.object(report_github, "show_in_folder",
                              lambda path: self.opened["folder"].append(path) or True),
            mock.patch.object(report_github, "open_issue_page",
                              lambda url: self.opened["page"].append(url) or browser),
            mock.patch.object(report_github, "_logs_folder", lambda: self.logs),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        card = problem_page.GithubSaved()
        card.guide = False  # GuideTest covers the card over the tool
        return card

    def test_one_press_saves_opens_folder_and_page_and_says_drag_it_in(self):
        card = self.card(str(self.out / "我的回报"))
        card.run(None, self.record)
        saved = self.out / "我的回报.zip"  # .zip added
        self.assertTrue(saved.is_file())
        self.assertEqual([saved], self.opened["folder"])
        [url] = self.opened["page"]
        self.assertIn("我的回报.zip", query(url)["body"])
        self.assertFalse(card.isHidden())
        self.assertIn(str(saved), card.where.text())
        self.assertIn("拖进页面", card.next.text())
        self.assertIn("发给作者", card.next.text())
        card._page()  # 再打开回报页
        card._folder()  # 打开文件夹
        self.assertEqual(2, len(self.opened["page"]))
        self.assertEqual([saved, saved], self.opened["folder"])

    def test_cancel_saves_nothing_opens_nothing_shows_nothing(self):
        card = self.card("")
        card.run(None, self.record)
        self.assertEqual([], list(self.out.iterdir()))
        self.assertEqual({"folder": [], "page": []}, self.opened)
        self.assertTrue(card.isHidden())

    def test_failed_save_opens_nothing_and_says_where(self):
        card = self.card(str(self.out / "missing" / "a.zip"))
        card.run(None, self.record)
        self.assertEqual({"folder": [], "page": []}, self.opened)
        self.assertIn("没能保存", card.where.text())
        self.assertTrue(card.folder_button.isHidden())

    def test_browser_not_opening_says_so(self):
        card = self.card(str(self.out / "a.zip"), browser=False)
        card.run(None, self.record)
        self.assertIn("没能打开浏览器", card.next.text())

    def test_logs_only_works_without_a_record(self):
        # YES-BD2 #128: the crash was not in the list; the logs still go.
        (self.logs / "ok-script.log").write_text("2026-12-15 09:26:31,000 INFO 跑图：开始\n", encoding="utf-8")
        card = self.card(str(self.out / "logs.zip"))
        card.run(None, None)
        names = sorted(self.unpack(self.out / "logs.zip"))
        self.assertIn("logs/ok-script.log", names)
        self.assertIn("说明.txt", names)
        [url] = self.opened["page"]
        self.assertEqual("问题回报（只附日志）", query(url)["title"])

    def test_main_button_is_github_with_recommend_badge(self):
        from src.ui.shell.problem_page import GITHUB_BADGE, ReportActions

        actions = ReportActions(200)
        actions.set_record(self.record)
        self.assertEqual("primary", actions.report_github.property("kind"))
        self.assertEqual("secondary", actions.copy_image.property("kind"))
        self.assertEqual("推荐", GITHUB_BADGE)
        actions.set_record(None)
        self.assertFalse(actions.report_github.isEnabled())


class GuideTest(OneClickTest):
    """The press shows one small card (Leo 2026-12-15 「我說了按下後 要有指引」
    「左邊這樣就好了吧」「知道了改成去回報」「右上角要有叉」): 去回报 opens the
    save window; saved → page + folder open and the card closes."""

    def guided(self, picked: str, browser=True):
        card = self.card(picked, browser)
        card.guide = True
        card.run(None, self.record)
        return card, card.last_guide

    def test_card_first_then_go_saves_opens_page_and_closes(self):
        from src.ui.shell import problem_page

        card, guide = self.guided(str(self.out / "a.zip"))
        self.assertTrue(guide.isVisible())
        self.assertEqual([], list(self.out.iterdir()))  # nothing before 去回报
        self.assertEqual(problem_page.GUIDE_BEFORE_TITLE, guide.title.text())
        self.assertIn("ZIP", guide.drag.text())  # Leo's own wording 2026-12-15
        self.assertEqual("去回报", guide.go_button.text())
        self.assertEqual("small", guide.go_button.property("corner"))
        self.assertEqual(problem_page.SMALL_CORNER, guide.card.corner)
        guide.go_button.click()
        self.assertTrue((self.out / "a.zip").is_file())
        self.assertEqual([self.out / "a.zip"], self.opened["folder"])
        self.assertEqual(1, len(self.opened["page"]))
        self.assertFalse(guide.isVisible())
        self.assertIn(str(self.out / "a.zip"), card.where.text())

    def test_cross_closes_without_reporting(self):
        _card, guide = self.guided(str(self.out / "a.zip"))
        guide.close_button.click()
        self.assertFalse(guide.isVisible())
        self.assertEqual([], list(self.out.iterdir()))
        self.assertEqual({"folder": [], "page": []}, self.opened)

    def test_cancelled_save_keeps_the_card(self):
        _card, guide = self.guided("")
        guide.go_button.click()
        self.assertTrue(guide.isVisible())
        self.assertTrue(guide.error.isHidden())
        self.assertEqual({"folder": [], "page": []}, self.opened)

    def test_failed_save_says_why_on_the_card(self):
        _card, guide = self.guided(str(self.out / "missing" / "a.zip"))
        guide.go_button.click()
        self.assertTrue(guide.isVisible())
        self.assertIn("没能保存", guide.error.text())
        self.assertEqual({"folder": [], "page": []}, self.opened)


class BannerTest(unittest.TestCase):
    """The 结算 page's big entry when a run did not finish (Leo 2026-12-15 「不夠明顯」)."""

    def test_banner_names_the_item_and_has_the_main_button(self):
        from src.ui.shell.problem_page import ReportBanner

        pressed = []
        banner = ReportBanner(lambda: pressed.append(1))
        banner.set_item("每周跑图")
        self.assertEqual("「每周跑图」没跑完，回报给作者能更快修好", banner.title.text())
        banner.set_item(None)
        self.assertIn("没跑完", banner.title.text())
        self.assertEqual("primary", banner.button.property("kind"))
        self.assertIsNone(banner.corner)  # the same Card as the number boxes (「很割裂」)
        banner.button.click()
        self.assertEqual([1], pressed)


class TranslationTest(unittest.TestCase):
    TEXTS = (
        "一键回报到 GitHub",
        "回报到 GitHub",
        "推荐",
        "日志、当掉记录和截图一次打包，作者最快找到原因",
        "其他方式：贴到留言区或聊天框",
        "回报文件存到哪里",
        "没能保存到 {path}，换个位置再试一次",
        "已保存到：{path}",
        "浏览器已打开 GitHub 回报页，把这个文件拖进页面，再按 Create 就好。没有 GitHub 账号，就把文件发给作者。",
        "没能打开浏览器：请自己打开 YES-BD2 的 GitHub 回报页，或把文件发给作者。",
        "打开文件夹",
        "再打开回报页",
        "只回报日志",
        "列表里没有那一次（例如工具突然关掉）？也可以只把日志回报到 GitHub",
        "选一次运行，推荐按「一键回报到 GitHub」，存好文件后浏览器会打开回报页，把文件拖进去就好。没失败但觉得不对劲也可以。",
        "推荐按「一键回报到 GitHub」：工具把这次的情况、日志和卡住时的画面打包成一个文件，存好后浏览器会打开回报页，把文件拖进去，作者就知道卡在哪。",
        "按下回报后保存 ZIP 文件，存好后会自动打开浏览器至 issue，上传 ZIP 文件即可",
        "去回报",
        "这次有项目没跑完，回报给作者能更快修好",
        "「{name}」没跑完，回报给作者能更快修好",
    )

    def test_every_language_has_the_new_texts(self):
        import gettext

        root = Path(__file__).resolve().parents[1] / "i18n"
        for language in ("zh_TW", "en_US", "ja_JP", "ko_KR"):
            translation = gettext.translation("ok", root, languages=[language])
            for text in self.TEXTS:
                self.assertNotEqual(text, translation.gettext(text), (language, text))
        tw = gettext.translation("ok", root, languages=["zh_TW"])
        self.assertEqual("一鍵回報到 GitHub", tw.gettext("一键回报到 GitHub"))
        self.assertEqual("推薦", tw.gettext("推荐"))
        self.assertIn("帳號", tw.gettext(self.TEXTS[8]))


if __name__ == "__main__":
    unittest.main()
