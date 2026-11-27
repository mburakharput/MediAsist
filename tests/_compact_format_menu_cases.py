"""Real popup interactions keep formatting scope and editor selections intact."""
import os, sys, tempfile, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'uygulama'), str(ROOT/'tests')]
import _isolation
from PySide6 import QtCore as C, QtWidgets as W, QtTest as T
import ModernArayuz as UI
from AltyaziBicimIslemleri import ACTIONS


class CompactFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'tests')
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name)/'sample.srt'
        self.source.write_text('1\n00:00:01,000 --> 00:00:03,000\nMerhaba dünya\n\n2\n00:00:04,000 --> 00:00:06,000\nİkinci satır\n', encoding='utf8')
        self.owner = W.QMainWindow()
        self.owner.open_review = lambda: None
        self.page = UI.StudioPage(self.owner)
        self.owner.setCentralWidget(self.page)
        self.owner.resize(1100, 800)
        self.owner.show()
        self.page.load_path(self.source)
        self.app.processEvents()
        self.picker = self.page.format_action
        self.addCleanup(self.owner.deleteLater)

    def test_popup_is_hidden_until_requested_and_has_horizontal_categories(self):
        self.assertFalse(self.picker.popup.isVisible())
        T.QTest.mouseClick(self.picker, C.Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(self.picker.popup.isVisible())
        self.assertEqual(self.picker.tabs.count(), 6)
        self.assertEqual(set(self.picker.action_buttons), set(ACTIONS))
        self.assertLessEqual(self.picker.popup.width(), 520)
        self.assertLessEqual(self.picker.popup.height(), 360)
        self.assertGreaterEqual(self.picker.popup.width(), min(420,self.picker.screen().availableGeometry().width()-24))
        self.assertTrue(self.picker.screen().availableGeometry().contains(self.picker.popup.geometry()))
        self.picker.hidePopup()

    def test_popup_matches_trigger_width_and_has_no_close_cross(self):
        self.picker.showPopup();self.app.processEvents()
        self.assertGreaterEqual(self.picker.popup.width(),self.picker.width())
        self.assertTrue(self.picker.screen().availableGeometry().contains(self.picker.popup.geometry()))
        self.assertFalse([button for button in self.picker.popup.findChildren(W.QToolButton) if button.text()=='×'])
        T.QTest.mouseClick(self.picker,C.Qt.MouseButton.LeftButton);self.app.processEvents()
        self.assertFalse(self.picker.popup.isVisible())
        self.picker.showPopup();self.app.processEvents()
        T.QTest.mouseClick(self.page.text,C.Qt.MouseButton.LeftButton);self.app.processEvents()
        self.assertFalse(self.picker.popup.isVisible())

    def test_click_applies_only_selected_editor_text_and_closes(self):
        self.page.format_scope.setCurrentText('Seçili metin')
        cursor = self.page.text.textCursor()
        cursor.setPosition(8)
        cursor.setPosition(13, cursor.MoveMode.KeepAnchor)
        self.page.text.setTextCursor(cursor)
        self.picker.showPopup()
        self.app.processEvents()
        T.QTest.mouseClick(self.picker.action_buttons['İtalik'], C.Qt.MouseButton.LeftButton)
        self.assertFalse(self.picker.popup.isVisible())
        self.assertEqual(self.page.cues[0]['text'], 'Merhaba <i>dünya</i>')
        self.assertEqual(self.page.cues[1]['text'], 'İkinci satır')

    def test_position_grid_keeps_multiple_table_rows_selected(self):
        self.page.lines.setCurrentCell(0, 3)
        self.page.lines.cellClicked.emit(0, 3)
        flags = C.QItemSelectionModel.SelectionFlag.Select | C.QItemSelectionModel.SelectionFlag.Rows
        self.page.lines.selectionModel().select(self.page.lines.model().index(1,0), flags)
        self.picker.showPopup()
        self.picker.tabs.setCurrentIndex(2)
        self.app.processEvents()
        T.QTest.mouseClick(self.picker.action_buttons['Üste al'], C.Qt.MouseButton.LeftButton)
        self.assertTrue(all(cue['text'].startswith('{'+chr(92)+'an8}') for cue in self.page.cues))
        self.assertEqual(len(self.page.lines.selectionModel().selectedRows()), 2)

    def test_escape_closes_without_applying(self):
        before = [cue.copy() for cue in self.page.cues]
        self.picker.showPopup()
        self.app.processEvents()
        T.QTest.keyClick(self.picker.tabs, C.Qt.Key.Key_Escape)
        self.app.processEvents()
        self.assertFalse(self.picker.popup.isVisible())
        self.assertEqual(self.page.cues, before)

class WorkspaceSpaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])
    def test_navigation_uses_top_space_and_stop_remains_available(self):
        window = UI.MainWindow()
        self.addCleanup(window.deleteLater)
        window.resize(1280,800);window.show();self.app.processEvents()
        self.assertIsNone(window.findChild(W.QFrame, 'topbar'))
        for name in ('Arşiv Düzenleyici','İsimlendirme','Altyazı Stüdyosu','MKV Merkezi','Kurtarma Merkezi'):
            window.navigate(name);self.app.processEvents()
            self.assertEqual(window.current_menu,name)
            self.assertEqual(window.stack.y(),0)
        window.stop_button.show();self.app.processEvents()
        self.assertTrue(window.statusBar().isAncestorOf(window.stop_button))
        self.assertTrue(window.stop_button.isVisible())

    def test_brand_is_stacked_and_active_navigation_is_exclusive(self):
        window=UI.MainWindow();self.addCleanup(window.deleteLater)
        window.show();self.app.processEvents()
        self.assertFalse(window.logo_label.pixmap().isNull())
        self.assertEqual(window.brand_name.text(),'MediAsist')
        self.assertGreater(window.brand_name.y(),window.logo_label.y())
        self.assertLess(window.logo_label.y(),20)
        for name,button in window.nav.items():
            button.click();self.app.processEvents()
            self.assertEqual([key for key,b in window.nav.items() if b.isChecked()],[name])
        self.assertIn('background: #007f92',UI.STYLE)

    def test_studio_has_one_import_button_and_short_descriptive_tabs(self):
        from unittest.mock import patch
        window=UI.MainWindow();self.addCleanup(window.deleteLater)
        page=window.studio
        texts=[b.text() for b in page.findChildren(W.QPushButton)]
        self.assertNotIn('SRT dosyası aç',texts)
        self.assertNotIn('Dosya / klasör / ZIP / RAR ekle',texts)
        self.assertEqual(texts.count('Altyazı ekle'),1)
        with patch('MedyaSecimi.choose_media') as choose:
            page.add_subtitle_button.click();choose.assert_called_once_with(window,'Altyazı Stüdyosu',studio_page=page)
        self.assertFalse(page.remove_input_button.isEnabled())
        self.assertEqual([window.studio_tabs.tabText(i) for i in range(3)],['Düzenleme','Eşleştirme','Toplu senkron'])
        self.assertTrue(all(window.studio_tabs.tabToolTip(i) for i in range(3)))

    def test_naming_toolbar_balances_columns_without_overlap(self):
        window=UI.MainWindow();self.addCleanup(window.deleteLater)
        window.show();window.navigate('İsimlendirme')
        for width in (980,1280,1600):
            window.resize(width,800);self.app.processEvents();window.adapt_layouts();self.app.processEvents()
            grid=window.naming.command_grid
            self.assertLessEqual(grid._columns,3)
            controls=window.naming.toolbar_controls
            for index,control in enumerate(controls):
                self.assertGreaterEqual(control.width(),control.minimumSizeHint().width())
                for other in controls[index+1:]:self.assertFalse(control.geometry().intersects(other.geometry()))

    def test_profile_picker_is_read_only_and_creation_preserves_existing_names(self):
        import copy
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder,patch.object(UI,'PROFILE_FILE',Path(folder)/'profiles.json'):
            window=UI.MainWindow();self.addCleanup(window.deleteLater);page=window.naming
            self.assertFalse(page.profile.isEditable())
            before=copy.deepcopy(page.profiles)
            self.assertTrue(page.create_profile('Benim profilim'))
            for name in before:self.assertEqual(page.profiles[name],before[name])
            self.assertEqual(page.profile.currentText(),'Benim profilim')
            self.assertGreaterEqual(window.archive.profiles.findText('Benim profilim'),0)
            with patch.object(UI.W.QMessageBox,'warning'):
                self.assertFalse(page.create_profile('Benim profilim'))
            self.assertEqual(len(page.profiles),len(before)+1)
            with patch.object(UI.W.QInputDialog,'getText',return_value=('',False)):
                index=page.profile.findData('create_profile');page.profile.setCurrentIndex(index);page.profile.activated.emit(index)
            self.assertEqual(page.profile.currentText(),'Benim profilim')
