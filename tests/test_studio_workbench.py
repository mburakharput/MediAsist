"""Workbench regressions use synthetic subtitles and private settings."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'uygulama'), str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI

class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = UI.W.QApplication.instance() or UI.W.QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT/'tests')
        self.addCleanup(self.tmp.cleanup)
        self.a = Path(self.tmp.name)/'first.srt'
        self.b = Path(self.tmp.name)/'second.srt'
        for p in (self.a, self.b):
            p.write_text('1\n00:00:01,000 --> 00:00:03,000\nÖrnek altyazı\n', encoding='utf8')
        self.window = UI.MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.page = self.window.studio
        self.page.add_paths([self.a])

    def test_layout_callback_ignores_deleted_qt_child_wrapper(self):
        from unittest.mock import patch
        import shiboken6
        real_is_valid = shiboken6.isValid
        tab = self.window.studio_tabs
        with patch.object(UI.shiboken6, 'isValid', side_effect=lambda obj: False if obj is tab else real_is_valid(obj)):
            self.window.adapt_layouts()

    def test_one_file_is_single_and_two_distinct_files_open_two_columns(self):
        workspace = self.window.studio_workspace
        self.assertIsNone(workspace.secondary)
        self.assertFalse(workspace.dual_toggle.isChecked())
        self.assertFalse(workspace.dual_toggle.isEnabled())
        self.page.add_paths([self.a])
        self.assertIsNone(workspace.secondary)
        self.page.add_paths([self.b])
        self.assertTrue(workspace.dual_toggle.isChecked())
        self.assertEqual(workspace.primary.path, self.a.resolve())
        self.assertEqual(workspace.secondary.path, self.b.resolve())

    def test_video_and_table_share_workbench_and_keep_player(self):
        p = self.page
        self.assertEqual(p.workbench.count(), 2)
        self.assertIs(p.workbench.widget(0), p.video_panel)
        self.assertIs(p.workbench.widget(1), p.lines)
        player = p.video_panel.player
        p.open_video_preview = lambda: None
        self.assertIs(p.video_panel.player, player)
        self.assertEqual(p.preview_split.minimumHeight(), 0)

    def test_collapsing_secondary_tools_preserves_draft_and_effect_settings(self):
        p = self.page
        p.text.setPlainText('Kaydedilmemiş Türkçe taslak')
        p.ass_controls['fields']['size'].setValue(64)
        before = self.a.read_bytes()
        for toggle in (p.recap_toggle, p.transform_toggle):
            toggle.setChecked(True)
            toggle.setChecked(False)
        self.assertEqual(p.text.toPlainText(), 'Kaydedilmemiş Türkçe taslak')
        self.assertEqual(p.ass_controls['fields']['size'].value(), 64)
        self.assertEqual(self.a.read_bytes(), before)

    def test_narrow_and_wide_layout_keep_selection_and_editor(self):
        p = self.page
        p.workbench.show()
        for width, orientation in ((700, UI.C.Qt.Orientation.Horizontal),
                                   (1200, UI.C.Qt.Orientation.Horizontal)):
            p.workbench.resize(width, 650)
            p.workbench.resizeEvent(UI.G.QResizeEvent(UI.C.QSize(width,650),UI.C.QSize(700,650)))
            self.app.processEvents()
            self.assertEqual(p.workbench.orientation(), orientation)
            self.assertEqual(p.active_row, 0)
            self.assertEqual(p.text.toPlainText(), 'Örnek altyazı')
        self.assertTrue(p.start.accessibleName())
        self.assertTrue(p.end.accessibleName())

    def test_two_columns_keep_independent_tools_and_drafts(self):
        self.page.add_paths([self.b])
        other = self.window.studio_workspace.secondary
        self.page.text.setPlainText('Sol taslak')
        other.text.setPlainText('Sağ taslak')
        self.page.transform_toggle.setChecked(True)
        self.assertFalse(other.transform_toggle.isChecked())
        self.assertEqual(self.page.text.toPlainText(), 'Sol taslak')
        self.assertEqual(other.text.toPlainText(), 'Sağ taslak')

    def test_selected_words_are_formatted_without_changing_rest_of_line(self):
        p = self.page
        original = 'Bazen yeniden başlamak gerekir.'
        p.text.setPlainText(original)
        self.assertTrue(p.commit())
        cursor = p.text.textCursor()
        cursor.setPosition(6)
        cursor.setPosition(22, UI.G.QTextCursor.MoveMode.KeepAnchor)
        p.text.setTextCursor(cursor)
        self.assertEqual(p.format_scope.currentText(), 'Seçili metin')
        p.format_action.choose('Kalın')
        self.assertEqual(p.cues[0]['text'], 'Bazen <b>yeniden başlamak</b> gerekir.')
        p.undo()
        self.assertEqual(p.cues[0]['text'], original)

    def test_clicking_row_seeks_to_start_without_editing_subtitle(self):
        from unittest.mock import patch
        p=self.page;panel=p.video_panel;panel.path=self.a
        p.cues.append(dict(start=5000,end=7000,text='İkinci satır'))
        p.render();before=self.a.read_bytes()
        with patch.object(panel.player,'duration',return_value=10000),patch.object(panel.player,'play') as play,patch.object(panel.player,'setPosition') as seek:
            p.lines.setCurrentCell(1,3);p.lines.cellClicked.emit(1,3)
            play.assert_called_once();seek.assert_called_once_with(5000)
        self.assertEqual(p.text.toPlainText(),'İkinci satır')
        self.assertEqual(self.a.read_bytes(),before)

    def test_cancelled_row_change_keeps_draft_and_does_not_seek(self):
        from unittest.mock import patch
        p=self.page;panel=p.video_panel;panel.path=self.a
        p.cues.append(dict(start=5000,end=7000,text='İkinci satır'));p.render()
        p.text.setPlainText('Kaydedilmemiş taslak')
        with patch.object(UI.W.QMessageBox,'question',return_value=UI.W.QMessageBox.StandardButton.Cancel),patch.object(panel.player,'setPosition') as seek:
            p.lines.setCurrentCell(1,3);p.lines.cellClicked.emit(1,3)
            seek.assert_not_called()
        self.assertEqual(p.active_row,0);self.assertEqual(p.text.toPlainText(),'Kaydedilmemiş taslak')
