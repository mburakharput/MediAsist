import os,sys,tempfile,threading,unittest,json,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import MedyaDisAktarim as E
from GuvenliDosya import Cancelled
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')

class ExportSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name);self.source=self.folder/'sample.mkv';self.source.write_bytes(b'original video')
        self.info={'streams':[{'index':0,'codec_type':'video','codec_name':'h264'},{'index':1,'codec_type':'audio','codec_name':'aac'},{'index':2,'codec_type':'subtitle','codec_name':'subrip'}],'format':{'duration':'1800'}}
        self.expected=['audio']
    def fake_probe(self,path,cancel=None):
        if Path(path)==self.source:return self.info
        return {'streams':[{'index':i,'codec_type':kind,'codec_name':'fake'} for i,kind in enumerate(self.expected)],'format':{'duration':'1'}}
    def fake_command(self,args,*_):
        Path(args[-1]).write_bytes(b'complete media')
        return b''
    def mocks(self):
        from contextlib import ExitStack
        stack=ExitStack();stack.enter_context(patch.object(E,'probe',side_effect=self.fake_probe));stack.enter_context(patch.object(E,'tool',return_value='ffmpeg'));stack.enter_context(patch.object(E,'command',side_effect=self.fake_command));return stack
    def test_extract_publishes_new_file_and_never_changes_source(self):
        target=self.folder/'audio.mp3'
        with self.mocks():self.assertEqual(E.extract(self.source,1,'MP3',target),target)
        self.assertEqual(target.read_bytes(),b'complete media');self.assertEqual(self.source.read_bytes(),b'original video')
        self.assertFalse(list(self.folder.glob('.MediAsist-export-*')))
    def test_existing_output_is_never_overwritten(self):
        target=self.folder/'audio.mp3';target.write_bytes(b'keep')
        with self.mocks(),self.assertRaises(FileExistsError):E.extract(self.source,1,'MP3',target)
        self.assertEqual(target.read_bytes(),b'keep')
    def test_partial_output_is_removed_after_failure(self):
        def fail(args,*_):Path(args[-1]).write_bytes(b'partial');raise OSError('synthetic failure')
        with self.mocks(),patch.object(E,'command',side_effect=fail),self.assertRaises(OSError):E.extract(self.source,1,'MP3',self.folder/'audio.mp3')
        self.assertEqual(list(self.folder.iterdir()),[self.source])
    def test_cancel_does_not_publish_output(self):
        cancel=threading.Event();cancel.set()
        with self.mocks(),self.assertRaises(Cancelled):E.extract(self.source,1,'MP3',self.folder/'audio.mp3',cancel)
        self.assertFalse((self.folder/'audio.mp3').exists())
    def test_source_change_aborts_publication(self):
        def changed(args,*_):Path(args[-1]).write_bytes(b'output');self.source.write_bytes(b'externally changed');return b''
        with self.mocks(),patch.object(E,'command',side_effect=changed),self.assertRaises(ValueError):E.extract(self.source,1,'MP3',self.folder/'audio.mp3')
        self.assertFalse((self.folder/'audio.mp3').exists());self.assertEqual(self.source.read_bytes(),b'externally changed')
    def test_racing_destination_is_preserved(self):
        target=self.folder/'audio.mp3'
        def race(args,*_):Path(args[-1]).write_bytes(b'output');target.write_bytes(b'third party');return b''
        with self.mocks(),patch.object(E,'command',side_effect=race),self.assertRaises(FileExistsError):E.extract(self.source,1,'MP3',target)
        self.assertEqual(target.read_bytes(),b'third party')
    def test_wrong_output_stream_type_is_rejected(self):
        self.expected=['video']
        with self.mocks(),self.assertRaises(ValueError):E.extract(self.source,1,'MP3',self.folder/'audio.mp3')
        self.assertFalse((self.folder/'audio.mp3').exists())
    def test_bitmap_subtitles_cannot_be_silently_converted_to_text(self):
        self.info['streams'][2]['codec_name']='hdmv_pgs_subtitle'
        with self.mocks(),self.assertRaises(ValueError):E.extract(self.source,2,'SRT',self.folder/'subtitle.srt')
    def test_merge_only_selected_streams_and_rejects_duplicates(self):
        self.expected=['video','subtitle']
        with self.mocks():E.merge([(self.source,0),(self.source,2)],self.folder/'merged.mkv')
        self.assertEqual(self.source.read_bytes(),b'original video')
        with self.mocks(),self.assertRaises(ValueError):E.merge([(self.source,1),(self.source,1)],self.folder/'duplicate.mkv')
    def test_clip_rejects_invalid_and_out_of_bounds_times(self):
        for begin,end in [(1000,1000),(-1,1000),(0,1800001),(0,2000000)]:
            with self.mocks(),self.assertRaises(ValueError):E.clip(self.source,begin,end,'MP4',self.folder/'clip.mp4')
    def test_clip_passes_only_selected_interval_to_transcoder(self):
        self.expected=['video','audio']
        with self.mocks(),patch.object(E,'command',side_effect=self.fake_command) as command:
            E.clip(self.source,900000,1800000,'MP4',self.folder/'clip.mp4')
        args=command.call_args.args[0]
        self.assertEqual(args[args.index('-ss')+1],'900.0');self.assertEqual(args[args.index('-t')+1],'900.0')
        self.assertIn('libx264',args)

class ExportMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ModernArayuz as UI
        cls.UI=UI;cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def test_top_menus_keep_existing_cleaning_and_add_export_merge_clip(self):
        window=self.UI.MainWindow();self.addCleanup(window.deleteLater);page=window.mkv
        self.assertEqual(page.clean_tracks_button.text(),'Altyazı izlerini temizle')
        self.assertEqual(page.extract_menu_button.text(),'Parçayı dışa aktar')
        self.assertIsNone(page.extract_menu_button.menu())
        extraction=page.operation_tabs.widget(0)
        buttons=page.clean_tracks_button.parentWidget().layout()
        self.assertIs(page.clean_tracks_button.parentWidget(),extraction)
        self.assertIs(page.extract_menu_button.parentWidget(),extraction)
        self.assertEqual(page.merge_tracks_button.text(),'Parçaları birleştir');self.assertEqual(page.clip_button.text(),'Video kesiti al')
        self.assertIsNotNone(page.confirmation);self.assertIsNotNone(page.clean_button)
        self.assertEqual(page.layout().indexOf(page.operation_tabs),0)

class RealMediaTests(unittest.TestCase):
    @unittest.skipUnless(E.find_tool('ffmpeg') and E.find_tool('ffprobe'),'Pinned media tools are prepared on Windows CI')
    def test_real_mp3_merge_and_precise_clip_preserve_original(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder:
            folder=Path(folder);source=folder/'source.mkv';sub=folder/'captions.srt'
            sub.write_text('1\n00:00:00,000 --> 00:00:01,500\nSynthetic caption\n',encoding='utf8')
            E.command([E.tool('ffmpeg'),'-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=25:d=2','-f','lavfi','-i','sine=frequency=440:duration=2','-c:v','libx264','-c:a','aac','-shortest',str(source)],None,60)
            before=hashlib.sha256(source.read_bytes()).hexdigest()
            tracks=E.probe(source)['streams'];video=next(s['index'] for s in tracks if s['codec_type']=='video');audio=next(s['index'] for s in tracks if s['codec_type']=='audio')
            mp3=E.extract(source,audio,'MP3',folder/'audio.mp3')
            self.assertEqual(E.probe(mp3)['streams'][0]['codec_name'],'mp3')
            sub_index=E.probe(sub)['streams'][0]['index']
            merged=E.merge([(source,video),(source,audio),(sub,sub_index)],folder/'merged.mkv')
            self.assertEqual(sorted(s['codec_type'] for s in E.probe(merged)['streams']),['audio','subtitle','video'])
            clip=E.clip(source,250,1250,'MP4',folder/'clip.mp4')
            self.assertAlmostEqual(float(E.probe(clip)['format']['duration']),1,delta=.15)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),before)
