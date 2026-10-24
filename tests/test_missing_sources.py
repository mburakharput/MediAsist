import sys,unittest,threading
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import EksikBolumKaynaklari as E
NAME='Law.and.Order.SVU.S28E03.720p.10bit.WEBRip.2CH.x265-PSA'

def job(**kw):return dict(dict(id=0,title='Law & Order: Special Victims Unit',year='',season=28,episode=3,preferences=dict(resolution='720p',group='PSA')),**kw)
def html(name=NAME,url='https://uploady.io/abc'):return f'<p><strong>{name}</strong><a href="{url}">UPLOADY</a></p>'

class SourceSearchTests(unittest.TestCase):
 def test_release_alias_episode_and_quality(self):
  release=E.parse_release(NAME+'.mkv');self.assertEqual(release['episodes'],[3]);self.assertEqual(E.classify(job(),release)['kind'],'match')
  self.assertEqual(E.classify(job(preferences={'resolution':'1080p'}),release)['kind'],'alternative')
  self.assertIsNone(E.classify(job(episode=4),release));self.assertIsNone(E.classify(job(title='Law & Order: Criminal Intent'),release))
 def test_year_and_missing_quality_are_not_full_matches(self):
  r=E.parse_release(NAME);self.assertEqual(E.classify(job(year='1999'),r)['kind'],'alternative')
  r['year']='2020';self.assertIsNone(E.classify(job(year='1999'),r))
 def test_multi_episode_and_archive_parts(self):
  r=E.parse_release(NAME.replace('E03','E03-E05')+'.part02.rar');self.assertEqual(r['episodes'],[3,4,5]);self.assertEqual(r['part'],2)
  r=E.parse_release(NAME.replace('S28E03','S28')+'.7z.001');self.assertEqual(r['part'],1);self.assertIsNone(E.classify(job(),r));self.assertEqual(E.classify(job(),r,True)['kind'],'pack')
 def test_scoped_code_only_link_and_no_script_execution(self):
  rows,_=E.parse_page(html()+'<script>throw new Error()</script>','https://post.rlsbb.to/show/',job());self.assertEqual(len(rows),1)
  ambiguous=f'<p><strong>{NAME}</strong><b>{NAME.replace("E03","E04")}</b><a href="https://uploady.io/id">file</a></p>'
  self.assertFalse(E.parse_page(ambiguous,'https://post.rlsbb.to/show/',job())[0])
 def test_source_posts_are_bound_to_correct_show_episode(self):
  page=f'<h2><a href="https://post.rlsbb.to/svu/">{NAME}</a></h2><h2><a href="https://evil.test/">{NAME}</a></h2>'
  self.assertEqual(E.parse_page(page,'https://search.rlsbb.to/',job())[1],['https://post.rlsbb.to/svu/'])
  self.assertFalse(E.parse_page(page,'https://search.rlsbb.to/',job(episode=4))[1])
 def test_unsafe_links_and_redirects_are_rejected(self):
  for u in ['javascript:alert(1)','file:///C:/test','https://uploady.io.evil.test/a','https://u:p@uploady.io/a','https://uploady.io:bad/a','http://uploady.io/a']:
   self.assertIsNone(E.link_info(u,'https://post.rlsbb.to/'))
  for u in ['http://search.rlsbb.to/','https://search.rlsbb.to.evil.test/','https://127.0.0.1/','https://user:pw@rlsbb.to/']:
   with self.assertRaises(ValueError):E.source_url(u)
  with self.assertRaises(ValueError):E.Redirects().redirect_request(None,None,302,'',{},'https://evil.test/')
 def test_intermediary_and_torrent_are_distinct(self):
  items,_=E.parse_page(html(url='https://protected.to/f-abcdef'), 'https://post.rlsbb.to/a/',job());self.assertEqual(items[0]['transport'],'intermediary')
  self.assertEqual(E.link_info('magnet:?xt=urn:btih:'+'a'*40,'')['transport'],'torrent')
  self.assertIsNone(E.link_info('magnet:?xt=bad',''))
 def test_jobs_only_verified_missing_no_unpublished_guessing(self):
  row=dict(kind='Dizi',match_status='Eşleşti',title='SVU',missing=[(28,3)],sample_release=NAME)
  jobs,dropped=E.make_jobs([row,row,dict(row,match_status='Eşleşme gerekli'),dict(row,kind='Film')]);self.assertEqual(len(jobs),1);self.assertEqual(jobs[0]['preferences']['codec'],'h265')
  self.assertEqual(E.make_jobs([row],limit=0)[1],1)
 def test_batch_keeps_partial_errors_and_honors_cancel(self):
  class Client:
   def get(self,url,cancel):
    if 'E04' in url:raise ValueError('offline')
    return dict(html=html(),url=url)
  result=E.run_search([job(),job(id=1,episode=4)],threading.Event(),lambda s:None,client=Client(),include_packs=False)
  self.assertEqual(len(result['items'][0]['results']),1);self.assertTrue(result['items'][1]['errors'])
  flag=threading.Event();flag.set();self.assertTrue(E.run_search([job()],flag,lambda s:None,client=Client())['cancelled'])
 def test_one_season_lookup_is_cached_and_links_deduplicated(self):
  calls=[]
  class Client:
   def get(self,url,cancel):calls.append(url);return dict(html=html(NAME.replace('S28E03','S28')),url=url)
  result=E.run_search([job(),job(id=1,episode=4)],threading.Event(),lambda s:None,client=Client())
  self.assertEqual(sum('E03' not in u and 'E04' not in u for u in calls),1)
  self.assertTrue(all(len(x['results'])==1 and x['results'][0]['kind']=='pack' for x in result['items']))
 def test_fetcher_limits_response_and_never_caches_challenge(self):
  from email.message import Message
  class Response:
   def __init__(self,data):self.data=data;self.headers=Message();self.headers['Content-Type']='text/html; charset=utf-8'
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def geturl(self):return 'https://search.rlsbb.to/'
   def read(self,size):data=self.data[:size];self.data=self.data[size:];return data
  client=E.SourceClient()
  with patch.object(client.opener,'open',return_value=Response(b'x'*11)),patch.object(E,'MAX_HTML',10):
   with self.assertRaises(ValueError):client.get('https://search.rlsbb.to/')
  client=E.SourceClient()
  with patch.object(client.opener,'open',return_value=Response(b'Checking your browser')):
   with self.assertRaises(ValueError):client.get('https://search.rlsbb.to/')
  self.assertFalse(client.cache)
 def test_bad_html_and_queue_limits_fail_cleanly(self):
  with self.assertRaises(ValueError):E.Page('<div>'*130)
  with self.assertRaises(ValueError):E.run_search([job()]*101,threading.Event(),lambda s:None)
if __name__=='__main__':unittest.main()
