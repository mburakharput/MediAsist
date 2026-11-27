"""Responsive profile panels keep a useful ratio across window sizes."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "uygulama"), str(ROOT / "tests")]
import _isolation
import ModernArayuz as UI
from PySide6 import QtWidgets as W


class ProfilePanelLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])
        UI.configure_app(cls.app)

    def test_naming_profile_panel_scales_and_stays_at_top(self):
        window = UI.MainWindow()
        try:
            window.show()
            window.navigate("İsimlendirme")
            page = window.naming
            panel = page.profile_panel
            wrapper = window.page_wrappers["İsimlendirme"]
            selected_profile = page.profile.currentText()
            page.separator.setCurrentText("_")
            page.year.setChecked(True)
            edited_values = (page.separator.currentText(), page.year.isChecked())
            save = next(button for button in panel.findChildren(W.QPushButton)
                        if button.text() == "Seçili profili güncelle")
            observed = []
            for width in (980, 1360, 1800, 980):
                window.resize(width, 900)
                self.app.processEvents()
                window.adapt_layouts()
                self.app.processEvents()
                self.assertEqual(page.profile.currentText(), selected_profile)
                self.assertEqual((page.separator.currentText(), page.year.isChecked()),
                                 edited_values)
                split = page.content_split
                stacked = split.direction() == W.QBoxLayout.Direction.TopToBottom
                observed.append((stacked, panel.width()))
                self.assertLessEqual(panel.geometry().right(), wrapper.viewport().width()-1)
                self.assertEqual(wrapper.horizontalScrollBar().maximum(), 0)
                if not stacked:self.assertEqual(panel.y(), split.geometry().top())
                closed_height = panel.height()
                self.assertLess(closed_height, 300)
                page.naming_options_toggle.setChecked(True)
                self.app.processEvents()
                self.assertGreater(panel.height(), closed_height)
                wrapper.ensureWidgetVisible(save)
                self.assertTrue(wrapper.viewport().rect().contains(
                    save.mapTo(wrapper.viewport(), save.rect().center())))
                self.assertEqual(wrapper.horizontalScrollBar().maximum(), 0)
                page.naming_options_toggle.setChecked(False)
                wrapper.verticalScrollBar().setValue(0)
            self.assertTrue(observed[0][0])
            self.assertFalse(observed[1][0])
            self.assertFalse(observed[2][0])
            self.assertGreater(observed[2][1], observed[1][1])
            self.assertEqual(observed[0], observed[3])
        finally:
            window.close()
            window.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
