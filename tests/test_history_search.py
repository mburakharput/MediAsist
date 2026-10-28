"""History filtering is read-only and handles Turkish case variants."""
import os,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
import ModernModuller as M

class HistorySearchTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def setUp(self):
  self.owner=UI.W.QMainWindow();self.addCleanup(self.owner.deleteLater);self.owner.run_task=Mock()
  self.page=M.RecoveryPage(self.owner);self.addCleanup(self.page.deleteLater)
 def test_turkish_case_variants_match_without_changing_original_text(self):
  text='DOSYA: C:/Örnek/İŞLEM.jsonl\nIŞIK bölümü taşındı\nBaşka dosya'
  self.page.show_history(text)
  self.page.history_search.setText('işlem');self.assertIn('İŞLEM.jsonl',self.page.logs.toPlainText())
  self.page.history_search.setText('ışık');self.assertEqual(self.page.logs.toPlainText(),'IŞIK bölümü taşındı')
  self.assertEqual(self.page._history_text,text);self.owner.run_task.assert_not_called()
 def test_clearing_search_restores_all_lines_and_no_match_is_explicit(self):
  text='Birinci satır\nİkinci satır';self.page.show_history(text);self.page.history_search.setText('bulunmayan')
  self.assertEqual(self.page.logs.toPlainText(),'Aramaya uygun işlem kaydı bulunamadı.')
  self.page.history_search.clear();self.assertEqual(self.page.logs.toPlainText(),text)
  self.assertTrue(self.page.logs.isReadOnly())
 def test_loading_and_filtering_logs_never_modify_files(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder:
   root=Path(folder);log=root/'MediAsist_synthetic.jsonl';before='{"target":"İşlem.srt","status":"ok"}\n'.encode();log.write_bytes(before)
   def execute(work,done):done(work(threading.Event(),lambda *_:None))
   self.owner.run_task.side_effect=execute;self.page.folder=root
   with patch.object(M,'BASE',root):self.page.history()
   self.page.history_search.setText('işlem');self.assertIn('İşlem.srt',self.page.logs.toPlainText());self.assertEqual(log.read_bytes(),before)
   self.assertEqual(list(root.iterdir()),[log])
 def test_search_remains_active_when_history_reloads(self):
  self.page.history_search.setText('hedef');self.page.show_history('Kaynak\nYeni hedef')
  self.assertEqual(self.page.logs.toPlainText(),'Yeni hedef');self.owner.run_task.assert_not_called()

if __name__=='__main__':unittest.main()
