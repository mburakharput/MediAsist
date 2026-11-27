"""Every auxiliary workspace exposes one standardized back navigation action."""
import os,sys,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
class AuxiliaryBackTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def test_same_back_button_for_two_auxiliary_pages(self):
  owner=UI.MainWindow();owner.show();self.app.processEvents()
  try:
   for title in ('Örnek alt ekran','Başka alt ekran'):
    panel=UI.W.QWidget()
    owner.show_auxiliary(title,panel)
    shell=owner.aux_wrappers[title]
    self.assertEqual(shell.auxiliary_back_button.text(),'← Geri')
    self.assertEqual(shell.auxiliary_back_button.accessibleName(),'Geri')
    shell.auxiliary_back_button.click()
    self.assertIs(owner.stack.currentWidget(),owner.page_wrappers[owner.last_workspace])
  finally:owner.close()
if __name__=='__main__':unittest.main()
