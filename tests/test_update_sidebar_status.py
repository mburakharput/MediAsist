"""Static regression checks for sidebar-only updater status and progress."""
from pathlib import Path
import unittest

SOURCE=(Path(__file__).resolve().parents[1]/"uygulama"/"update_ui.py").read_text(encoding="utf-8")

class SidebarUpdateStatusTests(unittest.TestCase):
    def test_states_have_clear_labels_and_version(self):
        for text in ("Kontrol ediliyor…", "Güncelsin", "Güncelle · ", "İndiriliyor %"):
            self.assertIn(text, SOURCE)

    def test_new_release_has_accessible_turquoise_emphasis(self):
        self.assertIn("background-color: #b6f5ee", SOURCE)
        self.assertIn("border: 2px solid #14a7a0", SOURCE)
        self.assertIn("display_version(item['version'])", SOURCE)

    def test_no_large_update_available_notice(self):
        self.assertNotIn("notify('Güncelleme mevcut'", SOURCE)
        self.assertNotIn("notify('Güncelleme','Güncel sürümü", SOURCE)

    def test_manual_and_startup_checks_share_sidebar_status(self):
        self.assertIn("state['checked']=True", SOURCE)
        self.assertIn("if auto_check:startup.start(auto_delay_ms)", SOURCE)

    def test_progress_queue_is_coalesced(self):
        self.assertIn("if next_ok=='progress':", SOURCE)
        self.assertIn("events.put((next_ok,next_value))", SOURCE)

if __name__=="__main__":
    unittest.main()
