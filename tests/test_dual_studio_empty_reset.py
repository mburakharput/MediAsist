"""Closing the last subtitle in both columns restores single-column mode."""
import os,sys,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI

class EmptyDualStudioTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def test_empty_dual_mode_closes(self):
  window=UI.MainWindow();window.resize(1300,760)
  self.addCleanup(window.close)
  work=window.studio_workspace
  work.toggle_dual(True)
  work.dual_toggle.setChecked(True)
  self.app.processEvents()
  self.assertIsNotNone(work.secondary)
  self.assertTrue(work.secondary_scroll.isVisible() or work.dual_toggle.isChecked())
  work.editor_loaded(work.primary)
  self.app.processEvents()
  self.assertFalse(work.dual_toggle.isChecked())
  self.assertFalse(work.secondary_scroll.isVisible())
  self.assertIs(work.active,work.primary)
if __name__=='__main__':unittest.main()
