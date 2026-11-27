import os,sys,tempfile,unittest,json,csv,io,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
from SezonAltyaziDenetimi import analyze_season,report_json,report_csv,language
from unittest.mock import patch

SRT='1\n00:00:01,000 --> 00:00:03,000\n{t}\n\n2\n00:00:04,000 --> 00:00:06,000\n{t}\n'
class SeasonAuditTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def write(self,name,content=None):
  p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True)
  value=SRT.format(t='Merhaba') if content is None else content
  p.write_bytes(value if isinstance(value,bytes) else value.encode());return p
 def test_clean_episode(self):
  self.write('Series.S01E01.mkv',b'video')
  self.write('Series.S01E01.tr.srt');self.write('Series.S01E01.en.srt')
  r=analyze_season(self.root)
  self.assertEqual(r['summary']['episodes'],1);self.assertEqual(r['summary']['videos'],1)
  self.assertEqual(r['summary']['tr_subtitles'],1);self.assertEqual(r['summary']['source_subtitles'],1)
  self.assertFalse(r['cancelled'])
 def test_missing_subtitle(self):
  self.write('Series.S01E01.mkv',b'video')
  self.assertIn('Türkçe SRT eksik',analyze_season(self.root)['episodes'][0]['notes'])
 def test_duplicate_video_stays_ambiguous(self):
  self.write('Series.S01E01.mkv',b'a');self.write('Season 1/Series.S01E01.mp4',b'b')
  self.write('Series.S01E01.tr.srt');self.write('Series.S01E01.en.srt')
  r=analyze_season(self.root)['episodes'][0]
  self.assertTrue(any('birden fazla aday' in s for s in r['notes']))
  self.assertEqual(r['missing_candidates'],[])
 def test_different_show_names_are_separate(self):
  self.write('Alpha.S01E01.mkv',b'a');self.write('Beta.S01E01.mkv',b'b')
  self.assertEqual(analyze_season(self.root)['summary']['episodes'],2)
 def test_unknown_language_not_guessed(self):
  self.write('Series.S01E01.mkv',b'v');self.write('Series.S01E01.srt')
  r=analyze_season(self.root)['episodes'][0]
  self.assertEqual(len(r['unknown']),1);self.assertEqual(r['tr'],[])
 def test_srt_readonly(self):
  p=self.write('Series.S01E01.tr.srt');before=p.read_bytes()
  analyze_season(self.root);self.assertEqual(p.read_bytes(),before)
 def test_bad_srt_reported_and_continues(self):
  self.write('Series.S01E01.tr.srt','wrong');self.write('Series.S01E02.tr.srt')
  r=analyze_season(self.root)
  self.assertEqual(len(r['episodes']),2)
  self.assertTrue(any('incelenemedi' in s for s in r['episodes'][0]['notes']))
 def test_cancel(self):
  self.write('Series.S01E01.mkv',b'v');event=threading.Event();event.set()
  self.assertTrue(analyze_season(self.root,event)['cancelled'])
 def test_file_and_directory_limits_fail_without_silent_truncation(self):
  self.write('Series.S01E01.mkv',b'a');self.write('Series.S01E02.mkv',b'b')
  with patch('SezonAltyaziDenetimi.MAX_SEASON_FILES',1), self.assertRaisesRegex(ValueError,'hiçbir dosya sessizce atlanmadı'):
   analyze_season(self.root)
  nested=self.root/'nested';nested.mkdir();(nested/'Series.S01E03.mkv').write_bytes(b'c')
  with patch('SezonAltyaziDenetimi.MAX_SEASON_DIRECTORIES',1), self.assertRaisesRegex(ValueError,'klasör sınırı aşıldı'):
   analyze_season(self.root)
 def test_json_csv_valid(self):
  self.write('Series.S01E01.mkv',b'v');r=analyze_season(self.root)
  self.assertEqual(json.loads(report_json(r))['schema'],r['schema'])
  self.assertEqual(len(list(csv.reader(io.StringIO(report_csv(r))))),2)
 def test_symlink_not_followed(self):
  outside=self.root/'outside';outside.mkdir();self.write('outside/Series.S01E01.mkv',b'v')
  link=self.root/'lnk'
  try:link.symlink_to(outside,target_is_directory=True)
  except OSError:self.skipTest('No symlink permission')
  r=analyze_season(self.root);self.assertEqual(r['summary']['videos'],1)
 def test_csv_formula_injection_guard(self):
  from SezonAltyaziDenetimi import report_csv
  r=analyze_season(self.root)
  r['episodes']=[{'episode':'=BAD()', 'status':'inceleme', 'videos':['@link'], 'tr':[],
                  'source':[], 'quality':[], 'missing_candidates':[], 'notes':['+script']}]
  csv_text=report_csv(r)
  self.assertIn("'=BAD()",csv_text)
  self.assertIn("'@link",csv_text)
 def test_symlink_root_rejected(self):
  other=self.root/'real';other.mkdir();link=self.root/'rootlink'
  try:link.symlink_to(other,target_is_directory=True)
  except OSError:self.skipTest('No symlink permission')
  with self.assertRaises(ValueError):analyze_season(link)
 def test_translation_candidate_uncertain(self):
  self.write('Series.S01E01.mkv',b'v')
  self.write('Series.S01E01.en.srt',SRT.format(t='Hello'))
  self.write('Series.S01E01.tr.srt','1\n00:00:04,000 --> 00:00:06,000\nMerhaba\n')
  r=analyze_season(self.root)['episodes'][0]
  self.assertTrue(r['missing_candidates'])
  self.assertTrue(all('doğrulanmış' in x['classification'] for x in r['missing_candidates']))
if __name__=='__main__':unittest.main()
