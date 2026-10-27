import os,sys,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
from AltyaziKodlama import convert,save_copy,open_dialog

TEXT='1\r\n00:00:01,000 --> 00:00:03,000\r\n<i>Çığ, ışık, İSTANBUL, öğüş.</i>\r\n'
class EncodingTests(unittest.TestCase):
    def test_turkish_characters_tags_times_and_newlines_round_trip(self):
        for source in ('utf-8','utf-8-sig','cp1254'):
            for target in ('utf-8-sig','cp1254'):
                with self.subTest(source=source,target=target):
                    text,payload,_=convert(TEXT.encode(source),target)
                    self.assertEqual(text,TEXT);self.assertEqual(payload.decode(target),TEXT)
    def test_unrepresentable_characters_and_replacement_marker_are_rejected(self):
        for extra in ('😀','中文','�'):
            with self.subTest(extra=extra),self.assertRaises(ValueError):convert((TEXT+extra).encode('utf-8'),'cp1254')
    def test_unicode_copy_keeps_characters_not_supported_by_windows_turkish(self):
        text=TEXT+'😀 中文';self.assertEqual(convert(text.encode('utf-8'),'utf-8-sig')[1].decode('utf-8-sig'),text)
    def test_copy_preserves_source_and_refuses_existing_source_or_changed_file(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder:
            source=Path(folder)/'a.srt';target=Path(folder)/'a.utf8.srt';raw=TEXT.encode('cp1254');source.write_bytes(raw)
            save_copy(source,target,raw,'utf-8-sig');self.assertEqual(source.read_bytes(),raw);self.assertEqual(target.read_text('utf-8-sig').replace('\n','\r\n'),TEXT)
            with self.assertRaises(FileExistsError):save_copy(source,target,raw,'utf-8-sig')
            with self.assertRaises(ValueError):save_copy(source,source,raw,'utf-8-sig')
            source.write_bytes(b'changed')
            with self.assertRaises(ValueError):save_copy(source,Path(folder)/'new.srt',raw,'utf-8-sig')
            self.assertFalse((Path(folder)/'new.srt').exists())

class SpeedAndEncodingUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'a.srt';self.raw=TEXT.encode('cp1254');self.source.write_bytes(self.raw)
        self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater);self.page=self.window.studio;self.page.add_paths([self.source])
    def test_encoding_preview_is_unicode_and_cancelling_writes_nothing(self):
        with patch.object(UI.W.QDialog,'exec',return_value=0):dialog=open_dialog(self.page)
        self.assertIn('Çığ',dialog.encoding_preview.toPlainText());self.assertTrue(dialog.encoding_save.isEnabled())
        self.assertEqual(self.source.read_bytes(),self.raw);self.assertEqual(list(Path(self.tmp.name).iterdir()),[self.source])
    def test_speed_slider_plus_minus_presets_normal_and_limits(self):
        panel=self.page.video_panel
        with patch.object(panel.player,'setPlaybackRate') as set_rate:
            panel.speed_slider.setValue(110);set_rate.assert_called_with(1.1)
            self.assertEqual(panel.speed_value.text(),'1.10×')
            panel.speed_minus.click();set_rate.assert_called_with(1.05)
            panel.speed_plus.click();set_rate.assert_called_with(1.1)
            panel.speed_presets[0.5].click();set_rate.assert_called_with(0.5)
            panel.speed_presets[3.0].click();set_rate.assert_called_with(3.0)
            panel.speed_plus.click();self.assertEqual(panel.speed_slider.value(),300)
            panel.speed_slider.setValue(25);panel.speed_minus.click();self.assertEqual(panel.speed_slider.value(),25)
            panel.speed_normal.click();set_rate.assert_called_with(1.0)
        self.assertEqual(self.source.read_bytes(),self.raw)
        self.assertEqual(self.page.cues[0]['start'],1000)

    def test_play_cue_and_capture_times_do_not_write_source(self):
        panel=self.page.video_panel;panel.path=self.source
        with patch.object(panel.player,'duration',return_value=10000),patch.object(panel.player,'setPosition') as seek,patch.object(panel.player,'play') as play:
            panel.play_cue();seek.assert_called_once_with(1000);play.assert_called_once();self.assertEqual(panel.play_until,3000)
        with patch.object(panel.player,'position',return_value=1500):panel.capture_time('start')
        with patch.object(panel.player,'position',return_value=2500):panel.capture_time('end')
        self.assertEqual(self.page.start.text(),'00:00:01,500');self.assertEqual(self.page.end.text(),'00:00:02,500')
        self.assertEqual(self.source.read_bytes(),self.raw)
