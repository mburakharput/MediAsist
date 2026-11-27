"""Faz 2 FPS/kurgu uyarılarının salt okunur Qt kabul testleri."""
import os
import sys
import unittest
from qt_test_lifecycle import dispose_widget, dispose_app
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from AltyaziKarsilastirmaPaneli import KarsilastirmaPaneli
except ImportError:
    W = KarsilastirmaPaneli = None


def rows():
    return [{'start':120000+i*14000,'end':122300+i*14000,'text':str(i)} for i in range(16)]


class Editor:
    def __init__(self,name,cues):
        self.path=Path(name)
        self.cues=cues
    def editor_dirty(self):
        return False


@unittest.skipUnless(W is not None,'PySide6 gerekli')
class KurguFpsPaneliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)
    def setUp(self):
        self.a=Editor('a.srt',rows())
        self.b=Editor('b.srt',[{'start':round(x['start']*24/25),'end':round(x['end']*24/25),'text':x['text']} for x in rows()])
        self.panel=KarsilastirmaPaneli(self.a,self.b)
    def tearDown(self):
        dispose_widget(self.panel)
        self.panel = None
    def test_fps_uyari_gorunur_ama_degisiklik_yok(self):
        original=[dict(x) for x in self.b.cues]
        self.panel.refresh()
        self.assertIn('Olası FPS zaman tabanı farkı',self.panel.summary.text())
        self.assertEqual(self.panel.scale.currentData(),1.)
        self.assertEqual(self.b.cues,original)
    def test_olcek_secilince_uyari_kalkar(self):
        self.panel.scale.setCurrentIndex(1)
        self.panel.refresh()
        self.assertNotIn('Olası FPS zaman tabanı farkı',self.panel.summary.text())
    def test_sure_farki_gosterilir(self):
        self.b.cues=rows()
        for cue in self.b.cues[len(self.b.cues)//2:]:
            cue['start']-=4000; cue['end']-=4000
        self.panel.refresh()
        self.assertIn('Farklı kurgu',self.panel.summary.text())

if __name__=='__main__': unittest.main()
