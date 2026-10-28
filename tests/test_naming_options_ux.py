"""Synthetic preview paths and profile folding must never mutate user files."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys,copy,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI

class PreviewUXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'Uzun Klasör Adı'/'Show.S01E01.mkv'
        self.source.parent.mkdir();self.source.write_bytes(b'synthetic media')
        self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater)
    def test_folding_preserves_profile_and_live_naming_preview(self):
        page=self.window.naming
        page.add_paths([self.source])
        saved_profiles=copy.deepcopy(page.profiles)
        before=page.current()
        for opened in (True,False,True):page.naming_options_toggle.setChecked(opened)
        self.assertEqual(page.current(),before)
        old=page.rows[0]['target']
        page.separator.setCurrentText('_')
        self.assertNotEqual(page.rows[0]['target'],old)
        self.assertIn('_',page.rows[0]['target'].name)
        self.assertEqual(page.profiles,saved_profiles)
        self.assertEqual(self.source.read_bytes(),b'synthetic media')
