"""Windows Qt acceptance for season audit dialog; no real data is written."""
import os,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from qt_test_lifecycle import dispose_widget,dispose_app
try:
 from PySide6 import QtWidgets as W
 from SezonDenetimPaneli import SezonDenetimPaneli
except ImportError:W=None

@unittest.skipUnless(W is not None,'PySide6 gerekli')
class SeasonPanelTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  old=W.QApplication.instance();cls._owns_app=old is None;cls.app=old or W.QApplication([])
 @classmethod
 def tearDownClass(cls):dispose_app(cls)
 def setUp(self):
  self.report={'schema':'mediasist.season-audit.v1','cancelled':False,
   'summary':{'episodes':2,'videos':2,'tr_subtitles':1,'source_subtitles':1,'quality_issues':1,'translation_candidates':0,'unmatched_files':0},
   'episodes':[{'episode':'series S01E01','status':'inceleme','videos':['video.mkv'],'tr':['tr.srt'],'source':['en.srt'],'unknown':[],'quality':[{'type':'Hızlı okuma','severity':'Orta','start_ms':1000,'end_ms':2000}],'missing_candidates':[],'notes':[]},
    {'episode':'series S01E02','status':'inceleme','videos':['video2.mkv'],'tr':[],'source':[],'unknown':[],'quality':[],'missing_candidates':[],'notes':['Türkçe SRT eksik']}],
   'issues':[{'type':'kimlik_belirsiz','file':'unknown-name.srt','detail':'Dizi ve bölüm kimliği okunamadı.'}],'root':'test'}
  self.panel=SezonDenetimPaneli(None,self.report);self.panel.show();self.app.processEvents()
 def tearDown(self):dispose_widget(self.panel);self.panel=None
 def test_readonly_details(self):
  self.assertTrue(self.panel.details.isReadOnly())
  self.assertEqual(self.panel.table.rowCount(),2)
  self.assertEqual(self.panel.table.editTriggers(),W.QAbstractItemView.EditTrigger.NoEditTriggers)
 def test_filter_quality(self):
  self.panel.filter.setCurrentIndex(3);self.assertEqual(self.panel.table.rowCount(),1)
  self.assertEqual(self.panel.visible_rows[0]['episode'],'series S01E01')
 def test_filter_missing(self):
  self.panel.filter.setCurrentIndex(2);self.assertEqual(self.panel.table.rowCount(),0)
 def test_unknown_files_have_a_dedicated_filter_and_are_not_openable(self):
  self.panel.filter.setCurrentIndex(5)
  self.assertEqual(self.panel.table.rowCount(),1)
  self.assertEqual(self.panel.visible_rows[0]['issue']['file'],'unknown-name.srt')
  self.assertIn('unknown-name.srt',self.panel.details.toPlainText())
  self.assertFalse(self.panel.open_button.isEnabled())
 def test_export_cancel_does_not_write(self):
  with patch('SezonDenetimPaneli.W.QFileDialog.getSaveFileName',return_value=('','')):
   self.panel.export('csv')
if __name__=='__main__':unittest.main()
