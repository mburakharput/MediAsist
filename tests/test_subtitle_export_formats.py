import os,sys,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
from AltyaziDisAktar import render,export_copy,open_dialog
CUES=[dict(start=124700,end=125900,text='<i>Çığ ve ışık</i>')]
class ExportTests(unittest.TestCase):
 def test_formats_preserve_times_and_turkish_text(self):
  for suffix in ('.srt','.ass','.vtt'):
   content=render(CUES,suffix).decode('utf-8-sig');self.assertIn('Çığ ve ışık',content)
  self.assertIn('00:02:04,700 --> 00:02:05,900',render(CUES,'.srt').decode('utf-8-sig'))
  self.assertIn('00:02:04.700 --> 00:02:05.900',render(CUES,'.vtt').decode())
  self.assertTrue(render(CUES,'.vtt').startswith(b'WEBVTT\n\n'))
 def test_rejects_existing_target_source_and_invalid_cues(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'tests') as name:
   source=Path(name)/'source.srt';source.write_bytes(b'original');target=Path(name)/'copy.srt';target.write_bytes(b'existing')
   with self.assertRaises(ValueError):export_copy(source,source,CUES)
   with self.assertRaises(FileExistsError):export_copy(source,target,CUES)
   with self.assertRaises(ValueError):export_copy(source,Path(name)/'invalid.srt',[dict(start=10,end=5,text='bad')])
   self.assertEqual(source.read_bytes(),b'original');self.assertEqual(target.read_bytes(),b'existing');self.assertFalse((Path(name)/'invalid.srt').exists())
 def test_vtt_drops_unsupported_position_and_font_but_not_words(self):
  content=render([dict(start=0,end=1000,text=r'{\an8}<font color="#ff0000">Şarkı</font>')],'.vtt').decode()
  self.assertIn('Şarkı',content);self.assertNotIn('an8',content);self.assertNotIn('<font',content)
class ExportUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
  self.source=Path(self.tmp.name)/'source.srt';self.raw=b'1\n00:00:01,000 --> 00:00:03,000\nOriginal\n';self.source.write_bytes(self.raw)
  self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater);self.page=self.window.studio;self.page.add_paths([self.source])
 def test_selected_ass_export_uses_draft_and_keeps_open_source(self):
  target=Path(self.tmp.name)/'new.ass';self.page.text.setPlainText('Taslak çeviri')
  with patch.object(UI.W.QFileDialog,'getSaveFileName',return_value=(str(target),'ASS altyazısı (*.ass)')):
   result=open_dialog(self.page)
  self.assertEqual(result,target);self.assertIn('Taslak çeviri',target.read_text('utf-8-sig'))
  self.assertEqual(self.source.read_bytes(),self.raw);self.assertEqual(self.page.path,self.source.resolve());self.assertEqual(self.page.text.toPlainText(),'Taslak çeviri')
 def test_cancel_writes_nothing(self):
  with patch.object(UI.W.QFileDialog,'getSaveFileName',return_value=('','')):self.assertIsNone(open_dialog(self.page))
  self.assertEqual(list(Path(self.tmp.name).iterdir()),[self.source]);self.assertEqual(self.source.read_bytes(),self.raw)
 def test_filter_controls_extension_and_top_button_is_export(self):
  target=Path(self.tmp.name)/'new.ass'
  with patch.object(UI.W.QFileDialog,'getSaveFileName',return_value=(str(target),'WebVTT altyazısı (*.vtt)')):self.page.quick_save.click()
  self.assertTrue(target.with_suffix('.vtt').read_text().startswith('WEBVTT'));self.assertFalse(target.exists());self.assertEqual(self.source.read_bytes(),self.raw)
