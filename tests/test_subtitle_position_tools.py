import copy
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
from AltyaziBicimIslemleri import ACTIONS,POSITION_ACTIONS,transform
from AltyaziMotoru import read_srt
import ModernArayuz as UI

class PositionTests(unittest.TestCase):
    def test_all_nine_positions_preserve_text_and_markup(self):
        for action,n in POSITION_ACTIONS.items():
            with self.subTest(action=action):
                self.assertEqual(transform('<i>Birinci\nİkinci</i>',action,4,8),'{'+chr(92)+'an'+str(n)+'}<i>Birinci\nİkinci</i>')
        self.assertEqual(set(POSITION_ACTIONS.values()),set(range(1,10)))

    def test_replace_remove_and_repeat_do_not_accumulate_codes(self):
        text=r'{\an7}<i>Selam</i>{\an2}'
        self.assertEqual(transform(text,'Üste al'),r'{\an8}<i>Selam</i>')
        self.assertEqual(transform(transform(text,'Üste al'),'Üste al'),r'{\an8}<i>Selam</i>')
        self.assertEqual(transform(text,'Konumu kaldır',6,8),'<i>Selam</i>')

    def test_old_double_backslash_label_works_but_is_never_displayed(self):
        self.assertEqual(transform('Selam',r'Üste al (\\an8)'),r'{\an8}Selam')
        self.assertFalse(any(chr(92) in action for action in ACTIONS))

class StudioSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        self.directory=tempfile.TemporaryDirectory(dir=ROOT/'.test-temp');self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/'sample.srt'
        self.path.write_bytes('1\r\n00:00:01,000 --> 00:00:03,000\r\nMerhaba dünya\r\n\r\n2\r\n00:00:04,000 --> 00:00:06,000\r\nİkinci satır\r\n\r\n3\r\n00:00:07,000 --> 00:00:09,000\r\nDokunma\r\n'.encode('utf-8-sig'))
        self.owner=UI.W.QMainWindow();self.owner.open_review=lambda:None
        self.page=UI.StudioPage(self.owner);self.addCleanup(self.page.deleteLater);self.addCleanup(self.owner.deleteLater)
        self.page.load_path(self.path)
        self.warnings=patch.object(UI.W.QMessageBox,'warning');self.warning=self.warnings.start();self.addCleanup(self.warnings.stop)
        self.info=patch.object(UI.W.QMessageBox,'information');self.information=self.info.start();self.addCleanup(self.info.stop)
    def activate(self,action):
        index=self.page.format_action.findText(action)
        self.assertGreaterEqual(index,0)
        self.page.format_action.setCurrentIndex(index)
        self.page.format_action.activated.emit(index)
        self.app.processEvents()
        self.warning.assert_not_called();self.information.assert_not_called()
    def test_group_headings_are_not_actions_and_cannot_be_selected(self):
        from AltyaziBicimIslemleri import ACTION_GROUPS
        before=copy.deepcopy(self.page.cues)
        self.page.apply_format()
        self.assertEqual(self.page.cues,before)
        for group in ACTION_GROUPS:
            index=self.page.format_action.findText(group)
            item=self.page.format_action.model().item(index)
            self.assertFalse(item.isEnabled())
            self.assertFalse(item.isSelectable())
            self.assertNotEqual(self.page.format_action.itemData(index),'action')

    def test_click_table_row_and_choose_action_without_text_selection(self):
        self.page.lines.setCurrentCell(0,3);self.page.lines.cellClicked.emit(0,3)
        self.assertFalse(self.page.text.textCursor().hasSelection())
        self.activate('Üste al')
        self.assertEqual(self.page.cues[0]['text'],r'{\an8}Merhaba dünya')
        self.assertEqual(read_srt(self.path)[1][0]['text'],r'{\an8}Merhaba dünya')
        self.assertEqual(self.page.cues[0]['start'],1000)
        self.assertEqual(self.page.cues[0]['end'],3000)
    def test_multiple_rows_and_following_actions_keep_selection(self):
        self.page.lines.setCurrentCell(0,3);self.page.lines.cellClicked.emit(0,3)
        flags=UI.C.QItemSelectionModel.SelectionFlag.Select|UI.C.QItemSelectionModel.SelectionFlag.Rows
        self.page.lines.selectionModel().select(self.page.lines.model().index(1,0),flags)
        self.activate('Kalın')
        self.assertEqual([c['text'] for c in self.page.cues],['<b>Merhaba dünya</b>','<b>İkinci satır</b>','Dokunma'])
        self.activate('Alta al')
        self.assertEqual(self.page.cues[1]['text'],r'{\an2}<b>İkinci satır</b>')
        self.assertEqual(self.page.cues[2]['text'],'Dokunma')
    def test_editor_selection_applies_only_to_selected_text(self):
        self.page.lines.setCurrentCell(0,3);self.page.lines.cellClicked.emit(0,3)
        cursor=self.page.text.textCursor();cursor.setPosition(8);cursor.setPosition(13,UI.G.QTextCursor.MoveMode.KeepAnchor);self.page.text.setTextCursor(cursor)
        self.assertEqual(self.page.format_scope.currentText(),'Seçili metin')
        self.activate('İtalik')
        self.assertEqual(self.page.cues[0]['text'],'Merhaba <i>dünya</i>')
    def test_table_click_clears_previous_editor_selection(self):
        cursor=self.page.text.textCursor();cursor.select(UI.G.QTextCursor.SelectionType.Document);self.page.text.setTextCursor(cursor)
        self.page.lines.setCurrentCell(1,3);self.page.lines.cellClicked.emit(1,3)
        self.activate('Kalın')
        self.assertEqual(self.page.cues[1]['text'],'<b>İkinci satır</b>')
        self.assertEqual(self.page.cues[0]['text'],'Merhaba dünya')


