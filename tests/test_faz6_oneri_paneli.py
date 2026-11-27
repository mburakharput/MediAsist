"""Qt acceptance: no untrusted proposal writes to disk or silently commits."""
import os,sys,unittest,tempfile,hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
sys.path.insert(0,str(ROOT/'tests'))
from qt_test_lifecycle import dispose_app,dispose_widget
try:
 from PySide6 import QtWidgets as W
 from Faz6OneriPaneli import SuggestionReportDialog
except ImportError:W=None

@unittest.skipUnless(W is not None,'PySide6 gerekli')
class ProposalPanelTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  old=W.QApplication.instance();cls._owns_app=old is None;cls.app=old or W.QApplication([])
 @classmethod
 def tearDownClass(cls):dispose_app(cls)
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'active.srt';self.path.write_text('1\n00:00:01,000 --> 00:00:02,000\nHello\n')
  self.editor=W.QTextEdit();self.editor.setPlainText('Hello')
  self.page=SimpleNamespace(path=self.path,cues=[{'start':1000,'end':2000,'text':'Hello'}],active_row=0,
                            is_dirty=lambda:False,text=self.editor)
  self.report={'schema':'mediasist.subtitle-suggestions.v1','subtitle_sha256':hashlib.sha256(self.path.read_bytes()).hexdigest(),
               'cues':[{'start_ms':1000,'end_ms':2000,'source_text':'Hello','suggested_text':'Merhaba','status':'inceleme'}]}
  # A QWidget parent is needed when PySide6 enforces QObject constructor types.
  self.parent=W.QWidget();self.parent.path=self.page.path;self.parent.cues=self.page.cues
  self.parent.active_row=0;self.parent.is_dirty=self.page.is_dirty;self.parent.text=self.editor
  self.panel=SuggestionReportDialog(self.parent,self.report)
 def tearDown(self):
  dispose_widget(self.panel);dispose_widget(self.parent);dispose_widget(self.editor);self.temp.cleanup()
 def test_readonly_and_no_implicit_change(self):
  self.assertEqual(self.panel.table.editTriggers(),W.QAbstractItemView.EditTrigger.NoEditTriggers)
  self.assertEqual(self.editor.toPlainText(),'Hello')
 def test_cancelled_approval_does_not_change(self):
  self.panel.table.selectRow(0)
  with patch('Faz6OneriPaneli.W.QMessageBox.question',return_value=W.QMessageBox.StandardButton.No):
   self.panel.preview()
  self.assertEqual(self.editor.toPlainText(),'Hello')
 def test_hash_mismatch_blocks_transfer(self):
  self.path.write_text('different')
  with patch('Faz6OneriPaneli.W.QMessageBox.warning') as warning:self.panel.preview()
  self.assertTrue(warning.called)
  self.assertEqual(self.editor.toPlainText(),'Hello')
 def test_accept_changes_editor_not_file(self):
  self.panel.table.selectRow(0)
  with patch('Faz6OneriPaneli.W.QMessageBox.question',return_value=W.QMessageBox.StandardButton.Yes):self.panel.preview()
  self.assertEqual(self.editor.toPlainText(),'Merhaba')
  self.assertIn('Hello',self.path.read_text())

if __name__=='__main__':unittest.main()
