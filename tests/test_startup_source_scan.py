"""Opening the tool reads fewer files (Leo 2026-12-04 「腳本啟動速度可以再優化嗎」):
PySide6 no longer reads every module's .py, and qfluentwidgets reads each
.qss once."""

import os
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

import main
from src.compat import startup_speed


def _app():
    return QApplication.instance() or QApplication([])


class PySideSourceScanTest(unittest.TestCase):
    def test_installed_and_never_reads_source(self):
        import shibokensupport.feature as feature

        self.assertTrue(main.quiet_pyside_source_scan())
        self.assertTrue(main.quiet_pyside_source_scan())  # twice is fine
        self.assertIs(feature._mod_uses_pyside, main._uses_pyside)
        module = types.ModuleType("bd2_test_scan_module")
        with mock.patch("inspect.getsource", side_effect=AssertionError("read source")):
            feature.feature_imported(module)
        self.assertEqual(feature.pyside_feature_dict.pop("bd2_test_scan_module"), -1)

    def test_module_holding_qt_classes_counts_as_using_pyside(self):
        module = types.ModuleType("uses_qt")
        module.QWidget = QWidget
        self.assertTrue(main._uses_pyside(module))

    def test_module_holding_pyside_module_counts(self):
        import PySide6.QtCore as qtcore

        module = types.ModuleType("uses_qt_module")
        module.QtCore = qtcore
        self.assertTrue(main._uses_pyside(module))

    def test_module_holding_qt_objects_counts(self):
        _app()
        module = types.ModuleType("uses_qt_object")
        module.widget = QWidget()
        self.assertTrue(main._uses_pyside(module))

    def test_plain_module_does_not(self):
        module = types.ModuleType("plain")
        module.os = os
        module.value = 3
        module.Helper = type("Helper", (), {})
        self.assertFalse(main._uses_pyside(module))

    def test_object_with_odd_getattr_is_not_touched(self):
        class Lazy:
            def __getattr__(self, name):
                raise AssertionError(f"asked for {name}")

        module = types.ModuleType("lazy")
        module.thing = Lazy()
        self.assertFalse(main._uses_pyside(module))

    def test_no_dependency_uses_qt_features_this_relies_on(self):
        """The answer only matters for ``from __feature__ import ...``."""
        import re
        from pathlib import Path

        uses = re.compile(r"^\s*(from\s+__feature__\s+import|import\s+__feature__)", re.M)
        root = Path(main.__file__).resolve().parent
        found = [
            str(path)
            for path in [root / "main.py", *(root / "src").rglob("*.py")]
            if uses.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(found, [])


class QssCacheTest(unittest.TestCase):
    def setUp(self):
        _app()
        startup_speed.install_qss_cache()

    def test_same_text_as_before(self):
        import qfluentwidgets.common.style_sheet as style_sheet
        from qfluentwidgets import FluentStyleSheet, Theme

        for sheet in (FluentStyleSheet.BUTTON, FluentStyleSheet.MENU):
            for theme in (Theme.LIGHT, Theme.DARK):
                cached = style_sheet.getStyleSheet(sheet, theme)
                f = style_sheet.QFile(sheet.path(theme))
                f.open(style_sheet.QFile.ReadOnly)
                raw = str(f.readAll(), encoding="utf-8")
                f.close()
                self.assertTrue(cached)
                self.assertEqual(cached, self._plain_render(style_sheet, raw))

    @staticmethod
    def _plain_render(style_sheet, qss):
        template = style_sheet.QssTemplate(qss)
        mappings = {c.value: c.name() for c in style_sheet.ThemeColor._member_map_.values()}
        families = style_sheet.qconfig.get(style_sheet.qconfig.fontFamilies)
        mappings["FontFamilies"] = ",".join([f"'{i}'" for i in families])
        return template.safe_substitute(mappings)

    def test_file_read_once(self):
        import qfluentwidgets.common.style_sheet as style_sheet
        from qfluentwidgets import FluentStyleSheet, Theme

        path = FluentStyleSheet.CHECK_BOX.path(Theme.LIGHT)
        first = style_sheet.getStyleSheetFromFile(path)
        with mock.patch("qfluentwidgets.common.style_sheet.QFile", side_effect=AssertionError):
            self.assertEqual(style_sheet.getStyleSheetFromFile(path), first)

    def test_new_theme_colour_gets_new_text(self):
        import qfluentwidgets.common.style_sheet as style_sheet
        from PySide6.QtGui import QColor
        from qfluentwidgets import qconfig, setThemeColor

        qss = "QWidget { color: --ThemeColorPrimary; }"
        saved = QColor(qconfig.get(qconfig._cfg.themeColor))
        self.addCleanup(setThemeColor, saved)
        setThemeColor(QColor("#ff0000"))
        red = style_sheet.renderQss(qss)
        setThemeColor(QColor("#0000ff"))
        blue = style_sheet.renderQss(qss)
        self.assertIn("#ff0000", red)
        self.assertIn("#0000ff", blue)
        setThemeColor(QColor("#ff0000"))
        self.assertEqual(style_sheet.renderQss(qss), red)


if __name__ == "__main__":
    unittest.main()
