"""Speech gap UI smoke: real Qt on Windows, no actual media decoding required."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from qt_test_lifecycle import dispose_widget, dispose_app

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from KonusmaBoslukPaneli import KonusmaBoslukPaneli
except ImportError:
    W = None
    KonusmaBoslukPaneli = None


class FakePage:
    def __init__(self):
        self.path = Path('test.srt')
        self.video_panel = None
        self.dirty = False
    def is_dirty(self):
        return self.dirty

class FakeOwner:
    def __init__(self):
        self.called = 0
        self.function = None
        self.done = None
    def run_task(self, function, completed):
        self.called += 1
        self.function = function
        self.done = completed
        return True

class FakeWorkspace:
    def __init__(self):
        self.owner = FakeOwner()

@unittest.skipUnless(W is not None, 'PySide6 gerekli')
class SpeechGapPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)

    def setUp(self):
        self.workspace=FakeWorkspace()
        self.page=FakePage()
        self.panel=KonusmaBoslukPaneli(self.workspace)
        self.panel.set_page(self.page)
        self.panel.video='test.mkv'

    def tearDown(self):
        dispose_widget(self.panel)
        self.panel = None
        self.page = None
        self.workspace = None

    def test_missing_video_disables_start(self):
        self.panel.set_page(self.page)
        self.assertFalse(self.panel.start_button.isEnabled())
        self.assertFalse(self.panel.start())
        self.assertEqual(self.workspace.owner.called, 0)

    def test_dirty_edits_block_analysis(self):
        self.page.dirty=True
        self.assertFalse(self.panel.start())
        self.assertIn('kaydedin', self.panel.status.text())
        self.assertEqual(self.workspace.owner.called, 0)

    def test_start_uses_application_worker_and_disables_double_click(self):
        self.assertTrue(self.panel.start())
        self.assertEqual(self.workspace.owner.called, 1)
        self.assertFalse(self.panel.start_button.isEnabled())
        self.assertFalse(self.panel.start())
        with patch('KonusmaBoslukAnalizi.video_ile_incele', return_value={'adaylar': []}) as mock:
            self.workspace.owner.function(None, None)
            self.assertEqual(mock.call_args.args[:2], ('test.mkv', 'test.srt'))
        self.workspace.owner.done({'adaylar': [], 'ses_kanali': 'Kanal 0'})
        self.assertFalse(self.panel.running)
        self.assertIn('0 altyazısız', self.panel.status.text())

    def test_readonly_results_and_selection(self):
        self.panel.populate({'adaylar':[{'baslangic_ms':2000,'bitis_ms':5000,
                          'konusma_orani':0.81,'aciklama':'İnceleme gerekir.'}], 'ses_kanali':'Kanal 0'})
        self.assertEqual(self.panel.table.rowCount(),1)
        self.assertTrue(self.panel.details.isReadOnly())
        self.assertIn('İnceleme gerekir.', self.panel.details.toPlainText())
        self.assertEqual(self.panel.table.item(0,0).text(),'00:00:02.000')

    def test_stale_results_not_presented(self):
        self.assertTrue(self.panel.start())
        self.page.path=Path('other.srt')
        self.workspace.owner.done({'adaylar':[{'baslangic_ms':1000,'bitis_ms':2000,'konusma_orani':1}]})
        self.assertEqual(self.panel.table.rowCount(),0)
        self.assertIn('değişti',self.panel.status.text())

if __name__=='__main__': unittest.main()
