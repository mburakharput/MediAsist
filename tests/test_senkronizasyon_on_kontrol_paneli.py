"""Faz 2 senkronizasyon uyarısının Qt sunumu (Windows kabul testi)."""
import os
import sys
import unittest
from pathlib import Path
from qt_test_lifecycle import dispose_widget, dispose_app
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from AltyaziKarsilastirmaPaneli import KarsilastirmaPaneli
except ImportError:
    W = None
    KarsilastirmaPaneli = None


def cues(delay):
    return [{'start': 10000+i*4500+delay, 'end': 11800+i*4500+delay,
             'text': f'Satır {i}'} for i in range(9)]


class Editor:
    def __init__(self, path, data):
        self.path=Path(path)
        self.cues=data

    def editor_dirty(self):
        return False


@unittest.skipUnless(W is not None, 'PySide6 gerekli')
class SenkronizasyonOnKontrolPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)

    def setUp(self):
        self.source=Editor('source.srt', cues(0))
        self.target=Editor('target.srt', cues(-3000))
        self.panel=KarsilastirmaPaneli(self.source, self.target)

    def tearDown(self):
        dispose_widget(self.panel)
        self.panel = None
        self.source = None
        self.target = None

    def test_oneri_gorunur_ama_uygulanmaz(self):
        original=[dict(x) for x in self.target.cues]
        self.panel.refresh()
        self.assertIn('Olası sabit zaman kayması: +3000 ms',self.panel.summary.text())
        self.assertEqual(self.panel.offset.value(),0)
        self.assertEqual(self.target.cues,original)

    def test_manuel_kayma_varken_oneri_gizlenir(self):
        self.panel.offset.setValue(3000)
        self.panel.refresh()
        self.assertNotIn('Olası sabit zaman kayması:',self.panel.summary.text())


if __name__ == '__main__':
    unittest.main()
