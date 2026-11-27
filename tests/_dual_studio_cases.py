import copy, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
import DualStudio
from AltyaziMotoru import read_srt

class DualEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.temp.cleanup)
        self.a=Path(self.temp.name)/'first.srt';self.b=Path(self.temp.name)/'second.srt'
        for file,text in ((self.a,'Birinci dosya'),(self.b,'İkinci dosya')):
            file.write_text('1\n00:00:01,000 --> 00:00:03,000\n'+text+'\n',encoding='utf8')
        self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater)
        self.window.studio.add_paths([self.a,self.b]);self.workspace=self.window.studio_workspace
        self.left=self.workspace.primary;self.right=self.workspace.secondary

    def test_two_files_open_in_independent_columns_automatically(self):
        self.assertTrue(self.workspace.dual_toggle.isChecked())
        self.assertEqual(self.left.path,self.a.resolve());self.assertEqual(self.right.path,self.b.resolve())
        self.assertIsNot(self.left.history,self.right.history)
        self.assertIsNot(self.left.review_panel,self.right.review_panel)
        self.assertEqual(set(self.left.advanced_buttons),set(self.right.advanced_buttons))
        self.assertEqual(set(self.left.format_action.action_buttons),set(self.right.format_action.action_buttons))

    def test_both_drafts_save_and_independent_undo_is_kept(self):
        self.left.text.setPlainText('Sol sütun');self.right.text.setPlainText('Sağ sütun')
        self.assertEqual(DualStudio.save_editors([self.left,self.right]),2)
        self.assertEqual(read_srt(self.a)[1][0]['text'],'Sol sütun')
        self.assertEqual(read_srt(self.b)[1][0]['text'],'Sağ sütun')
        self.left.undo()
        self.assertEqual(read_srt(self.a)[1][0]['text'],'Birinci dosya')
        self.assertEqual(read_srt(self.b)[1][0]['text'],'Sağ sütun')

    def test_format_actions_never_touch_other_editor(self):
        self.left.format_action.choose('Kalın')
        self.assertEqual(self.left.cues[0]['text'],'<b>Birinci dosya</b>')
        self.assertEqual(self.right.cues[0]['text'],'İkinci dosya')
        self.right.format_action.choose('Üste al')
        self.assertTrue(self.right.cues[0]['text'].startswith('{'+chr(92)+'an8}'))
        self.assertNotIn(chr(92)+'an8',self.left.cues[0]['text'])

    def test_external_change_stops_batch_before_first_write(self):
        before=self.a.read_bytes()
        self.left.text.setPlainText('Yeni sol');self.b.write_bytes(b'external change')
        with self.assertRaises(ValueError):DualStudio.save_editors([self.left,self.right])
        self.assertEqual(self.a.read_bytes(),before);self.assertEqual(self.b.read_bytes(),b'external change')

    def test_second_write_failure_rolls_back_first_and_preserves_drafts(self):
        before=(self.a.read_bytes(),self.b.read_bytes())
        self.left.text.setPlainText('Yeni sol');self.right.text.setPlainText('Yeni sağ')
        original=DualStudio.save_srt_in_place;calls=[0]
        def write(*args):
            calls[0]+=1
            if calls[0]==2:raise OSError('synthetic second write failure')
            return original(*args)
        with patch.object(DualStudio,'save_srt_in_place',side_effect=write):
            with self.assertRaises(OSError):DualStudio.save_editors([self.left,self.right])
        self.assertEqual((self.a.read_bytes(),self.b.read_bytes()),before)
        self.assertEqual(self.left.text.toPlainText(),'Yeni sol')
        self.assertEqual(self.right.text.toPlainText(),'Yeni sağ')

    def test_same_file_cannot_be_opened_in_both_editors(self):
        with self.assertRaises(ValueError):self.right.load_path(self.a)
        self.assertEqual(self.right.path,self.b.resolve())

    def test_hiding_second_column_preserves_unsaved_draft(self):
        self.right.text.setPlainText('Saklanan taslak')
        self.workspace.dual_toggle.setChecked(False)
        self.workspace.dual_toggle.setChecked(True)
        self.assertEqual(self.right.text.toPlainText(),'Saklanan taslak')
        self.assertEqual(self.right.path,self.b.resolve())

    def test_proofing_uses_only_its_own_column_file(self):
        self.window.show();self.window.navigate('Altyazı Stüdyosu');self.app.processEvents()
        with patch.object(self.window,'run_task') as task:
            self.right.open_review()
        work,completed=task.call_args.args
        import threading
        result=work(threading.Event(),lambda _:None)
        self.assertEqual([r.path for r in result],[self.b.resolve()])
        self.assertIs(self.right.review_panel.studio_page,self.right)

    def test_import_carries_explicit_right_editor_to_async_router(self):
        with patch('IceriAktarmaEkrani.import_inputs') as intake:
            self.window.add_media_inputs([self.b],'Altyazı Stüdyosu',studio_page=self.right)
        intake.assert_called_once_with(self.window,[self.b],'Altyazı Stüdyosu',True,studio_page=self.right)

    def test_close_cannot_drop_right_editor_draft(self):
        self.right.text.setPlainText('Kaydedilmemiş sağ')
        from PySide6 import QtGui as G
        event=G.QCloseEvent()
        with patch.object(self.window,'confirm',return_value=False):
            self.window.closeEvent(event)
        self.assertFalse(event.isAccepted())
