"""Faz 3 Windows Qt: filtre, karar, güvenli önizleme ve güncellik testleri."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from qt_test_lifecycle import dispose_app, dispose_widget
try:
    from PySide6 import QtWidgets as W
    from OrtakIncelemePaneli import OrtakIncelemePaneli
except ImportError:
    W = None
    OrtakIncelemePaneli = None


@unittest.skipUnless(W is not None, 'PySide6 gerekli')
class Faz3FullQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.source = Path(self.folder.name) / 'hedef.srt'
        self.source.write_bytes(b'initial srt')
        self.page = NS(path=self.source,
                       cues=[dict(start=1000, end=3200, text='Birinci'),
                             dict(start=3150, end=5300, text='İkinci')],
                       active_row=-1, saved_raw=b'initial srt',
                       editor_dirty=lambda: False,
                       is_dirty=lambda: False)
        self.ws = NS(primary=self.page, secondary=None, active=self.page,
                     compare_panel=None, speech_panel=None)
        self.panel = OrtakIncelemePaneli(self.ws)
        self.panel.refresh()

    def tearDown(self):
        dispose_widget(self.panel)
        self.panel = None
        self.folder.cleanup()

    def _quality_row(self, kind='Zaman çakışması'):
        for index, item in enumerate(self.panel.rows):
            if item.kalite_turu == kind:
                self.panel.filter.setCurrentIndex(0)
                self.panel.severity_filter.setCurrentIndex(0)
                self.panel.decision_filter.setCurrentIndex(0)
                self.panel.table.setCurrentCell(index, 0)
                return index
        self.fail(f'Bulgu bulunamadı: {kind}')

    def test_severity_filter_shows_only_high(self):
        ix = self.panel.severity_filter.findData('Yüksek')
        self.panel.severity_filter.setCurrentIndex(ix)
        self.assertTrue(any(not self.panel.table.isRowHidden(i)
                            for i in range(self.panel.table.rowCount())))
        self.assertTrue(all(row.onem == 'Yüksek' for i, row in enumerate(self.panel.rows)
                            if not self.panel.table.isRowHidden(i)))

    def test_quality_decision_is_memory_only_and_refreshable(self):
        self._quality_row()
        before = self.source.read_bytes()
        self.assertTrue(self.panel.set_quality_decision('incelendi'))
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(self.panel.rows[self.panel.table.currentRow()].inceleme_durumu, 'incelendi')
        self.panel.refresh()
        self.assertIn('incelendi', [x.inceleme_durumu for x in self.panel.rows])
        ix = self.panel.decision_filter.findData('incelendi')
        self.panel.decision_filter.setCurrentIndex(ix)
        self.assertTrue(all(x.inceleme_durumu == 'incelendi'
                            for i,x in enumerate(self.panel.rows)
                            if not self.panel.table.isRowHidden(i)))

    def test_reset_decision(self):
        self._quality_row()
        self.assertTrue(self.panel.set_quality_decision('yok_sayildi'))
        self.assertTrue(self.panel.set_quality_decision('bekliyor'))
        self.assertEqual(self.panel._quality_decisions, {})

    def test_new_cues_invalidate_decisions(self):
        self._quality_row()
        self.assertTrue(self.panel.set_quality_decision('incelendi'))
        self.page.cues[0]['text'] = 'Yeni değer'
        self.panel.refresh()
        self.assertEqual(self.panel._quality_decisions, {})
        self.assertTrue(all(x.inceleme_durumu == 'bekliyor' for x in self.panel.rows
                            if x.tur == 'kalite_uyarisi'))

    def test_external_change_invalidates_review_decision(self):
        self._quality_row()
        self.assertTrue(self.panel.set_quality_decision('incelendi'))
        self.source.write_bytes(b'changed outside')
        self.assertFalse(self.panel.set_quality_decision('yok_sayildi'))
        self.assertEqual(self.panel._quality_decisions, {})
        self.panel.refresh()
        self.assertEqual(self.panel._quality_decisions, {})

    def test_stale_decision_blocked_before_refresh(self):
        self._quality_row()
        self.page.cues[0]['text'] = 'Kayıttan sonra farklı'
        self.assertFalse(self.panel.set_quality_decision('incelendi'))
        self.assertEqual(self.panel._quality_decisions, {})

    def test_overlap_preview_calls_existing_engine_and_does_not_auto_apply(self):
        self._quality_row()
        with patch('StudioAraclari.preview', return_value=False) as preview:
            self.assertFalse(self.panel.preview_quality_fix())
        self.assertEqual(preview.call_count, 1)
        args = preview.call_args.args
        self.assertIs(args[0], self.page)
        self.assertNotEqual(args[2], self.page.cues)
        self.assertEqual(self.source.read_bytes(), b'initial srt')

    def test_changed_external_file_blocks_preview(self):
        self._quality_row()
        self.source.write_bytes(b'externally modified')
        with patch.object(W.QMessageBox, 'warning') as warning, \
             patch('StudioAraclari.preview') as preview:
            self.assertFalse(self.panel.preview_quality_fix())
        warning.assert_called_once()
        preview.assert_not_called()

    def test_non_overlap_has_no_automatic_fix(self):
        self.page.cues = [dict(start=1000, end=1100, text='A' * 50)]
        self.panel.refresh()
        self._quality_row('Çok kısa gösterim')
        self.assertFalse(self.panel.preview_button.isEnabled())


if __name__ == '__main__':
    unittest.main()
