import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys,tempfile,threading,unittest,json,zipfile,stat
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import _isolation
from GuvenliDosya import exclusive_write
from IceriAktarma import extract_zip,discover,enrich

class ZipTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.stage=self.root/'staging'
 def tearDown(self):self.tmp.cleanup()
 def archive(self,entries):
  p=self.root/'Show.zip'
  with zipfile.ZipFile(p,'w') as z:
   for name,data in entries:z.writestr(name,data)
  return p
 def test_zip_keeps_original_extracts_video_and_subtitles_only(self):
  p=self.archive([('Season/Show.S01E01.mkv',b'video'),('Season/Show.S01E01.tr.srt',b'sub'),('run.exe',b'ignored')]);raw=p.read_bytes()
  folder,files=extract_zip(p,self.stage);self.assertEqual(len(files),2);self.assertEqual(p.read_bytes(),raw);self.assertFalse((folder/'run.exe').exists())
 def test_traversal_drive_reserved_and_links_rejected(self):
  for name in ['../escape.mkv','C:/escape.mkv','/escape.mkv','folder/CON.mkv','a/../../x.mkv','a\\..\\x.mkv']:
   p=self.archive([(name,b'x')])
   with self.assertRaises(ValueError):extract_zip(p,self.stage)
  p=self.root/'link.zip'
  with zipfile.ZipFile(p,'w') as z:
   info=zipfile.ZipInfo('link.mkv');info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(info,b'../target')
  with self.assertRaises(ValueError):extract_zip(p,self.stage)
  self.assertEqual(list(self.stage.iterdir()),[])
 def test_duplicate_windows_names_fail_closed(self):
  p=self.archive([('A.mkv',b'a'),('a.mkv',b'b')])
  with self.assertRaises(ValueError):extract_zip(p,self.stage)
 def test_cancel_deletes_only_private_stage(self):
  p=self.archive([('a.mkv',b'x')]);e=threading.Event();e.set()
  result=discover([p],cancel=e,staging=self.stage);self.assertTrue(result['cancelled']);self.assertTrue(p.exists())
 def test_broken_zip_does_not_hide_other_inputs(self):
  p=self.root/'bad.zip';p.write_bytes(b'bad');video=self.root/'a.mkv';video.write_bytes(b'ok')
  result=discover([p,video],staging=self.stage);self.assertEqual(result['paths'],[video]);self.assertTrue(result['warnings'])
 def test_single_series_requests_once_for_multiple_episodes(self):
  paths=[self.root/f'Show.S01E{n:02}.mkv' for n in (1,2)]
  show=dict(id=1,name='Show',premiered='2020-01-01',ended='2020-02-01',status='Ended',type='Scripted',genres=[])
  seasons=[dict(number=1,premiereDate='2020-01-01',endDate='2020-02-01')];episodes=[dict(season=1,number=n,name=f'Part {n}') for n in (1,2)]
  with patch('KolayAdlandirici.search_series',return_value=[show]) as search,patch('KolayAdlandirici.fetch_tvmaze',side_effect=[show,seasons,episodes]) as fetch:
   result=enrich(paths)
  self.assertEqual(search.call_count,1);self.assertEqual(fetch.call_count,3)
  self.assertTrue(all(v['single'] for v in result.values()));self.assertEqual(result[str(paths[1])]['data']['episode_title'],'Part 2')
 def test_ambiguous_identity_never_guessed(self):
  p=self.root/'Show.S01E01.mkv'
  with patch('KolayAdlandirici.search_series',return_value=[dict(id=1),dict(id=2)]),patch('KolayAdlandirici.fetch_tvmaze') as fetch:
   result=enrich([p])[str(p)]
  self.assertEqual(len(result['candidates']),2);fetch.assert_not_called();self.assertIn('error',result)
 def test_documentary_running_and_animation_classification(self):
  for show_type,genres,expected in [('Animation',[],'Animasyon'),('Documentary',[],'Belgesel'),('Scripted',[],'Devam eden dizi')]:
   show=dict(id=1,name='Show',premiered='2020-01-01',status='Running',type=show_type,genres=genres)
   with patch('KolayAdlandirici.search_series',return_value=[show]),patch('KolayAdlandirici.fetch_tvmaze',side_effect=[show,[dict(number=1),dict(number=2)],[dict(season=1,number=1,name='Pilot')]]):
    result=enrich([Path('Show.S01E01.mkv')])['Show.S01E01.mkv']
   self.assertFalse(result['single']);self.assertEqual(result['category'],expected)

 def test_numeric_episode_uses_zip_series_name(self):
  p=self.root/'stage'/'01.mkv';origin={str(p):dict(zip=str(self.root/'Show.2020.zip'))}
  show=dict(id=1,name='Show',premiered='2020-01-01',status='Ended',type='Scripted',genres=[])
  with patch('KolayAdlandirici.search_series',return_value=[show]),patch('KolayAdlandirici.fetch_tvmaze',side_effect=[show,[dict(number=1)],[dict(season=1,number=1,name='Pilot')]]):
   result=enrich([p],origins=origin)[str(p)]
  self.assertEqual(result['data']['title'],'Show');self.assertEqual(result['data']['number'],'01');self.assertNotIn('error',result)

class SafetyTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_atomic_srt_failure_leaves_no_final_file(self):
  target=self.root/'out.srt'
  with patch('GuvenliDosya.os.fsync',side_effect=OSError('disk full')):
   with self.assertRaises(OSError):exclusive_write(target,b'subtitle')
  self.assertFalse(target.exists());self.assertEqual(list(self.root.iterdir()),[])
 def test_output_never_overwrites_existing_file(self):
  target=self.root/'out';target.write_bytes(b'original')
  with self.assertRaises(FileExistsError):exclusive_write(target,b'new')
  self.assertEqual(target.read_bytes(),b'original')
 def test_move_rollbacks_continue_when_all_journal_writes_fail(self):
  import Profiller
  files=[self.root/f'{n}.mkv' for n in range(3)]
  for n,p in enumerate(files):p.write_bytes(bytes([n]))
  targets=[self.root/f't{n}.mkv' for n in range(3)];count=[0]
  def fsync(fd):
   count[0]+=1
   if count[0]>=5:raise OSError('journal disk full')
  with patch('Profiller.os.fsync',side_effect=fsync):
   with self.assertRaises(OSError):Profiller.execute(list(zip(files,targets)),self.root/'logs')
  self.assertTrue(all(p.exists() for p in files));self.assertFalse(any(p.exists() for p in targets))
 def mkv(self,run_action=None,log_action=None):
  import MKVIslem as e
  source=self.root/'film.mp4';source.write_bytes(b'original');target=source.with_suffix('.mkv')
  def run(args):
   Path(args[2]).write_bytes(b'output')
   if run_action:run_action(source,target)
   return type('Result',(),{'returncode':0})()
  data={'tracks':[dict(type='video',codec='AVC')],'container':{'type':'MP4'}}
  return e,source,target,data,run
 def test_mkv_target_race_preserves_third_party_and_source(self):
  e,source,target,data,run=self.mkv(lambda s,t:t.write_bytes(b'third-party'))
  with patch.object(e,'run',side_effect=run),patch.object(e,'inspect',return_value=data),patch.object(e,'verify'):
   with self.assertRaises(FileExistsError):e.process('mkvmerge',source,data,[],[],None)
  self.assertEqual(target.read_bytes(),b'third-party');self.assertEqual(source.read_bytes(),b'original')
 def test_mkv_source_change_during_remux_stops(self):
  e,source,target,data,run=self.mkv(lambda s,t:s.write_bytes(b'changed'))
  with patch.object(e,'run',side_effect=run),patch.object(e,'inspect',return_value=data),patch.object(e,'verify'):
   with self.assertRaisesRegex(RuntimeError,'değişti'):e.process('mkvmerge',source,data,[],[],None)
  self.assertEqual(source.read_bytes(),b'changed');self.assertFalse(target.exists())
 def test_mkv_logging_failure_cannot_skip_restore(self):
  e,source,target,data,run=self.mkv()
  def log(folder,status,*args):
   if status in ('YEDEKLENDİ','HATA','GERİ ALINDI'):raise OSError('log failure')
  with patch.object(e,'run',side_effect=run),patch.object(e,'inspect',return_value=data),patch.object(e,'verify'),patch.object(e,'write_log',side_effect=log):
   with self.assertRaises(OSError):e.process('mkvmerge',source,data,[],[],None)
  self.assertEqual(source.read_bytes(),b'original');self.assertFalse(target.exists())
 def test_successful_mkv_keeps_original_backup(self):
  e,source,target,data,run=self.mkv()
  with patch.object(e,'run',side_effect=run),patch.object(e,'inspect',return_value=data),patch.object(e,'verify'):e.process('mkvmerge',source,data,[],[],None)
  backups=list(self.root.glob('*.backup'));self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),b'original');self.assertEqual(target.read_bytes(),b'output')
 def test_cache_malformed_shapes_ignored(self):
  from ArsivAnalizi import _load_cache
  p=self.root/'cache.json'
  for value in [[],None,{'version':1,'records':{'bad':{'tvmaze_at':'invalid'}}},{'version':1,'records':{'bad':[]}}]:
   p.write_text(json.dumps(value),encoding='utf8');self.assertEqual(_load_cache(p),{})
 def test_bad_episode_does_not_abort_inventory(self):
  from ArsivAnalizi import scan_local
  for n in ['Show.S01E01E03.mkv','Good.S01E01.mkv']:(self.root/n).write_bytes(b'x')
  result=scan_local(self.root);self.assertEqual(len(result['groups']),1);self.assertEqual(len(result['warnings']),1)
 def test_different_series_not_duplicate_episode(self):
  from AltyaziEsleme import audit_archive
  for n in ['First.S01E01.mkv','Second.S01E01.mkv']:(self.root/n).write_bytes(b'x')
  self.assertFalse(any(f['category']=='Bölüm kimliği tekrarı' for f in audit_archive(self.root)['findings']))
 def test_repaired_subtitle_can_be_opened_in_studio(self):
  from OnarmaOnizleme import Review
  from SrtKayit import kaydet
  from AltyaziMotoru import read_srt
  p=self.root/'sub.srt';p.write_text('1\n00:00:01,000 --> 00:00:02,000\nÇeviri: Ornek\n\n2\n00:00:03,000 --> 00:00:04,000\nMerhaba.\n',encoding='utf8')
  output=kaydet(Review.load(p));self.assertEqual(len(read_srt(output)[1]),1)
 def test_all_srt_readers_accept_utf16_and_turkish_legacy(self):
  from AltyaziMotoru import read_srt
  from OnarmaOnizleme import Review
  from WordDenetim import parse_srt
  p=self.root/'sub.srt';text='1\n00:00:01,000 --> 00:00:02,000\nÇığ şükrü.\n'
  for enc in ('utf-16','cp1254'):
   p.write_bytes(text.encode(enc));self.assertEqual(len(read_srt(p)[1]),1);self.assertEqual(len(Review.load(p).cues),1);self.assertEqual(len(parse_srt(p)),1)
 def test_poster_backup_tamper_does_not_modify_ini(self):
  from PosterMotoru import restore,ICON,MARKER
  import hashlib
  ini=self.root/'desktop.ini';ini.write_bytes(b'current');icon=self.root/ICON;icon.write_bytes(b'icon');backup='.mediasist-desktop-'+'a'*32+'.bak';(self.root/backup).write_bytes(b'tampered')
  state=dict(version=1,icon=ICON,backup=backup,backup_hash='incorrect',ini_hash=hashlib.sha256(b'current').hexdigest(),icon_hash=hashlib.sha256(b'icon').hexdigest())
  (self.root/MARKER).write_text(json.dumps(state),encoding='utf8')
  with self.assertRaisesRegex(ValueError,'Yedek'):restore(self.root)
  self.assertEqual(ini.read_bytes(),b'current')
 def test_word_partial_results_survive_later_file_failure(self):
  from contextlib import contextmanager
  import IslemUyarlari as adapter
  @contextmanager
  def session():yield object(),{}
  p=self.root/'sub.srt';p.write_text('1\n00:00:01,000 --> 00:00:02,000\nMerhaba.\n',encoding='utf8')
  q=self.root/'bad.srt';q.write_text('invalid',encoding='utf8')
  with patch('WordBaglanti.word_session',session),patch('WordDenetim.inspect_file',return_value=(1,[])),patch('WordDenetim.save_report',return_value=self.root/'report'),patch('WordDenetim.save_timing_report'):
   result=adapter.inspect_word_files([p,q],threading.Event(),lambda x:None)
  self.assertEqual(len(result['reviews']),1);self.assertEqual(len(result['errors']),1)

