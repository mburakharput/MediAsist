"""Navigation regression checks for operation center, notices and release link."""
from pathlib import Path
import unittest
S=(Path(__file__).resolve().parents[1]/'uygulama'/'ModernArayuz.py').read_text(encoding='utf-8')
class MainNavigationTests(unittest.TestCase):
 def test_operation_center_before_recovery(self):
  self.assertIn("'MKV Merkezi','İşlem Merkezi','Kurtarma Merkezi'",S)
  self.assertIn("self.operation_center=OperationCenter(self)",S)
 def test_version_after_update_button(self):
  self.assertLess(S.index("sl.addWidget(self.update_button)"),S.index("sl.addWidget(self.version_label)"))
 def test_version_uses_configured_release_installer(self):
  self.assertIn("CONFIG['repository']",S)
  self.assertIn("CONFIG['tag_prefix']",S)
  self.assertIn("CONFIG['asset_prefix']",S)
  self.assertIn("'-Setup-x64.exe'",S)
  self.assertIn('self.version_label.setOpenExternalLinks(True)',S)
 def test_compact_notices(self):
  self.assertIn('self.notice_panel.setMaximumHeight(54)',S)
  self.assertIn('self.notice_text.setText(summary)',S)
if __name__=='__main__':unittest.main()
