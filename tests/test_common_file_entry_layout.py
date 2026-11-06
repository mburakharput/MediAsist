"""File-entry placement and concise instruction checks for the five main workspaces."""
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
 def test_mkv_file_action_below_title(self):
  section=MOD.split('class MKVPage(',1)[1].split('def clear_list(',1)[0]
  self.assertLess(section.index('layout.addLayout(file_entry)'),section.index('f,fl=card()'))
 def test_recovery_file_action_below_title(self):
  section=MOD.split('class RecoveryPage(',1)[1].split('def scan(',1)[0]
  self.assertLess(section.index('layout.addLayout(file_entry)'),section.index('f,fl=card()'))
 def test_redundant_file_entry_instructions_are_shortened(self):
  self.assertNotIn('Dosya, klasör veya ZIP / RAR ekleyin. Yeni bölümler',MOD)
  self.assertIn('Dosyalar yalnızca onaydan sonra taşınır.',MOD)
if __name__=='__main__':unittest.main()
