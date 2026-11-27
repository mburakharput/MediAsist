"""Check actual Qt typography across window sizes, not textual implementation details."""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "uygulama"), str(ROOT / "tests")]
import _isolation
import ModernArayuz as UI
import UygulamaAyarlari as settings


def font_size(stylesheet, selector):
    pattern = re.compile(r"(?<![\w#])" + re.escape(selector) +
                         r"\s*\{([^}]*)\}")
    matches = pattern.findall(stylesheet)
    if not matches:
        raise AssertionError("Missing Qt selector: " + selector)
    value = re.search(r"font-size:\s*(\d+(?:\.\d+)?)pt", matches[-1])
    if not value:
        raise AssertionError("Missing point-based font size: " + selector)
    return float(value.group(1))


class TypographyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = UI.W.QApplication.instance() or UI.W.QApplication([])

    def test_main_labels_use_readable_point_sizes_and_hierarchy(self):
        self.app.setProperty("mediasist_theme", None)
        settings.apply_theme("Açık")
        style = self.app.styleSheet()
        title = font_size(style, "QLabel#title")
        brand = font_size(style, "QLabel#brandName")
        section = font_size(style, "QLabel#section")
        muted = font_size(style, "QLabel#muted")
        self.assertGreaterEqual(title, brand)
        self.assertGreater(brand, section)
        self.assertGreater(section, muted)
        self.assertGreaterEqual(muted, 9)

    def test_window_resize_preserves_applied_global_typography(self):
        self.app.setProperty("mediasist_theme", None)
        settings.apply_theme("Açık")
        window = UI.MainWindow()
        try:
            window.show()
            sizes = []
            for width, height in ((1180, 760), (1470, 900)):
                window.resize(width, height)
                self.app.processEvents()
                window.adapt_layouts()
                self.app.processEvents()
                sizes.append(tuple(font_size(self.app.styleSheet(), selector) for
                                   selector in ("QLabel#title", "QLabel#brandName",
                                                "QLabel#section", "QLabel#muted")))
            self.assertEqual(sizes[0], sizes[1])
        finally:
            window.close()
            window.deleteLater()

    def test_ui_stylesheet_font_sizes_use_dpi_scaled_points(self):
        self.app.setProperty("mediasist_theme", None)
        settings.apply_theme("Açık")
        self.assertNotRegex(self.app.styleSheet(),
                            r"font-size:\s*\d+(?:\.\d+)?px")

    def test_app_uses_default_system_font_hinting(self):
        UI.configure_app(self.app)
        self.assertEqual(self.app.font().hintingPreference(),
                         UI.G.QFont.HintingPreference.PreferDefaultHinting)

    @unittest.skipUnless(os.name == "nt", "Windows platform style")
    def test_configure_app_preserves_windows_style(self):
        if "windows11" not in UI.W.QStyleFactory.keys():
            self.skipTest("Qt Windows 11 style is unavailable")
        self.app.setStyle("windows11")
        try:
            UI.configure_app(self.app)
            self.app.setStyleSheet("")
            self.assertEqual(self.app.style().metaObject().className(), "QWindows11Style")
        finally:
            self.app.setStyle("Fusion")
            UI.configure_app(self.app)


if __name__ == "__main__":
    unittest.main()