class JournalTests(unittest.TestCase):
 def test_verified_undo_and_modified_file_guard(self):
  from Profiller import execute
  from GecmisIslem import undo_plan
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);a=root/'a.mkv';b=root/'b.mkv';a.write_bytes(b'original')
   journal=execute([(a,b)],root/'logs');self.assertEqual(undo_plan(journal),[(b,a)])
   b.write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'değişmiş'):undo_plan(journal)
 def test_unhashed_old_journal_not_auto_reversed(self):
  from GecmisIslem import undo_plan
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);a=root/'a';b=root/'b';b.write_bytes(b'payload');journal=root/'log.jsonl'
   journal.write_text(json.dumps(dict(state='done',source=str(a),target=str(b))),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'özeti'):undo_plan(journal)
 def test_windows_recovery_fallback_without_hardlink(self):
  import KurtarmaGuvenli as recovery
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);backup=root/'.a.mkv.012345abcdef.backup';backup.write_bytes(b'original');target=root/'a.mkv'
   plan=dict(backup=backup,destination=target,size=backup.stat().st_size,mtime_ns=backup.stat().st_mtime_ns,sha256=recovery.sha256(backup))
   with patch.object(recovery.os,'link',side_effect=OSError('unsupported')):recovery.restore(plan)
   self.assertEqual(target.read_bytes(),b'original');self.assertTrue(backup.exists())

class IntakeUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  import ModernArayuz as UI
  cls.UI=UI;cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  import ModernModuller as modules
  self.guards=[patch.object(self.UI,'PROFILE_FILE',self.root/'profiles.json'),patch.object(self.UI,'BASE',self.root),patch.object(modules,'BASE',self.root),patch.object(self.UI.W.QMessageBox,'warning')]
  for p in self.guards:p.start()
  self.window=self.UI.MainWindow()
 def tearDown(self):
  _isolation.drain(self.window);self.window.studio.path=None;self.window.review.reviews=[];self.window.close();self.window.deleteLater();self.app.processEvents()
  for p in reversed(self.guards):p.stop()
  self.tmp.cleanup()
 def test_studio_lists_folder_and_zip_subtitles_without_word(self):
  text='1\n00:00:01,000 --> 00:00:02,000\nMerhaba.\n';p=self.root/'one.srt';p.write_text(text,encoding='utf8');z=self.root/'subs.zip'
  with zipfile.ZipFile(z,'w') as f:f.writestr('two.srt',text)
  self.window.navigate('Altyazı Stüdyosu');self.window.studio_tabs.setCurrentWidget(self.window.studio)
  with patch('IceriAktarmaEkrani.discover',wraps=lambda inputs,*args:discover(inputs,*args,staging=self.root/'stage')):
   self.window.handle_dropped_paths([p,z]);_isolation.drain(self.window)
  self.assertEqual(self.window.studio.input_list.count(),2);self.assertEqual(self.window.studio.path,p)
 def test_subtitles_only_zip_routes_from_naming_to_studio(self):
  z=self.root/'subs.zip'
  with zipfile.ZipFile(z,'w') as f:f.writestr('one.srt','1\n00:00:01,000 --> 00:00:02,000\nMerhaba.\n')
  with patch('IceriAktarmaEkrani.discover',wraps=lambda inputs,*args:discover(inputs,*args,staging=self.root/'stage')):
   self.window.handle_dropped_paths([z]);_isolation.drain(self.window)
  self.assertEqual(self.window.current_menu,'Altyazı Stüdyosu');self.assertEqual(len(self.window.studio.inputs),1)
 def test_mkv_drop_lists_files_even_when_tool_missing(self):
  paths=[]
  for n in ('one.mkv','two.mp4'):p=self.root/n;p.write_bytes(b'video');paths.append(p)
  self.window.navigate('MKV Merkezi')
  with patch('MKVIslem.find_mkvmerge',side_effect=FileNotFoundError('mkvmerge yok')):
   self.window.handle_dropped_paths([self.root]);_isolation.drain(self.window)
  self.assertEqual(len(self.window.mkv.jobs),2);self.assertTrue(all('yok' in j['state'] for j in self.window.mkv.jobs))
 def test_miniseries_plan_names_and_year_folder(self):
  from Profiller import SINGLE_FOLDER
  p=self.root/'stage'/'Show.S01E01.720p.mkv';p.parent.mkdir();p.write_bytes(b'video')
  data=__import__('IceriAktarma').name_data(p);data.update(title='Show',year='2020',start_year='2020',episode_title='Pilot')
  self.window.archive.add_imported([p],{str(p):dict(data=data,single=True,category='Mini dizi')},{str(p):dict(base=str(self.root),zip=str(self.root/'Show.zip'))},[])
  row=self.window.archive.rows[0];self.assertEqual(row['target'].parent,self.root/'Show (2020)');self.assertIn('Pilot',row['target'].name);self.assertIn('S01E01',row['target'].name)
  with patch.object(self.window,'show_plan',return_value=True):self.window.archive.apply();_isolation.drain(self.window)
  self.assertEqual(self.window.archive.rows,[]);self.assertTrue(row['path'].exists())
 def zip_enrichment(self,paths,*args):
  from IceriAktarma import name_data
  result={}
  for p in paths:
   data=name_data(p);data.update(title='Show',year='2020',start_year='2020',end_year='2020',episode_title='Pilot '+data.get('number',''))
   result[str(p)]=dict(data=data,single=True,category='Mini dizi',key='show|2020')
  return result
 def test_naming_zip_stays_in_naming_and_publishes_beside_zip(self):
  z=self.root/'Season Pack.zip'
  with zipfile.ZipFile(z,'w') as f:
   f.writestr('Season 01/Show.S01E01.720p.mkv',b'video')
   f.writestr('Season 01/Show.S01E01.720p.tr.srt',b'subtitle')
  original=z.read_bytes();self.window.navigate('İsimlendirme')
  with patch('IceriAktarmaEkrani.discover',wraps=lambda inputs,*args:discover(inputs,*args,staging=self.root/'stage')),patch('IceriAktarmaEkrani.enrich',side_effect=self.zip_enrichment):
   self.window.handle_dropped_paths([z]);_isolation.drain(self.window)
  page=self.window.naming;self.assertEqual(self.window.current_menu,'İsimlendirme');self.assertEqual(len(page.rows),1);self.assertEqual(len(self.window.archive.rows),0)
  target=page.rows[0]['target'];self.assertEqual(target.parent,self.root/'Season Pack'/'Season 01');self.assertIn('Pilot',target.name)
  with patch.object(self.window,'show_plan',return_value=True):page.apply();_isolation.drain(self.window)
  self.assertEqual(page.rows,[]);self.assertEqual(target.read_bytes(),b'video');self.assertEqual(z.read_bytes(),original)
  self.assertEqual(target.with_name(target.stem+'.tr.srt').read_bytes(),b'subtitle')
 def test_archive_multiple_zips_stay_in_archive(self):
  archives=[]
  for n in (1,2):
   z=self.root/f'part{n}.zip'
   with zipfile.ZipFile(z,'w') as f:f.writestr(f'Show.S01E{n:02}.720p.mkv',b'video')
   archives.append(z)
  self.window.navigate('Arşiv Düzenleyici')
  with patch('IceriAktarmaEkrani.discover',wraps=lambda inputs,*args:discover(inputs,*args,staging=self.root/'stage')),patch('IceriAktarmaEkrani.enrich',side_effect=self.zip_enrichment):
   self.window.handle_dropped_paths(archives);_isolation.drain(self.window)
  self.assertEqual(self.window.current_menu,'Arşiv Düzenleyici');self.assertEqual(len(self.window.archive.rows),2);self.assertEqual(len(self.window.naming.rows),0)
  self.assertTrue(all(row['target'].parent==self.root/'Show (2020)' for row in self.window.archive.rows))
 def test_movie_zip_uses_movie_profile_without_series_lookup(self):
  z=self.root/'Movie.zip'
  with zipfile.ZipFile(z,'w') as f:f.writestr('Movie.2024.1080p.mkv',b'video')
  self.window.naming.kind.setCurrentText('Film');self.window.navigate('İsimlendirme')
  with patch('IceriAktarmaEkrani.discover',wraps=lambda inputs,*args:discover(inputs,*args,staging=self.root/'stage')),patch('IceriAktarmaEkrani.enrich') as enrich:
   self.window.handle_dropped_paths([z]);_isolation.drain(self.window)
  enrich.assert_not_called();self.assertEqual(self.window.current_menu,'İsimlendirme');self.assertEqual(self.window.naming.rows[0]['error'],'');self.assertEqual(self.window.naming.rows[0]['target'].parent,self.root/'Movie')
 def test_zip_add_buttons_use_mixed_file_picker_in_both_pages(self):
  with patch('MedyaSecimi.choose_media') as picker:
   self.window.naming.add();picker.assert_called_with(self.window,'İsimlendirme')
   self.window.archive.add();picker.assert_called_with(self.window,'Arşiv Düzenleyici')

 def test_last_window_geometry_is_saved(self):
  import UygulamaAyarlari as settings
  self.window.resize(1210,810);self.window.show();self.app.processEvents()
  with patch.object(settings,'SETTINGS_FILE',self.root/'prefs.json'):self.window.close()
  saved=json.loads((self.root/'prefs.json').read_text(encoding='utf8'));self.assertEqual(saved['last_width'],1210);self.assertEqual(saved['last_height'],810)

if __name__=='__main__':unittest.main()
