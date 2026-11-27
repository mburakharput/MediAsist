"""Verify tooltip theme behavior from Qt's applied stylesheet, not source literals."""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))

from PySide6 import QtGui, QtWidgets
import UygulamaAyarlari as settings


def tooltip_css(stylesheet):
    rules = re.findall(r"QToolTip\s*\{([^}]*)\}", stylesheet)
    if not rules:
        raise AssertionError("Qt did not receive a tooltip style")
    return dict((key.strip(), value.strip()) for key, value in
                re.findall(r"([\w-]+)\s*:\s*([^;]+)", rules[-1]))


def contrast(foreground, background):
    def luminance(color):
        channels = QtGui.QColor(color).getRgb()[:3]
        if not QtGui.QColor(color).isValid():
            raise AssertionError("Invalid stylesheet color")
        values = [value / 255 for value in channels]
        values = [value / 12.92 if value <= 0.04045 else
                  ((value + 0.055) / 1.055) ** 2.4 for value in values]
        return sum(value * weight for value, weight in
                   zip(values, (0.2126, 0.7152, 0.0722)))
    a, b = luminance(foreground), luminance(background)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


class TooltipThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    @classmethod
    def tearDownClass(cls):
        cls.app.setProperty("mediasist_theme", None)
        settings.apply_theme("Açık")

    def test_light_and_dark_tooltips_have_readable_distinct_colors(self):
        colors = {}
        for theme in ("Açık", "Koyu"):
            with self.subTest(theme=theme):
                self.app.setProperty("mediasist_theme", None)
                settings.apply_theme(theme)
                self.assertEqual(self.app.property("mediasist_theme"), theme)
                css = tooltip_css(self.app.styleSheet())
                background = css.get("background", css.get("background-color"))
                foreground = css.get("color")
                self.assertIsNotNone(background)
                self.assertIsNotNone(foreground)
                self.assertGreaterEqual(contrast(foreground, background), 4.5)
                self.assertRegex(css.get("padding", ""), r"^\d+px\s+\d+px$")
                colors[theme] = (foreground, background)
        self.assertNotEqual(colors["Açık"], colors["Koyu"])


if __name__ == "__main__":
    unittest.main()
