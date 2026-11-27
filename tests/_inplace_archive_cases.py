import os,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import _isolation
from YerindeArsiv import prepare,execute_in_place,undo_in_place
import Profiller

class InPlaceArchiveTests(unittest.TestCase):
    def setUp(self):
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'.test-temp');self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.root=self.base/'Old Show';self.root.mkdir();self.target=self.base/'Show (2024)'
        self.a=self.root/'Show.S01E01.mkv';self.b=self.root/'Show.S02E01.tr.srt'
        self.a.write_bytes(b'video');self.b.write_bytes(b'subtitle')
        (self.root/'Poster.jpg').write_bytes(b'preserve poster');(self.root/'Other').mkdir();(self.root/'Other/note.txt').write_bytes(b'preserve extras')
        self.jobs=[(self.a,self.target/'S01'/self.a.name),(self.b,self.target/'S02'/self.b.name)]
        self.logs=self.base/'logs'
    def test_directory_is_renamed_and_seasons_created_inside_it(self):
        identity=self.root.stat().st_ino
        result=execute_in_place(self.root,self.target,self.jobs,self.logs)
        self.assertFalse(self.root.exists());self.assertEqual(self.target.stat().st_ino,identity)
        self.assertEqual((self.target/'S01'/self.a.name).read_bytes(),b'video')
        self.assertEqual((self.target/'S02'/self.b.name).read_bytes(),b'subtitle')
        self.assertEqual((self.target/'Poster.jpg').read_bytes(),b'preserve poster')
        self.assertEqual((self.target/'Other/note.txt').read_bytes(),b'preserve extras')
        self.assertTrue(result['journal'].is_file())
    def test_undo_restores_original_directory_and_files(self):
        result=execute_in_place(self.root,self.target,self.jobs,self.logs)
        undo_in_place(result['journal'],self.logs)
        self.assertTrue(self.root.is_dir());self.assertFalse(self.target.exists())
        self.assertEqual(self.a.read_bytes(),b'video');self.assertEqual(self.b.read_bytes(),b'subtitle')
        self.assertFalse((self.root/'S01').exists());self.assertFalse((self.root/'S02').exists())
        self.assertEqual((self.root/'Other/note.txt').read_bytes(),b'preserve extras')
    def test_existing_target_directory_is_never_merged_or_overwritten(self):
        self.target.mkdir();(self.target/'keep.txt').write_bytes(b'keep')
        with self.assertRaises(FileExistsError):execute_in_place(self.root,self.target,self.jobs,self.logs)
        self.assertEqual(self.a.read_bytes(),b'video');self.assertEqual((self.target/'keep.txt').read_bytes(),b'keep')
    def test_move_failure_restores_files_and_original_directory(self):
        original=Profiller.move_file;calls=[0]
        def fail_second(source,target):
            calls[0]+=1
            if calls[0]==2:raise OSError('synthetic move failure')
            return original(source,target)
        with patch.object(Profiller,'move_file',side_effect=fail_second):
            with self.assertRaises(OSError):execute_in_place(self.root,self.target,self.jobs,self.logs)
        self.assertTrue(self.root.is_dir());self.assertFalse(self.target.exists())
        self.assertEqual(self.a.read_bytes(),b'video');self.assertEqual(self.b.read_bytes(),b'subtitle')
        self.assertFalse((self.root/'S01').exists());self.assertFalse((self.root/'S02').exists())
    def test_cancel_before_start_does_not_rename_or_move(self):
        cancel=threading.Event();cancel.set()
        with self.assertRaises(Exception):execute_in_place(self.root,self.target,self.jobs,self.logs,cancel)
        self.assertTrue(self.root.exists());self.assertFalse(self.target.exists());self.assertTrue(self.a.exists())
    def test_jobs_cannot_escape_selected_series_folder(self):
        outside=self.base/'outside.mkv';outside.write_bytes(b'outside')
        with self.assertRaises(ValueError):prepare(self.root,self.target,[(outside,self.target/'x.mkv')])
        with self.assertRaises(ValueError):prepare(self.root,self.target,[(self.a,self.base/'escape.mkv')])
    def test_undo_refuses_modified_file_without_moving_anything(self):
        result=execute_in_place(self.root,self.target,self.jobs,self.logs)
        changed=self.target/'S02'/self.b.name;changed.write_bytes(b'new subtitle')
        with self.assertRaises(ValueError):undo_in_place(result['journal'],self.logs)
        self.assertFalse(self.root.exists());self.assertEqual(changed.read_bytes(),b'new subtitle')
        self.assertEqual((self.target/'S01'/self.a.name).read_bytes(),b'video')
    def test_duplicate_source_is_rejected_before_rename(self):
        with self.assertRaises(ValueError):execute_in_place(self.root,self.target,[self.jobs[0],(self.a,self.target/'S02'/self.a.name)],self.logs)
        self.assertTrue(self.a.exists());self.assertFalse(self.target.exists())
    def test_journal_cannot_be_written_inside_future_directory(self):
        with self.assertRaises(ValueError):execute_in_place(self.root,self.target,self.jobs,self.target/'logs')
        self.assertTrue(self.a.exists());self.assertFalse(self.target.exists())
    def test_cancel_during_moves_restores_original_paths(self):
        cancel=threading.Event();original=Profiller.move_file
        def move(source,target):
            original(source,target);cancel.set()
        with patch.object(Profiller,'move_file',side_effect=move):
            with self.assertRaises(Exception):execute_in_place(self.root,self.target,self.jobs,self.logs,cancel)
        self.assertTrue(self.a.exists());self.assertTrue(self.b.exists());self.assertFalse(self.target.exists())
    def test_changed_target_is_not_moved_back_on_failure(self):
        original=Profiller.move_file;calls=[0]
        def move(source,target):
            calls[0]+=1
            if calls[0]==2:
                (self.target/'S01'/self.a.name).write_bytes(b'externally changed')
                raise OSError('synthetic failure')
            original(source,target)
        with patch.object(Profiller,'move_file',side_effect=move):
            with self.assertRaises(OSError):execute_in_place(self.root,self.target,self.jobs,self.logs)
        self.assertFalse(self.root.exists());self.assertEqual((self.target/'S01'/self.a.name).read_bytes(),b'externally changed')
        import json
        journal=next(self.logs.glob('MediAsist_Yerinde_*.json'))
        self.assertEqual(json.loads(journal.read_text('utf8'))['state'],'rollback_failed')

    def test_undo_refuses_original_name_collision(self):
        result=execute_in_place(self.root,self.target,self.jobs,self.logs);self.root.mkdir();(self.root/'keep').write_bytes(b'keep')
        with self.assertRaises(FileExistsError):undo_in_place(result['journal'],self.logs)
        self.assertEqual((self.target/'S01'/self.a.name).read_bytes(),b'video');self.assertEqual((self.root/'keep').read_bytes(),b'keep')

