"""Minimal layout regression for naming and archive input placement."""
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]/'uygulama'
UI=(ROOT/'ModernArayuz.py').read_text(encoding='utf8')
MOD=(ROOT/'ModernModuller.py').read_text(encoding='utf8').replace('\r\n','\n')
class FileEntryAlignmentTests(unittest.TestCase):
 def test_naming_file_action_below_title(self):
  section=UI.split('class NamingPage(',1)[1].split('class StudioPage(',1)[0]
  self.assertLess(section.index('outer.addLayout(self.file_entry_toolbar)'),section.index('split = W.QHBoxLayout()'))
 def test_archive_file_action_below_title(self):
  section=MOD.split('class ArchivePage(',1)[1].split('class ',1)[0]
  self.assertLess(section.index('integrity_bar.addWidget(self.add_button)'),section.index('body=W.QHBoxLayout()'))
if __name__=='__main__':unittest.main()
