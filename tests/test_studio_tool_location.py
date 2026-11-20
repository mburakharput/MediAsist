"""Retain dual-mode shared toolbar wiring guard; solo layout is tested in Qt UI."""
from pathlib import Path
import unittest
root=Path(__file__).resolve().parents[1]/'uygulama'
layout=(root/'ReferansYerlesim.py').read_text(encoding='utf8')
shared=(root/'OrtakStudioAraclari.py').read_text(encoding='utf8')
class StudioToolLocationTests(unittest.TestCase):
 def test_dual_tools_show_once_above_columns(self):
  self.assertIn('tools_layout.insertWidget(0,tools)',layout)
  self.assertIn('page.layout().removeWidget(widget)',shared)
  self.assertIn('page.layout().insertWidget(',shared)
if __name__=='__main__':unittest.main()
