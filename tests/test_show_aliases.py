import sys,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'));tempfile.tempdir=str(ROOT/'tests')
import DiziAdlari as D,KolayAdlandirici as K
SHOW=dict(id=103,name='Law & Order: Special Victims Unit',premiered='1999-09-20')

class ShowAliasTests(unittest.TestCase):
 def test_and_ampersand_and_separators(self):
  self.assertEqual(D.identity('Law.and.Order.SVU'),D.identity(SHOW['name']))
  self.assertEqual(D.identity('Law_&_Order_SVU'),D.identity(SHOW['name']))
  self.assertEqual(D.normalized_name('Andor'),'andor')
  self.assertNotEqual(D.identity('Law & Order'),D.identity(SHOW['name']))
 def test_short_name_falls_back_to_full_query_and_deduplicates(self):
  calls=[]
  def fetch(url):
   calls.append(url);return [dict(show=SHOW)] if 'Special' in url else []
  self.assertEqual(D.search('Law.and.Order.SVU',fetch),[SHOW]);self.assertTrue(any('Special' in q for q in calls));self.assertLessEqual(len(calls),3)
  self.assertEqual(D.search('SVU',lambda u:[dict(show=SHOW),dict(show=SHOW)]),[SHOW])
 def test_other_known_initialisms(self):
  for short,title in [('GOT','Game of Thrones'),('TWD','The Walking Dead'),('HIMYM','How I Met Your Mother'),('TBBT','The Big Bang Theory')]:
   with self.subTest(short=short):self.assertEqual(D.search(short,lambda u:[dict(show=dict(id=1,name=title))])[0]['name'],title)
 def test_similar_results_only_used_for_manual_choice(self):
  unrelated=dict(id=2,name='Law & Order: Criminal Intent');fetch=lambda u:[dict(show=unrelated)]
  self.assertEqual(D.search('Law and Order SVU',fetch),[])
  self.assertEqual(D.search('Law and Order SVU',fetch,allow_suggestions=True),[unrelated])
 def test_ambiguous_alias_requires_choice_and_year_filters(self):
  other=dict(SHOW,id=999,premiered='2020-01-01')
  def fetch(url):return [dict(show=SHOW),dict(show=other)] if '/search/' in url else dict(name='Anonymity')
  with patch.object(K,'fetch_tvmaze',side_effect=fetch):
   with self.assertRaises(K.EpisodeLookupError) as error:K.episode_title('Law and Order SVU',28,3)
   self.assertEqual(len(error.exception.candidates),2)
   self.assertEqual(K.episode_title('Law and Order SVU',28,3,year='1999'),'Anonymity')
 def test_s28e03_preview_uses_right_show_without_changing_source(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'Law.and.Order.SVU.S28E03.720p.10bit.WEBRip.x265.HEVC-PSA.mkv';p.write_bytes(b'original')
   calls=[]
   def fetch(url):
    calls.append(url)
    return [dict(show=SHOW)] if '/search/' in url else dict(name='Anonymity')
   with patch.object(K,'fetch_tvmaze',side_effect=fetch):publisher,name=K.analyze(p)
   self.assertIn('.S28E03.Anonymity.',name);self.assertEqual(publisher,'PSA');self.assertTrue(any('/shows/103/episodebynumber?season=28&number=3' in u for u in calls));self.assertEqual(p.read_bytes(),b'original')
 def test_archive_uses_same_alias_rules(self):
  import ArsivAnalizi as A
  with patch.object(A,'_request_json',side_effect=lambda u:[dict(show=SHOW)] if '/search/' in u else []):
   row=A._tvmaze_record('Law and Order SVU','1999')
  self.assertEqual(row['match_status'],'Eşleşti');self.assertEqual(row['show_id'],103)
 def test_old_failed_archive_cache_retries_and_preserves_user_choice(self):
  import ArsivAnalizi as A,time
  with tempfile.TemporaryDirectory() as tmp:
   base=Path(tmp);(base/'Law.and.Order.SVU.S28E03.720p.mkv').write_bytes(b'video');cache=base/'cache.json'
   key=A.scan_local(base)['groups'][0]['key']
   A._save_cache(cache,{key:dict(tvmaze=dict(match_status='TVmaze eşleşmesi yok',episodes=[]),tvmaze_at=time.time(),selected_show_id=103)})
   with patch.object(A,'_tvmaze_record',return_value=dict(match_status='Eşleşti',show_id=103,episodes=[])) as remote:A.analyze_archive(base,cache_path=cache)
   self.assertEqual(remote.call_count,1);self.assertEqual(remote.call_args.args[2],103)
   self.assertEqual(A._load_cache(cache)[key]['lookup_version'],2)
 def test_ambiguous_year_is_not_silently_ignored(self):
  with patch.object(K,'fetch_tvmaze',return_value=[dict(show=SHOW)]):
   with self.assertRaises(K.EpisodeLookupError):K.episode_title('SVU',28,3,year='2020')
if __name__=='__main__':unittest.main()
