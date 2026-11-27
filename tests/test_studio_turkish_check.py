"""Keep the dirty-editor guard for Turkish proofing (UI alternatives covered elsewhere)."""
from pathlib import Path
import unittest
SOURCE=(Path(__file__).resolve().parents[1]/'uygulama'/'StudioTurkceDenetim.py').read_text(encoding='utf8')
class TurkishStudioEntryTests(unittest.TestCase):
 def test_active_editor_and_unsaved_change_guard(self):
  self.assertIn('page=workspace.active',SOURCE)
  self.assertIn('if page.is_dirty():',SOURCE)
  self.assertIn('review.begin_word([str(page.path)])',SOURCE)
if __name__=='__main__':unittest.main()
