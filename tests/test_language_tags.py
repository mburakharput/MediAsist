import sys,os,tempfile,unittest,threading
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'));tempfile.tempdir=str(ROOT/'tests')
import MKVIslem as E
from SesIzAdlari import *

class LanguageTagTests(unittest.TestCase):
 def test_existing_tags_never_overwritten_or_named(self):
  t=dict(id=1,type='audio',properties=dict(language='jpn',track_name='Original'))
  self.assertFalse(has_metadata_changes(dict(tracks=[t])))
  self.assertIsNone(inferred_language(dict(t,properties=dict(language_ietf='und',language='eng',track_name='Turkish'))))
 def test_missing_labels_for_audio_and_subtitle_only_when_clear(self):
  for kind in ['audio','subtitles']:
   self.assertEqual(inferred_language(dict(type=kind,properties=dict(language='und',track_name='English Commentary'))),'eng')
   self.assertEqual(inferred_language(dict(type=kind,properties=dict(language='und',track_name='Türkçe'))),'tur')
   for name in ['Original','English / Turkish','Not English','This is English']:
    self.assertIsNone(inferred_language(dict(type=kind,properties=dict(language='und',track_name=name))))
 def test_only_redundant_titles_removed_and_roles_preserved(self):
  for kind in ['audio','subtitles']:
   self.assertEqual(track_name_update(dict(type=kind,properties=dict(language='eng',track_name='İngilizce'))),'')
   self.assertEqual(track_name_update(dict(type=kind,properties=dict(language='eng',track_name='English'))),'')
   self.assertIsNone(track_name_update(dict(type=kind,properties=dict(language='eng',track_name='Director commentary'))))
  self.assertEqual(track_name_update(dict(type='audio',properties=dict(language='eng',track_name='İngilizce · Yorum'))),'Yorum')
 def test_marker_survives_empty_subtitle_name(self):
  t=dict(type='subtitles',properties=dict(language='tur',track_name='',uid=embedded_uid('test')));self.assertTrue(is_embedded(t))
 def test_real_remux_missing_tags_and_blank_titles(self):
  from BilesenYollari import find_tool
  from OtomatikSenkron import command
  from IslemUyarlari import install_mkv_rules
  install_mkv_rules()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);video=root/'demo.mkv';sub=root/'input.srt';sub.write_text('1\n00:00:00,100 --> 00:00:00,900\nDeneme.\n',encoding='utf8')
   command([find_tool('ffmpeg'),'-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=10','-f','lavfi','-i','anullsrc=r=16000:cl=mono','-i',str(sub),'-t','1','-c:v','mpeg4','-c:a','aac','-c:s','srt','-metadata:s:a:0','language=und','-metadata:s:a:0','title=English','-metadata:s:s:0','language=und','-metadata:s:s:0','title=Türkçe',str(video)])
   tool=find_tool('mkvmerge');data=E.inspect(tool,video);kept,removed,unclear,default=E.plan(data);self.assertFalse(unclear)
   E.process(tool,video,data,kept,removed,default,normalize_audio_names=True,keep_backup=False,log_enabled=False)
   actual=E.inspect(tool,video);tracks=[t for t in actual['tracks'] if t['type'] in ('audio','subtitles')]
   self.assertEqual([E.language(t) for t in tracks],['en','tr']);self.assertTrue(all(not t['properties'].get('track_name') for t in tracks));self.assertFalse(has_metadata_changes(actual))
if __name__=='__main__':unittest.main()
