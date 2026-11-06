"""A delayed provider reply cannot modify a different subtitle document."""
import os,sys,unittest,threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtGui as G,QtWidgets as W
import AltyaziCeviriBaglantisi as T

class TranslationGuardTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
 def page(self):
  editor=W.QTextEdit();editor.setPlainText('Hello\nworld')
  cursor=editor.textCursor();cursor.select(G.QTextCursor.SelectionType.Document);editor.setTextCursor(cursor)
  owner=SimpleNamespace(_subtitle_translation_connection=T.Connection('gemini','synthetic-key'),run_task=Mock())
  return SimpleNamespace(owner=owner,text=editor,path=Path('synthetic-a.srt'),cues=[{}],active_row=0,commit=Mock())
 def test_multiline_selection_is_sent_with_real_newlines(self):
  page=self.page();T.translate_selection(page);work,done=page.owner.run_task.call_args.args
  with patch.object(T,'translate_text',return_value='Merhaba\ndünya') as send:
   work(threading.Event(),lambda _:None)
  self.assertEqual(send.call_args.args[1],'Hello\nworld');page.text.deleteLater()
 def test_reply_after_file_switch_is_discarded(self):
  page=self.page();T.translate_selection(page);_,done=page.owner.run_task.call_args.args
  page.path=Path('synthetic-b.srt')
  with patch.object(T.W.QMessageBox,'warning') as warning,patch.object(T.W.QMessageBox,'question') as question:done('Merhaba')
  warning.assert_called_once();question.assert_not_called();page.commit.assert_not_called()
  self.assertEqual(page.text.toPlainText(),'Hello\nworld');page.text.deleteLater()

if __name__=='__main__':unittest.main()
