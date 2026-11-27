"""Exercise actual navigation, sidebar and notices instead of searching Python text."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "uygulama"), str(ROOT / "tests")]
import _isolation
import ModernArayuz as UI
from update_config import CONFIG


class MainNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = UI.W.QApplication.instance() or UI.W.QApplication([])

    def setUp(self):
        self.window = UI.MainWindow()
        self.addCleanup(self.window.deleteLater)

    def test_operation_center_is_reachable_between_mkv_and_recovery(self):
        names = list(self.window.nav)
        self.assertEqual(
            names[names.index("İşlem Merkezi") - 1:names.index("İşlem Merkezi") + 2],
            ["MKV Merkezi", "İşlem Merkezi", "Kurtarma Merkezi"]
        )
        self.assertIs(self.window.pages["İşlem Merkezi"],
                      self.window.operation_center)
        self.window.navigate("İşlem Merkezi")
        self.assertIs(self.window.stack.currentWidget(),
                      self.window.page_wrappers["İşlem Merkezi"])

    def test_sidebar_version_link_follows_configured_release(self):
        sidebar = self.window.sidebar_layout
        self.assertLess(sidebar.indexOf(self.window.update_button),
                        sidebar.indexOf(self.window.version_label))
        label = self.window.version_label
        self.assertTrue(label.openExternalLinks())
        expected = CONFIG["asset_prefix"] + "-" + CONFIG["version"] + "-Setup-x64.exe"
        self.assertIn(CONFIG["repository"], label.text())
        self.assertIn(CONFIG["tag_prefix"] + CONFIG["version"], label.text())
        self.assertIn(expected, label.text())

    def test_notices_are_compact_and_display_message(self):
        self.window.show_notice("Kontrol", "Deneme bildirimi", scope="application")
        self.assertTrue(self.window.notice_panel.isVisibleTo(self.window))
        self.assertLessEqual(self.window.notice_panel.maximumHeight(), 54)
        self.assertIn("Kontrol", self.window.notice_text.text())
        self.assertIn("Deneme bildirimi", self.window.notice_text.text())
        self.assertEqual(self.window.notice_panel.accessibleName(), "Kontrol")

    def tearDown(self):
        self.window.close()


if __name__ == "__main__":
    unittest.main()
