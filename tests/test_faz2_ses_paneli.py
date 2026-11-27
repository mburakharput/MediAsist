"""Faz 2 Qt ses inceleme kararları; gerçek Windows PySide6 testleri."""
import os,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from qt_test_lifecycle import dispose_widget, dispose_app
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
try:
 from PySide6 import QtWidgets as W
 from KonusmaBoslukPaneli import KonusmaBoslukPaneli
except ImportError:
 W=None

@unittest.skipUnless(W is not None,'Windows/PySide6 gerekli')
class Phase2SpeechPanelTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  existing = W.QApplication.instance()
  cls._owns_app = existing is None
  cls.app = existing or W.QApplication([])
 @classmethod
 def tearDownClass(cls):
  dispose_app(cls)
 def setUp(self):
  self.ws=SimpleNamespace(review_summary_panel=None)
  self.panel=KonusmaBoslukPaneli(self.ws)
  self.panel.populate({'adaylar':[{'baslangic_ms':1000,'bitis_ms':3200,'konusma_orani':.72,
                    'guven':'dusuk','riskler':['Arka plan sesi olabilir.']}],'ses_kanali':'Kanal 0'})
 def tearDown(self):
  dispose_widget(self.panel)
  self.panel = None
  self.ws = None
 def test_status_and_risks(self):
  self.assertEqual(self.panel.table.columnCount(),5)
  self.assertEqual(self.panel.table.item(0,3).text(),'Düşük')
  self.assertIn('Arka plan',self.panel.details.toPlainText())
 def test_mark_and_clear(self):
  self.assertTrue(self.panel.mark_selected('incelendi'))
  self.assertEqual(self.panel.decisions[0],'incelendi')
  self.assertTrue(self.panel.mark_selected('yok_sayildi'))
  self.assertEqual(self.panel.decisions[0],'yok_sayildi')
  self.assertTrue(self.panel.mark_selected('bekliyor'))
  self.assertNotIn(0,self.panel.decisions)
 def test_new_result_clears_previous_decisions(self):
  self.panel.mark_selected('incelendi')
  self.panel.populate({'adaylar':[]})
  self.assertEqual(self.panel.decisions,{})
 def test_unknown_decision_rejected(self):
  with self.assertRaises(ValueError):self.panel.mark_selected('tamamlandi')

if __name__=='__main__':unittest.main()
