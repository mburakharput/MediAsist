"""Subtitle tools are placed above the editor in solo and dual modes."""
from pathlib import Path
import unittest
root=Path(__file__).resolve().parents[1]/'uygulama'
layout=(root/'ReferansYerlesim.py').read_text(encoding='utf8')
shared=(root/'OrtakStudioAraclari.py').read_text(encoding='utf8')
class StudioToolLocationTests(unittest.TestCase):
 def test_single_editor_tools_follow_file_toolbar(self):
  self.assertIn('page.layout().insertWidget(index,widget)',layout)
  self.assertIn('page.transform_toggle,page.transform_body,page.recap_toggle,page.recap_body',layout)
 def test_dual_tools_show_once_above_columns(self):
  self.assertIn('tools_layout.insertWidget(0,tools)',layout)
  self.assertIn('page.layout().removeWidget(widget)',shared)
  self.assertIn('page.layout().insertWidget(',shared)
if __name__=='__main__':unittest.main()
