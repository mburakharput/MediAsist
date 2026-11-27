import os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
from SubMetin import parse_sub,working_copy,FPSRequired,BitmapSub
from AltyaziMotoru import read_srt

class TextSubTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
    def write(self,text,name='sample.sub',encoding='utf8'):
        path=self.folder/name;path.write_bytes(text.encode(encoding));return path
    def test_microdvd_header_converts_frames_and_turkish_text(self):
        path=self.write('{1}{1}25.0\n{25}{75}{y:i}Merhaba|dünya\n',encoding='cp1254')
        before=path.read_bytes();cues,info=parse_sub(path)
        self.assertEqual(cues,[dict(start=1000,end=3000,text='<i>Merhaba</i>\ndünya')])
        self.assertEqual(info['format'],'MicroDVD');self.assertEqual(path.read_bytes(),before)
    def test_frame_rate_must_be_explicit_when_header_is_missing(self):
        path=self.write('{24}{48}Bir satır\n')
        with self.assertRaises(FPSRequired):parse_sub(path)
        self.assertEqual(parse_sub(path,24)[0][0],dict(start=1000,end=2000,text='Bir satır'))
    def test_fractional_frame_rate_uses_video_time_correctly(self):
        path=self.write('{24000}{48000}Test\n')
        cue=parse_sub(path,'24000/1001')[0][0]
        self.assertEqual(cue['start'],1001000);self.assertEqual(cue['end'],2002000)
    def test_subviewer_and_mpl2_time_based_formats(self):
        subviewer=self.write('[INFORMATION]\n[TITLE]Demo\n[END INFORMATION]\n[SUBTITLE]\n00:00:01.25,00:00:03.50\nBirinci[br]İkinci\n')
        self.assertEqual(parse_sub(subviewer)[0][0],dict(start=1250,end=3500,text='Birinci\nİkinci'))
        mpl=self.write('[10][25]/İtalik|Normal\n',name='mpl.sub')
        self.assertEqual(parse_sub(mpl)[0][0],dict(start=1000,end=2500,text='<i>İtalik</i>\nNormal'))
    def test_binary_vobsub_is_rejected_without_fake_srt(self):
        path=self.folder/'bitmap.sub';path.write_bytes(b'\x00\x00\x01\xba'+b'\x00'*100)
        with self.assertRaises(BitmapSub):parse_sub(path)
        self.assertEqual(list(self.folder.iterdir()),[path])
    def test_bad_ranges_and_unrecognized_rows_fail_without_skipping_data(self):
        for text in ('{1}{1}25\n{50}{25}Bad','{1}{1}25\n{25}{50}OK\nunknown row','[20][10]Bad'):
            with self.assertRaises(ValueError):parse_sub(self.write(text))
    def test_working_copy_is_separate_and_source_bytes_are_preserved(self):
        path=self.write('{1}{1}25\n{25}{50}Kaynak\n');before=path.read_bytes()
        cache,target,info=working_copy(path,self.folder/'cache')
        try:
            self.assertNotEqual(target.parent,path.parent);self.assertEqual(read_srt(target)[1][0]['text'],'Kaynak')
            self.assertEqual(path.read_bytes(),before)
        finally:cache.cleanup()

class SubEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ModernArayuz as UI
        cls.UI=UI;cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.source=self.folder/'Film.sub';self.source.write_text('{1}{1}25\n{25}{75}Eski metin\n',encoding='utf8');self.raw=self.source.read_bytes()
        self.window=self.UI.MainWindow();self.addCleanup(self.window.deleteLater)
    def test_added_sub_opens_editable_copy_and_exports_persistent_srt(self):
        page=self.window.studio;page.add_paths([self.source])
        self.assertEqual(page.cues[0]['text'],'Eski metin');self.assertEqual(len(page.inputs),1)
        self.assertIsNone(self.window.studio_workspace.secondary)
        page.text.setPlainText('Düzenlenmiş metin');target=self.folder/'Film.srt'
        with patch.object(self.UI.W.QFileDialog,'getSaveFileName',return_value=(str(target),'')),patch.object(self.UI.W.QMessageBox,'warning') as warning:
            page.save();warning.assert_not_called()
        self.assertEqual(read_srt(target)[1][0]['text'],'Düzenlenmiş metin')
        self.assertEqual(self.source.read_bytes(),self.raw);self.assertEqual(page.path,target.resolve())
        self.assertFalse(page.is_dirty())
    def test_fps_prompt_cancel_does_not_modify_sub_or_open_wrong_file(self):
        self.source.write_text('{25}{75}Test\n',encoding='utf8');before=self.source.read_bytes()
        with patch.object(self.UI.W.QInputDialog,'getItem',return_value=('25',False)):
            self.window.studio.add_paths([self.source])
        self.assertIsNone(self.window.studio.path);self.assertEqual(self.source.read_bytes(),before)
    def test_existing_srt_destination_is_not_overwritten(self):
        page=self.window.studio;page.add_paths([self.source]);target=self.folder/'Film.srt';target.write_bytes(b'keep')
        with patch.object(self.UI.W.QFileDialog,'getSaveFileName',return_value=(str(target),'')),patch.object(self.UI.W.QMessageBox,'warning') as warning:
            page.export_srt();warning.assert_called_once()
        self.assertEqual(target.read_bytes(),b'keep');self.assertEqual(self.source.read_bytes(),self.raw)
    def test_two_text_sub_files_open_in_separate_columns(self):
        other=self.folder/'Other.sub';other.write_text('{1}{1}25\n{25}{75}İkinci\n',encoding='utf8')
        self.window.studio.add_paths([self.source,other]);workspace=self.window.studio_workspace
        self.assertIsNotNone(workspace.secondary)
        self.assertEqual(workspace.primary.cues[0]['text'],'Eski metin');self.assertEqual(workspace.secondary.cues[0]['text'],'İkinci')
        self.assertFalse(workspace.save_all_button.isEnabled())

    def test_applied_working_copy_edits_are_not_silently_discarded_on_close(self):
        from PySide6 import QtGui as G
        page=self.window.studio;page.add_paths([self.source]);page.format_action.choose('Kalın')
        self.assertTrue(page.is_dirty())
        event=G.QCloseEvent()
        with patch.object(self.window,'confirm',return_value=False):self.window.closeEvent(event)
        self.assertFalse(event.isAccepted());self.assertEqual(self.source.read_bytes(),self.raw)

    def test_matching_video_fps_is_used_automatically_before_sub_header(self):
        import json
        (self.folder/'Film.mkv').write_bytes(b'synthetic video')
        raw=json.dumps({'streams':[dict(avg_frame_rate='24/1',r_frame_rate='24/1')]}).encode()
        with patch('OtomatikSenkron.command',return_value=raw),patch('BilesenYollari.find_tool',return_value='ffprobe'),patch.object(self.UI.W.QInputDialog,'getItem') as prompt:
            self.window.studio.add_paths([self.source]);prompt.assert_not_called()
        self.assertEqual(self.window.studio.cues[0]['start'],1042)
        self.assertEqual(self.window.studio.sub_origin['fps'],'24')
        self.assertEqual(self.window.studio.sub_origin['fps_source'],'video')

    def test_variable_or_ambiguous_video_fps_is_not_guessed(self):
        import json
        from SubMetin import matching_video_fps,VideoFPSUnclear
        (self.folder/'Film.mkv').write_bytes(b'synthetic video')
        raw=json.dumps({'streams':[dict(avg_frame_rate='24000/1001',r_frame_rate='30/1')]}).encode()
        with patch('OtomatikSenkron.command',return_value=raw),patch('BilesenYollari.find_tool',return_value='ffprobe'):
            with self.assertRaises(VideoFPSUnclear):matching_video_fps(self.source)
        (self.folder/'Film.mp4').write_bytes(b'another video')
        with self.assertRaises(VideoFPSUnclear):matching_video_fps(self.source)

    def test_unclear_video_fps_requires_choice_even_with_sub_header(self):
        import json
        (self.folder/'Film.mkv').write_bytes(b'synthetic video')
        raw=json.dumps({'streams':[dict(avg_frame_rate='24000/1001',r_frame_rate='30/1')]}).encode()
        with patch('OtomatikSenkron.command',return_value=raw),patch('BilesenYollari.find_tool',return_value='ffprobe'),patch.object(self.UI.W.QInputDialog,'getItem',return_value=('24',True)) as prompt:
            self.window.studio.add_paths([self.source]);prompt.assert_called_once()
        self.assertEqual(self.window.studio.cues[0]['start'],1042)