class PageNoticeTests(unittest.TestCase):
    def setUp(self):
        self.app=UI.W.QApplication.instance() or UI.W.QApplication([])
        self.window=UI.W.QMainWindow();self.addCleanup(self.window.deleteLater)
        w=self.window
        w.current_menu='Altyazı Stüdyosu';w.notice_panel=UI.W.QFrame(w);w.notice_text=UI.W.QPlainTextEdit(w)
        w.clear_page_notice=lambda:UI.MainWindow.clear_page_notice(w)
        w.stack=UI.W.QStackedWidget();w.page_wrappers={name:UI.W.QWidget() for name in ['Altyazı Stüdyosu','Ayarlar']}
        for page in w.page_wrappers.values():w.stack.addWidget(page)
        w.aux_wrappers={};w.pages=dict(w.page_wrappers);w.nav={};w.crumb=UI.W.QLabel();w.adapt_layouts=lambda:None
    def test_navigation_removes_previous_page_notice(self):
        w=self.window
        UI.MainWindow.show_notice(w,'İşlem uygulanamadı','Önceki sayfanın hatası','warning')
        self.assertFalse(w.notice_panel.isHidden())
        UI.MainWindow.navigate(w,'Ayarlar')
        self.assertTrue(w.notice_panel.isHidden());self.assertEqual(w.notice_text.toPlainText(),'')
        self.assertEqual(w.current_menu,'Ayarlar')
    def test_same_page_keeps_its_notice(self):
        w=self.window;UI.MainWindow.show_notice(w,'Uyarı','Açıklama')
        UI.MainWindow.navigate(w,'Altyazı Stüdyosu')
        self.assertFalse(w.notice_panel.isHidden())
    def test_explicit_application_notice_survives_navigation(self):
        w=self.window;UI.MainWindow.show_notice(w,'Uygulama','Genel durum',scope='application')
        UI.MainWindow.navigate(w,'Ayarlar')
        self.assertFalse(w.notice_panel.isHidden())

if __name__=='__main__':unittest.main()