if __name__=='__main__':unittest.main()

class InPlaceArchiveUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        import ModernArayuz as UI
        cls.UI=UI;cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def test_real_archive_control_plans_under_original_parent_and_keeps_filename(self):
        from unittest.mock import patch
        import UygulamaAyarlari as settings
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'.test-temp') as tmp:
            folder=Path(tmp)/'Old Show';folder.mkdir();video=folder/'Show.S01E01.mkv';video.write_bytes(b'synthetic')
            with patch.object(settings,'SETTINGS_FILE',Path(tmp)/'settings.json'):
                window=self.UI.MainWindow();page=window.archive
                page.add_paths([video],input_folders=[folder])
                page.rows[0]['data'].update(title='Show',season='1',number='1',start_year='2020',end_year='',season_first='2020',season_last='2020')
                page.folder.setCurrentText('Dizi ve sezon');page.in_place.setChecked(True);page.refresh()
                selected,jobs=page.jobs()
                self.assertEqual(selected[0]['inplace_root'],folder)
                self.assertEqual(selected[0]['inplace_destination'].parent,folder.parent)
                self.assertEqual(jobs[0][1].name,video.name)
                self.assertEqual(jobs[0][1].parent.parent,selected[0]['inplace_destination'])
                self.assertEqual(video.read_bytes(),b'synthetic')
                window.deleteLater();self.app.processEvents()
