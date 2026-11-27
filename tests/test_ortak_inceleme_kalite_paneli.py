"""Faz 1 adım 7: birleşik panel kalite bulgusu görünürlüğü."""
import os,sys,unittest
from pathlib import Path
from types import SimpleNamespace
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from OrtakIncelemePaneli import OrtakIncelemePaneli
except ImportError:
    W = None
    OrtakIncelemePaneli = None

@unittest.skipUnless(W is not None,'PySide6 gerekli')
class PanelQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = W.QApplication.instance() or W.QApplication([])
    def setUp(self):
        self.page=SimpleNamespace(path=Path('test.srt'), cues=[dict(start=1000,end=1100,text='A'*50)],
                                  active_row=-1)
        self.ws=SimpleNamespace(primary=self.page,secondary=None,active=self.page,
                                compare_panel=None,speech_panel=None)
        self.panel=OrtakIncelemePaneli(self.ws)
    def tearDown(self): self.panel.close()
    def test_quality_visible_and_readonly(self):
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(),3)
        self.assertIn('3 kalite uyarısı',self.panel.status.text())
        self.assertTrue(self.panel.details.isReadOnly())
    def test_quality_filter(self):
        self.panel.refresh()
        idx=self.panel.filter.findData('kalite_uyarisi')
        self.assertGreaterEqual(idx,0)
        self.panel.filter.setCurrentIndex(idx)
        self.assertEqual(sum(not self.panel.table.isRowHidden(i) for i in range(self.panel.table.rowCount())),3)
    def test_edit_reflected_after_refresh(self):
        self.panel.refresh()
        self.page.cues=[dict(start=1000,end=3000,text='Temiz')]
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(),0)

if __name__=='__main__': unittest.main()
