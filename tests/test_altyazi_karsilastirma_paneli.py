"""Karşılaştırma paneli: yalnız arayüz testi (Qt kurulu değilse atlanır)."""
import copy
import os
import sys
import unittest
from qt_test_lifecycle import dispose_widget, dispose_app
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from AltyaziKarsilastirmaPaneli import KarsilastirmaPaneli
except ImportError:
    W = None
    KarsilastirmaPaneli = None


class FakeEditor:
    def __init__(self, path, cues):
        self.path = Path(path)
        self.cues = cues

    def editor_dirty(self):
        return False


@unittest.skipUnless(W is not None, 'PySide6 gerekli')
class KarsilastirmaPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)

    def setUp(self):
        self.a = FakeEditor('a.srt', [dict(start=1000, end=3000, text='Hello'),
                                      dict(start=6000, end=8000, text='Missing')])
        self.b = FakeEditor('b.srt', [dict(start=1000, end=3000, text='Merhaba'),
                                      dict(start=9000, end=10000, text='Extra')])
        self.before = copy.deepcopy((self.a.cues, self.b.cues))
        self.panel = KarsilastirmaPaneli(self.a, self.b)

    def tearDown(self):
        dispose_widget(self.panel)
        self.panel = None

    def test_results_and_read_only(self):
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(), 3)
        self.assertTrue(self.panel.details.isReadOnly())
        self.assertEqual((self.a.cues, self.b.cues), self.before)
        self.assertIn('hedefte yok', self.panel.summary.text())

    def test_recompute_after_offset(self):
        self.panel.refresh()
        self.assertEqual(len(self.panel.results), 3)
        self.b.cues = [dict(start=0, end=2000, text='Merhaba')]
        self.panel.offset.setValue(1000)
        self.panel.refresh()
        self.assertEqual(self.panel.results[0].durum, 'eslesti')

    def test_candidate_filter_and_read_only(self):
        self.panel.refresh()
        self.assertEqual(len(self.panel.candidates), 1)
        self.assertIn('İnceleme adayı: 1', self.panel.summary.text())
        self.panel.only_candidates.setChecked(True)
        self.assertTrue(self.panel.table.isRowHidden(0))
        self.assertFalse(self.panel.table.isRowHidden(1))
        self.assertTrue(self.panel.table.isRowHidden(2))
        self.assertEqual((self.a.cues, self.b.cues), self.before)
        self.panel.table.setCurrentCell(1, 0)
        self.assertIn('İnceleme uyarısı', self.panel.details.toPlainText())

    def test_missing_input(self):
        self.b.path = None
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(), 0)
        self.assertIn('iki ayrı SRT', self.panel.summary.text())

    def test_invalid_input_no_crash(self):
        self.b.cues = [dict(start=3000, end=1000, text='Bad')]
        self.panel.refresh()
        self.assertEqual(self.panel.table.rowCount(), 0)
        self.assertIn('yapılamadı', self.panel.summary.text())


if __name__ == '__main__':
    unittest.main()
