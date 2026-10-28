"""Dual studio keeps one shared action area and targets the clicked editor."""
import os,sys,unittest,tempfile
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
from PySide6 import QtWidgets as W
import ModernArayuz as UI

class SharedDualToolsTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
 def test_clicked_subtitle_selects_matching_shared_actions(self):
  errors=[];previous=sys.excepthook
  sys.excepthook=lambda kind,error,trace:errors.append(error)
  self.addCleanup(setattr,sys,'excepthook',previous)
  owner=UI.MainWindow();owner.resize(1450,850);owner.show()
  self.addCleanup(owner.close)
  workspace=owner.studio_workspace
  folder=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(folder.cleanup)
  paths=[Path(folder.name)/name for name in ('a.srt','b.srt')]
  for p in paths:p.write_text('1\n00:00:01,000 --> 00:00:02,000\nMerhaba\n',encoding='utf8')
  owner.studio.add_paths(paths)
  owner.navigate('Altyazı Stüdyosu')
  workspace.toggle_dual(True)
  self.app.processEvents()
  self.assertTrue(owner.shared_studio_tools.enabled)
  right=workspace.secondary
  left=workspace.primary
  self.assertEqual(owner.shared_studio_tools.stack.count(),2)
  right.lines.cellClicked.emit(0,3)
  self.assertIs(workspace.active,right)
  self.assertIs(owner.shared_studio_tools.stack.currentWidget(),owner.shared_studio_tools.panels[right])
  left.lines.cellClicked.emit(0,3)
  self.assertIs(workspace.active,left)
  self.assertEqual(errors,[],'Qt callback errors must not be ignored during secondary-column construction')

if __name__=='__main__':unittest.main()
