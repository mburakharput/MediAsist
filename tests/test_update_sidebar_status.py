"""Keep the regression guard for coalesced progress updates in one place."""
from pathlib import Path
import unittest

SOURCE=(Path(__file__).resolve().parents[1]/"uygulama"/"update_ui.py").read_text(encoding="utf-8")

class SidebarUpdateStatusTests(unittest.TestCase):
    def test_progress_queue_is_coalesced(self):
        self.assertIn("if next_ok=='progress':", SOURCE)
        self.assertIn("events.put((next_ok,next_value))", SOURCE)

if __name__=="__main__":
    unittest.main()
