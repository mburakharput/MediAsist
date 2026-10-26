import os,sys,tempfile,unittest,zipfile,shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import _isolation
from AltyaziEsleme import plan
from Profiller import execute
from IceriAktarma import discover,cleanup_unused_staging
import ModernArayuz as UI

class SubtitleDestinationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.vdir=self.root/'Videos';self.vdir.mkdir()
        self.sdir=self.root/'Downloads';self.sdir.mkdir()
        self.video=self.vdir/'Show.S01E01.1080p.mkv';self.video.write_bytes(b'unchanged video')
    def tearDown(self):self.tmp.cleanup()
    def test_subtitle_moves_beside_video_with_language_tags(self):
        sub=self.sdir/'Show.S01E01.tr.forced.srt';sub.write_bytes(b'subtitle')
        row=plan([self.video],[sub])[0]
        self.assertEqual(row['target'],self.vdir/'Show.S01E01.1080p.tr.forced.srt')
        execute([(sub,row['target'])],self.root/'logs')
        self.assertEqual(row['target'].read_bytes(),b'subtitle');self.assertFalse(sub.exists())
        self.assertEqual(self.video.read_bytes(),b'unchanged video')
    def test_zip_subtitle_survives_cleanup_until_applied(self):
        archive=self.sdir/'subs.zip'
        with zipfile.ZipFile(archive,'w') as z:z.writestr('Nested/Show.S01E01.tr.srt',b'zipped subtitle')
        before=archive.read_bytes();found=discover([archive],staging=self.root/'stage')
        owner=SimpleNamespace(import_staged=found['staged'],pairing=SimpleNamespace(videos=[self.video],subtitles=found['paths']))
        self.assertEqual(cleanup_unused_staging(owner),0)
        sub=found['paths'][0];row=plan([self.video],[sub])[0]
        execute([(sub,row['target'])],self.root/'logs')
        owner.pairing.subtitles=[];cleanup_unused_staging(owner)
        self.assertEqual(row['target'].read_bytes(),b'zipped subtitle');self.assertEqual(archive.read_bytes(),before)
    def test_real_rar_subtitle_moves_beside_external_video(self):
        archive=self.sdir/'subs.rar';shutil.copy2(ROOT/'tests/fixtures/rar/single.rar',archive)
        before=archive.read_bytes();found=discover([archive],staging=self.root/'stage')
        self.assertFalse(found['warnings'])
        sub=next(p for p in found['paths'] if p.suffix=='.srt');payload=sub.read_bytes()
        row=plan([self.video],[sub],{str(sub):str(self.video)})[0]
        execute([(sub,row['target'])],self.root/'logs')
        self.assertEqual(row['target'].parent,self.vdir);self.assertEqual(row['target'].read_bytes(),payload)
        self.assertEqual(archive.read_bytes(),before)
    def test_collision_and_duplicate_targets_are_blocked(self):
        a=self.sdir/'Show.S01E01.srt';a.write_bytes(b'new')
        target=self.video.with_suffix('.srt');target.write_bytes(b'keep')
        row=plan([self.video],[a])[0];self.assertTrue(row['blocked']);self.assertEqual(target.read_bytes(),b'keep')
        target.unlink();b=self.sdir/'other.srt';b.write_bytes(b'other')
        rows=plan([self.video],[a,b],{str(b):str(self.video)})
        self.assertTrue(all(r['blocked'] for r in rows))
    def test_reverse_renames_video_and_moves_subtitle_without_language_in_video_name(self):
        sub=self.sdir/'Show.S01E01.Pilot.tr.forced.srt';sub.write_bytes(b'reverse subtitle')
        row=plan([self.video],[sub],rename_video=True)[0]
        self.assertFalse(row.get('blocked'));self.assertEqual(row['target'],self.vdir/'Show.S01E01.Pilot.mkv')
        execute(row['jobs'],self.root/'logs')
        self.assertEqual(row['target'].read_bytes(),b'unchanged video');self.assertFalse(self.video.exists())
        self.assertEqual((self.vdir/sub.name).read_bytes(),b'reverse subtitle');self.assertFalse(sub.exists())
    def test_reverse_multiple_subtitles_for_one_video_are_blocked(self):
        a=self.sdir/'Show.S01E01.tr.srt';b=self.sdir/'Show.S01E01.en.srt'
        for sub in (a,b):sub.write_bytes(b'subtitle')
        self.assertTrue(all(r.get('blocked') for r in plan([self.video],[a,b],rename_video=True)))
    def test_reverse_existing_video_target_is_preserved(self):
        sub=self.sdir/'Show.S01E01.srt';sub.write_bytes(b'subtitle')
        target=self.vdir/'Show.S01E01.mkv';target.write_bytes(b'keep existing')
        row=plan([self.video],[sub],rename_video=True)[0]
        self.assertTrue(row.get('blocked'));self.assertEqual(target.read_bytes(),b'keep existing')
    def test_picker_routes_rar_through_safe_importer(self):
        from AltyaziEslemeEkrani import PairPage
        owner=SimpleNamespace(add_media_inputs=__import__('unittest.mock',fromlist=['Mock']).Mock())
        page=PairPage(owner)
        with patch.object(UI.W.QFileDialog,'getOpenFileNames',return_value=([str(self.sdir/'subs.rar')],'')) as choose:
            page.add_files(False)
        self.assertIn('*.rar',choose.call_args.args[3]);owner.add_media_inputs.assert_called_once_with([str(self.sdir/'subs.rar')],'Altyazı Stüdyosu')
        page.close();page.deleteLater();self.app.processEvents()

if __name__=='__main__':unittest.main()
