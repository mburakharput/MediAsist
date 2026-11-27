"""Faz 1 adım 6: PySide6 ortak inceleme paneli dumansız testleri."""
import os
import sys
import unittest
from qt_test_lifecycle import dispose_widget, dispose_app
from pathlib import Path
from types import SimpleNamespace
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from OrtakIncelemePaneli import OrtakIncelemePaneli
except ImportError:
    W = None
    OrtakIncelemePaneli = None
from EksikCeviriAnalizi import IncelemeAdayi


@unittest.skipUnless(W is not None, 'PySide6 gerekli')
class UnifiedPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)

    def setUp(self):
        srt=Path('target.srt')
        self.source=SimpleNamespace(path=Path('source.srt'),cues=[])
        self.target=SimpleNamespace(path=srt,cues=[])
        self.comparison=SimpleNamespace(primary=self.source,secondary=self.target,
            results=[object()],comparison_fingerprint=(self.source.cues,self.target.cues),candidates=[IncelemeAdayi(0,'olasi_eksik_ceviri','Olası eksik',(0,),(),1000,2400)])
        self.speech=SimpleNamespace(result={'adaylar':[{'baslangic_ms':2100,'bitis_ms':3700}]},
            result_srt=str(srt),result_video='video.mkv',active_page=self.target,
            video='video.mkv',running=False)
        self.workspace=SimpleNamespace(compare_panel=self.comparison,speech_panel=self.speech,
                                       primary=self.source,secondary=self.target,active=self.target)
        self.panel=OrtakIncelemePaneli(self.workspace)

    def tearDown(self):
        dispose_widget(self.panel)
        self.panel = None
        self.workspace = None
        self.comparison = None
        self.speech = None
        self.source = None
        self.target = None

    def test_merges_sources_and_readonly(self):
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(),2)
        self.assertTrue(self.panel.details.isReadOnly())
        # Kolon 3 önem, kolon 5 ilişkili bulgu (Faz 3 tablo düzeni).
        self.assertEqual(self.panel.table.horizontalHeaderItem(5).text(), 'İlişkili bulgu')
        self.assertIn('Zaman yakınlığı', self.panel.table.item(0, 5).text())
        self.assertEqual(self.panel.table.item(0, 3).text(), '—')

    def test_filters_by_kind(self):
        self.panel.refresh()
        self.panel.filter.setCurrentIndex(1)
        self.assertEqual(sum(not self.panel.table.isRowHidden(i) for i in range(2)),1)

    def test_stale_speech_not_shown(self):
        self.speech.active_page.path=Path('changed.srt')
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(),1)

    def test_invalidated_compare_not_shown(self):
        self.comparison.results=[]
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(),1)

    def test_invalidate_clears(self):
        self.panel.refresh()
        self.panel.invalidate()
        self.assertEqual(self.panel.table.rowCount(),0)
        self.assertEqual(self.panel.rows,[])

if __name__=='__main__':unittest.main()
