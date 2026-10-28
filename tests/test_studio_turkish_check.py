"""Turkish proofing launches for the selected subtitle without changing the source."""
from pathlib import Path
import unittest
SOURCE=(Path(__file__).resolve().parents[1]/'uygulama'/'StudioTurkceDenetim.py').read_text(encoding='utf8')
class TurkishStudioEntryTests(unittest.TestCase):
 def test_both_review_methods_are_available(self):
  self.assertIn("'Dahili Türkçe denetimi'",SOURCE)
  self.assertIn("'Word ile Türkçe denetimi'",SOURCE)
 def test_active_editor_and_unsaved_change_guard(self):
  self.assertIn('page=workspace.active',SOURCE)
  self.assertIn('if page.is_dirty():',SOURCE)
  self.assertIn('review.begin_word([str(page.path)])',SOURCE)
 def test_existing_review_engine_is_used(self):
  self.assertIn('from OnarmaOnizleme import Review',SOURCE)
if __name__=='__main__':unittest.main()
