import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'_runtime'),str(ROOT/'uygulama')]
tempfile.tempdir=str(Path(__file__).resolve().parent)
import _isolation
import ModernArayuz as UI
import ModernModuller as Modules
from MedyaSecimi import collect_videos,MediaPicker

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.folder=self.root/'Series';self.folder.mkdir();self.sub=self.folder/'Season 01';self.sub.mkdir()
        self.first=self.folder/'Show.S01E01.mkv';self.first.write_bytes(b'video');self.second=self.sub/'Show.S01E02.MP4';self.second.write_bytes(b'video');(self.folder/'notes.txt').write_text('text');(self.folder/'example.srt').write_bytes(b'subtitle')
    def tearDown(self):self.temp.cleanup()
    def test_nested_files_deduplicate_parent_child_and_direct_inputs(self):
        result=collect_videos([self.folder,self.sub,self.first,self.second]);self.assertEqual(set(result['paths']),{self.first,self.second});self.assertEqual(result['warnings'],[])
    def test_flat_scan_and_temporary_outputs_excluded(self):
        (self.folder/'.Show.012345abcdef.temp.mkv').write_bytes(b'partial')
        result=collect_videos([self.folder],False);self.assertEqual(result['paths'],[self.first])
    def test_cancellation_and_missing_inputs_reported(self):
        event=threading.Event();event.set();self.assertEqual(collect_videos([self.folder],cancel=event)['paths'],[])
        self.assertTrue(collect_videos([self.root/'missing'])['warnings'])

class MediaUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([]);UI.configure_app(cls.app)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.folder=self.root/'Series';self.folder.mkdir();self.sub=self.folder/'Nested';self.sub.mkdir();self.first=self.folder/'Show.S01E01.mkv';self.first.write_bytes(b'video');self.second=self.sub/'Show.S01E02.mp4';self.second.write_bytes(b'video')
        self.patches=[patch.object(UI,'PROFILE_FILE',self.root/'profiles.json'),patch.object(Modules,'BASE',self.root)]
        for p in self.patches:p.start()
        self.window=UI.MainWindow();self.window.show();self.app.processEvents()
    def tearDown(self):
        self.drain();self.window.review.reviews=[];self.window.studio.path=None;self.window.close();self.window.deleteLater();self.app.processEvents()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def drain(self):
        deadline=time.monotonic()+8
        while self.window._task is not None and time.monotonic()<deadline:self.app.processEvents();time.sleep(.002)
        self.app.processEvents();self.assertIsNone(self.window._task)
    def test_folder_drop_nested_and_repeat_does_not_duplicate(self):
        self.window.navigate('İsimlendirme');self.window.handle_dropped_paths([self.folder]);self.drain();self.assertEqual(len(self.window.naming.rows),2)
        self.window.handle_dropped_paths([self.folder,self.first]);self.drain();self.assertEqual(len(self.window.naming.rows),2)
        self.window.navigate('Arşiv Düzenleyici');self.window.media_recursive=False
        with patch('IceriAktarmaEkrani.enrich',return_value={}):self.window.handle_dropped_paths([self.folder]);self.drain()
        self.assertEqual(len(self.window.archive.rows),1)
    def test_both_add_buttons_use_mixed_picker(self):
        with patch('MedyaSecimi.choose_media') as picker:
            self.window.naming.add();picker.assert_called_with(self.window,'İsimlendirme')
            self.window.archive.add();picker.assert_called_with(self.window,'Arşiv Düzenleyici')
    def test_picker_can_select_file_and_folder_together(self):
        dialog=MediaPicker(self.window);dialog.navigate(self.folder);self.app.processEvents()
        flags=UI.C.QItemSelectionModel.SelectionFlag.Select|UI.C.QItemSelectionModel.SelectionFlag.Rows
        for path in [self.first,self.sub]:
            index=dialog.model.index(str(path));self.assertTrue(index.isValid());dialog.tree.selectionModel().select(index,flags)
        self.assertEqual(set(dialog.selected_inputs()),{self.first,self.sub});dialog.choose_selected();self.assertEqual(set(dialog.paths),{self.first,self.sub});dialog.deleteLater()
    def test_bulk_edit_changes_only_edited_fields_on_checked_rows(self):
        third=self.root/'Show.S01E03.mkv';third.write_bytes(b'video')
        for page in [self.window.naming,self.window.archive]:
            page.add_paths([self.first,self.second,third]);page.rows[2]['checked']=False
            before=[dict(r['data']) for r in page.rows]
            def edit(dialog):
                controls=dialog.findChildren(UI.W.QLineEdit)
                controls[0].setText('Yeni dizi')
                if page is self.window.naming:
                    next(b for b in dialog.findChildren(UI.W.QPushButton) if b.text()=='Bilgileri uygula').click()
                return UI.W.QDialog.DialogCode.Accepted
            with patch.object(UI.W.QDialog,'exec',edit):page.edit_selected()
            for i in (0,1):
                self.assertEqual(page.rows[i]['data'],dict(before[i],title='Yeni dizi'))
            self.assertEqual(page.rows[2]['data'],before[2])
            self.assertEqual(self.first.read_bytes(),b'video')

    def test_checkboxes_suffice_without_separate_row_selection(self):
        page=self.window.naming;page.add_paths([self.first,self.second]);page.files.clearSelection();page.files.setCurrentItem(None)
        with patch.object(page,'edit_row') as edit:page.edit_selected();edit.assert_called_once_with(0,bulk=True)
        page.rows[0]['checked']=False;page.refresh();page.files.clearSelection();page.files.setCurrentItem(None)
        with patch.object(page,'edit_row') as edit:page.edit_selected();edit.assert_called_once_with(1,bulk=True)
        page.remove();self.assertEqual([r['path'] for r in page.rows],[self.first])
        archive=self.window.archive;archive.add_paths([self.first,self.second]);archive.grid.clearSelection();archive.grid.setCurrentItem(None)
        with patch.object(archive,'edit_row') as edit:archive.edit_selected();edit.assert_called_once_with(0,bulk=True)

if __name__=='__main__':unittest.main(verbosity=2)
