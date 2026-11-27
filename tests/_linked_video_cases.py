import os,sys,tempfile,threading,unittest,json,hashlib
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import VideoAltyazi as V

class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
    def file(self,name,data=b'test'):
        p=self.folder/name;p.write_bytes(data);return p
    def test_exact_name_and_language_tag_match_only_sibling_videos(self):
        video=self.file('Show.S01E01.mkv');subtitle=self.file('Show.S01E01.tr.forced.srt')
        self.file('Other.mkv');self.assertEqual(V.companion_videos(subtitle),[video])
    def test_ambiguous_video_formats_are_not_guessed(self):
        a=self.file('Film.mkv');b=self.file('Film.mp4');sub=self.file('Film.srt')
        self.assertEqual(set(V.companion_videos(sub)),{a,b})
    def test_arbitrary_suffix_does_not_pair_unrelated_files(self):
        self.file('Film.mkv');sub=self.file('Film.different-release.srt')
        self.assertEqual(V.companion_videos(sub),[])
    def test_probe_lists_bitmap_tracks_without_promising_text_conversion(self):
        raw=json.dumps({'streams':[{'index':2,'codec_name':'subrip'},{'index':3,'codec_name':'hdmv_pgs_subtitle'}]}).encode()
        with patch.object(V,'find_tool',return_value='ffprobe'),patch.object(V,'command',return_value=raw):
            tracks=V.subtitle_tracks(self.file('Film.mkv'))
        self.assertTrue(tracks[0]['text_supported']);self.assertFalse(tracks[1]['text_supported'])
    def test_bitmap_extraction_is_rejected_without_touching_video(self):
        video=self.file('Film.mkv')
        with self.assertRaises(ValueError):V.extract_working_copy(video,dict(index=2,codec_name='hdmv_pgs_subtitle',text_supported=False),self.folder/'cache')
        self.assertEqual(video.read_bytes(),b'test')
    def test_failed_extraction_cleans_private_cache(self):
        video=self.file('Film.mkv')
        with patch.object(V,'find_tool',return_value='ffmpeg'),patch.object(V,'command',side_effect=OSError('synthetic failure')):
            with self.assertRaises(OSError):V.extract_working_copy(video,dict(index=2,codec_name='subrip',text_supported=True),self.folder/'cache')
        self.assertEqual(list((self.folder/'cache').iterdir()),[]);self.assertEqual(video.read_bytes(),b'test')

    def test_technical_info_is_concise_and_tolerates_missing_fields(self):
        data=dict(streams=[dict(codec_type='video',codec_name='hevc',width=1920,height=1080,avg_frame_rate='24000/1001'),dict(codec_type='audio',codec_name='aac',channels=2)],format=dict(duration='3084.3',size=str(1024**3)))
        summary=V.technical_summary(data)
        for part in ('1920×1080','HEVC','23.98 fps','AAC 2 kanal','51:24','1.00 GB'):self.assertIn(part,summary)
        self.assertEqual(V.technical_summary({}),'')
        self.assertEqual(V.technical_summary(dict(streams=[dict(codec_type='video',avg_frame_rate='0/0')],format=dict(duration='nan'))),'')

class PreviewRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ModernArayuz as UI
        cls.UI=UI;cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.sub=self.folder/'Film.tr.srt';self.sub.write_text('1\n00:00:00,000 --> 00:00:01,000\nTest\n',encoding='utf8')
        self.video=self.folder/'Film.mkv';self.video.write_bytes(b'synthetic')
        self.window=self.UI.MainWindow();self.addCleanup(self.window.deleteLater)
        self.page=self.window.studio;self.page.load_path(self.sub);self.panel=self.page.video_panel
    def test_collapsed_header_is_the_only_preview_button(self):
        self.assertTrue(self.panel.body.isHidden())
        self.assertTrue(self.page.filename.isHidden())
        names=[b.text() for b in self.page.findChildren(self.UI.W.QPushButton)]
        self.assertEqual(names.count('Video önizleme'),1)
    def test_preview_uses_matching_video_without_opening_picker(self):
        with patch.object(self.panel,'load_path') as load,patch.object(self.panel,'scan_embedded') as scan,patch.object(self.UI.W.QFileDialog,'getOpenFileName') as picker:
            self.panel.open_button.click()
        load.assert_called_once_with(self.video);picker.assert_not_called();scan.assert_called_once_with(auto_open=False)
    def test_only_video_import_opens_embedded_inspection_in_requested_editor(self):
        import IceriAktarmaEkrani as I
        found=dict(paths=[self.video],origins={},staged=[],warnings=[],cancelled=False)
        def immediate(work,done):
            done(work(threading.Event(),lambda _:None));return True
        with patch.object(I,'discover',return_value=found),patch.object(self.window,'run_task',side_effect=immediate),patch.object(self.page,'open_video_path') as opened:
            I.import_inputs(self.window,[self.video],'Altyazı Stüdyosu',studio_page=self.page)
        opened.assert_called_once_with(self.video,inspect_embedded=True)
    def test_collapsing_keeps_loaded_path_for_reopening(self):
        self.panel.path=self.video;self.panel.body.show();self.panel.hide_preview()
        self.assertEqual(self.panel.path,self.video);self.assertTrue(self.panel.body.isHidden())

    def test_timeline_click_seeks_without_dragging_and_buttons_are_compact(self):
        from PySide6 import QtCore as C,QtTest as T
        class Player:
            value=0
            def position(self):return self.value
            def duration(self):return 10000
            def setPosition(self,value):self.value=value
        self.panel.timer.stop();self.panel.player=Player();self.panel.path=self.video
        self.panel.position.setRange(0,10000);self.panel.position.resize(400,24);self.panel.position.show()
        T.QTest.mouseClick(self.panel.position,C.Qt.MouseButton.LeftButton,pos=C.QPoint(300,12))
        self.assertGreater(self.panel.player.position(),7000);self.assertLess(self.panel.player.position(),8000)
        self.assertLessEqual(self.panel.play_button.width(),40)
        self.assertFalse(self.panel.play_button.icon().isNull())
        self.assertEqual(self.panel.play_button.accessibleName(),'Oynat')
        self.assertFalse(self.panel.mute_button.icon().isNull())

    def test_embedded_track_switch_opens_the_selected_track(self):
        from types import SimpleNamespace
        self.panel.path=self.video
        tracks=[dict(index=2,codec_name='subrip',text_supported=True,tags={'language':'eng'}),dict(index=3,codec_name='subrip',text_supported=True,tags={'language':'tur'})]
        cache_path=self.folder/'working.srt';cache_path.write_bytes(self.sub.read_bytes())
        cache=SimpleNamespace(cleanup=lambda:None)
        def immediate(work,done):done(work(threading.Event(),lambda _:None));return True
        with patch('VideoAltyazi.extract_working_copy',return_value=(cache,cache_path)) as extract,patch.object(self.window,'run_task',side_effect=immediate):
            self.panel._embedded_records=tracks;self.panel.embedded_selected(2)
        self.assertEqual(extract.call_args.args[1]['index'],3)
        self.assertEqual(self.page.path,cache_path.resolve())
        self.assertEqual(self.page.embedded_origin['track']['index'],3)

    def test_right_click_subtitle_menu_selects_track_without_seeking(self):
        records=[dict(index=2,codec_name='subrip',text_supported=True,tags={'language':'eng'}),dict(index=3,codec_name='subrip',text_supported=True,tags={'language':'tur'})]
        self.panel._embedded_records=records
        self.panel.embedded_tracks.blockSignals(True);self.panel.embedded_tracks.clear();self.panel.embedded_tracks.addItems(['Harici / çalışma altyazısı','2 · eng · subrip','3 · tur · subrip']);self.panel.embedded_tracks.blockSignals(False)
        menu=self.panel.subtitle_menu();self.addCleanup(menu.deleteLater)
        submenu=menu.actions()[0].menu()
        action=next(a for a in submenu.actions() if a.text()=='3 · tur · subrip')
        with patch.object(self.panel,'embedded_selected') as selected,patch.object(self.panel,'seek') as seek:
            self.panel.embedded_tracks.currentIndexChanged.disconnect();self.panel.embedded_tracks.currentIndexChanged.connect(selected)
            action.trigger()
        self.assertEqual(self.panel.embedded_tracks.currentIndex(),2);selected.assert_called_once_with(2);seek.assert_not_called()
        self.assertEqual(self.panel.other_video_button.accessibleName(),'Başka video aç')
        self.assertTrue(self.panel.other_video_button.isHidden())
        self.assertGreaterEqual(self.page.input_toolbar.indexOf(self.page.preview_icon_button),0)
        self.assertEqual([b.text() for b in self.page.findChildren(self.UI.W.QPushButton)].count('Video önizleme'),1)

    def test_right_click_audio_switch_uses_native_track_without_seeking(self):
        from PySide6.QtMultimedia import QMediaMetaData
        from types import SimpleNamespace
        from unittest.mock import Mock
        first=QMediaMetaData();first.insert(QMediaMetaData.Key.Title,'Türkçe ses')
        second=QMediaMetaData();second.insert(QMediaMetaData.Key.Title,'İngilizce ses')
        self.panel.player=SimpleNamespace(audioTracks=lambda:[first,second],activeAudioTrack=lambda:0,setActiveAudioTrack=Mock(),setPosition=Mock())
        menu=self.panel.subtitle_menu();self.addCleanup(menu.deleteLater)
        audio=next(a.menu() for a in menu.actions() if a.text()=='Ses izleri')
        self.assertTrue(audio.actions()[0].isChecked());audio.actions()[1].trigger()
        self.panel.player.setActiveAudioTrack.assert_called_once_with(1)
        self.panel.player.setPosition.assert_not_called()

    def test_switching_working_copies_does_not_force_a_second_column(self):
        other=self.folder/'other-working.srt';other.write_bytes(self.sub.read_bytes())
        self.page._embedded_origins={str(other.resolve()):dict(video=str(self.video),track=dict(index=3))}
        self.page.load_path(other)
        self.assertIsNone(self.window.studio_workspace.secondary)
        self.assertEqual(self.page.embedded_origin['video'],str(self.video))
        self.assertEqual(self.page.embedded_origin['track']['index'],3)

class RealEmbeddedTests(unittest.TestCase):
    @unittest.skipUnless(V.find_tool('ffmpeg') and V.find_tool('ffprobe'),'Pinned FFmpeg tools required')
    def test_real_embedded_subtitle_opens_private_copy_without_video_change(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder:
            folder=Path(folder);sub=folder/'sample.srt';video=folder/'sample.mkv'
            sub.write_text('1\n00:00:00,000 --> 00:00:01,500\nEmbedded synthetic caption\n',encoding='utf8')
            V.command([V.find_tool('ffmpeg'),'-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=25:d=2','-i',str(sub),'-c:v','libx264','-c:s','srt','-metadata:s:s:0','language=tur',str(video)],None,60)
            before=hashlib.sha256(video.read_bytes()).hexdigest();tracks=V.subtitle_tracks(video)
            self.assertEqual(len(tracks),1);self.assertTrue(tracks[0]['text_supported'])
            cache,path=V.extract_working_copy(video,tracks[0],folder/'cache')
            try:
                from AltyaziMotoru import read_srt
                self.assertEqual(read_srt(path)[1][0]['text'],'Embedded synthetic caption')
                self.assertNotEqual(path.parent,video.parent)
                self.assertEqual(hashlib.sha256(video.read_bytes()).hexdigest(),before)
            finally:cache.cleanup()
