import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import threading
import time
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'_runtime'),str(ROOT/'uygulama')]
tempfile.tempdir=str(Path(__file__).resolve().parent)
import _isolation
import ModernArayuz as UI
import ModernModuller as Modules
import IslemUyarlari as Adapter
import UygulamaAyarlari as Settings

def simulated_exclusive_publish(source,target):
    # This sandbox denies hardlinks. Simulate only the publication primitive;
    # production retains V24's fail-closed os.link implementation unchanged.
    with Path(target).open('xb') as out:out.write(Path(source).read_bytes())

class EngineAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.cancel=threading.Event()
    def tearDown(self):self.temp.cleanup()
    def source(self):
        path=self.root/'example.srt';path.write_text('1\n00:00:01,000 --> 00:00:03,000\nmerhba dünya.\n',encoding='utf8');return path
    def test_manual_edit_session_and_source_guard(self):
        from OnarmaOnizleme import Review,Proposal
        from IncelemeOturumu import save_session,load_session
        from SrtKayit import kaydet
        Adapter.install_manual_rules();path=self.source();review=Review.load(path);p=Proposal(0,'WORD YAZIM','merhba',['merhaba'],0,6);review.proposals.append(p)
        Adapter.accept_sentence(review,p,'Yeni cümle.');self.assertEqual(review.cue_text(0),'Yeni cümle.')
        session=self.root/'session.json';save_session(session,[review],cursor=[0,review.proposals.index(p)])
        loaded=load_session(session);self.assertEqual(loaded.reviews[0].cue_text(0),'Yeni cümle.')
        output=kaydet(loaded.reviews[0]);self.assertIn('Yeni cümle.',output.read_text(encoding='utf8'))
        path.write_text('changed',encoding='utf8')
        with self.assertRaises(ValueError):load_session(session)
        with self.assertRaises(ValueError):kaydet(review)
    def test_word_adapter_completed_files_and_cancel(self):
        path=self.source()
        @contextmanager
        def word():yield object(),{}
        row=dict(dosya=str(path),blok='1',zaman='00:00:01,000 --> 00:00:03,000',kategori='WORD YAZIM',ifade='merhba',oneriler='merhaba',altyazi='merhba dünya.')
        with patch('WordBaglanti.word_session',word),patch('WordDenetim.inspect_file',return_value=(1,[row])) as inspect,patch('WordDenetim.save_report',return_value=self.root/'report.csv'),patch('WordDenetim.save_timing_report'):
            result=Adapter.inspect_word_files([path],self.cancel,lambda text:None,True)
            self.assertEqual(len(result['reviews']),1);self.assertTrue(inspect.call_args.kwargs['detailed_grammar'])
            self.cancel.set();result=Adapter.inspect_word_files([path],self.cancel,lambda text:None);self.assertEqual(result['reviews'],[])
    def test_mkv_guard_and_engine_call(self):
        import MKVIslem
        path=self.root/'video.mkv';path.write_bytes(b'video')
        data={'tracks':[{'id':0,'type':'video','codec':'AVC'},{'id':1,'type':'subtitles','properties':{'language':'tur','default_track':False}},{'id':2,'type':'subtitles','properties':{'language':'fra'}}]}
        with patch('Kurtarma.scan',return_value=[]),patch.object(MKVIslem,'find_mkvmerge',return_value='mkvmerge'),patch.object(MKVIslem,'inspect',return_value=data):
            jobs=Adapter.mkv_scan(self.root,self.cancel,lambda text:None);self.assertEqual(jobs[0]['state'],'Hazır')
            self.assertEqual(len(jobs[0]['kept']),1);self.assertEqual(len(jobs[0]['removed']),1)
            with patch.object(MKVIslem,'process',return_value=path) as process:
                result=Adapter.mkv_clean(jobs,self.cancel,lambda text:None);self.assertEqual(result[0][1],'Tamamlandı');self.assertEqual(process.call_args.args[2],data)
        with patch('Kurtarma.scan',return_value=[{}]):
            with self.assertRaises(ValueError):Adapter.mkv_scan(self.root,self.cancel,lambda text:None)
    def test_mkv_language_aliases_keep_verification_strict(self):
        import MKVIslem as engine
        Adapter.install_mkv_rules()
        source=dict(type='subtitles',id=1,codec='SubRip',properties=dict(language='tur'))
        output=dict(type='subtitles',id=1,codec='SubRip',properties=dict(language='tur',language_ietf='tr',default_track=True))
        video=dict(type='video',codec='AVC');path=self.root/'out.mkv';path.write_bytes(b'video')
        result=dict(container=dict(type='Matroska'),tracks=[video,output])
        with patch.object(engine,'inspect',return_value=result):
            engine.verify('mkvmerge',dict(tracks=[video,source]),path,[source],1)
            result['tracks'][1]=dict(output,properties=dict(language='eng',language_ietf='en',default_track=True))
            with self.assertRaises(RuntimeError):engine.verify('mkvmerge',dict(tracks=[video,source]),path,[source],1)
    def test_backup_restore_no_overwrite(self):
        import KurtarmaGuvenli as recovery
        backup=self.root/'.video.mkv.012345abcdef.backup';backup.write_bytes(b'video')
        with patch.object(recovery,'find_mkvmerge',return_value='mkvmerge'),patch.object(recovery,'inspect_mkv',return_value=('YAPI_OKUNDU',(1,1,1),'ok')),patch.object(recovery.os,'link',simulated_exclusive_publish):
            plan=recovery.preview(backup);target=recovery.restore(plan);self.assertEqual(target.read_bytes(),backup.read_bytes());self.assertTrue(backup.exists())
            with self.assertRaises(FileExistsError):recovery.restore(plan)

class IntegratedUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([]);UI.configure_app(cls.app)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.errors=[]
        self.patches=[patch.object(UI,'PROFILE_FILE',self.root/'profiles.json'),patch.object(UI,'BASE',self.root),patch.object(Modules,'BASE',self.root),patch.object(Settings,'SETTINGS_FILE',self.root/'preferences.json'),patch.object(UI.W.QMessageBox,'warning',side_effect=lambda owner,title,text:self.errors.append((title,text)))]
        for p in self.patches:p.start()
        self.window=UI.MainWindow();self.window.show();self.app.processEvents()
    def tearDown(self):
        self.drain();self.window.review.reviews=[];self.window.review.autosave.stop();self.window.studio.history=[];self.window.close();self.window.deleteLater();self.app.processEvents()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
        self.assertEqual(self.errors,[])
    def drain(self):
        deadline=time.monotonic()+8
        while self.window._task is not None and time.monotonic()<deadline:self.app.processEvents();time.sleep(.002)
        self.app.processEvents();self.assertIsNone(self.window._task)
    def test_distinct_archive_folder_only_and_naming_only(self):
        self.assertIsNot(self.window.pages['Arşiv Düzenleyici'],self.window.pages['İsimlendirme'])
        source=self.root/'Show.S01E01.Pilot.1080p.mkv';source.write_bytes(b'video')
        naming=self.window.naming;naming.add_paths([source]);self.assertEqual(naming.rows[0]['target'].parent,source.parent)
        sub=source.with_name(source.stem+'.tr.srt');sub.write_bytes(b'subtitle')
        archive=self.window.archive;archive.add_paths([source]);archive.folder.setCurrentText('Standart Sezon Düzeni');archive.subtitles.setChecked(True);archive.refresh()
        target=archive.rows[0]['target'];self.assertEqual(target.name,source.name);self.assertEqual(target.parent,self.root/'Show'/'Season 01')
        with patch.object(self.window,'show_plan',return_value=True):archive.apply();_isolation.drain(self.window)
        self.assertTrue(target.is_file());self.assertFalse(source.exists());self.assertEqual(target.read_bytes(),b'video')
        self.assertTrue((target.parent/sub.name).is_file())
    def test_archive_can_move_original_file_into_only_season_folder(self):
        source=self.root/'Show.S01E01.Pilot.1080p.mkv';source.write_bytes(b'original video')
        archive=self.window.archive;archive.add_paths([source]);row=archive.rows[0]
        row['data'].update(start_year='2021',end_year='2024',season_first='2026',season_last='2026')
        archive.folder.setCurrentText('Dizi ve sezon');archive.series_folder.setChecked(False);archive.season_folder.setChecked(True)
        target=row['target'];self.assertEqual(target.parent,self.root/'Show S01 (2026)');self.assertEqual(target.name,source.name)
        archive.profiles.setCurrentText('Season only');archive.save_profile()
        saved=self.window.naming.profiles['Season only'];self.assertFalse(saved['include_series_folder']);self.assertTrue(saved['include_season_folder'])
        archive.folder.setCurrentText('Yalnız dizi');archive.load_profile();self.assertFalse(archive.series_folder.isChecked());self.assertTrue(archive.season_folder.isChecked())
        self.assertEqual(source.read_bytes(),b'original video')
        with patch.object(self.window,'show_plan',return_value=True):archive.apply();_isolation.drain(self.window)
        self.assertFalse(source.exists());self.assertEqual(target.read_bytes(),b'original video')
    def test_archive_layer_choices_apply_to_imported_files(self):
        from Profiller import metadata
        stage=self.root/'stage';stage.mkdir();source=stage/'Show.S01E01.mkv';source.write_bytes(b'video')
        data=metadata(source,'Dizi');data.update(start_year='2021',end_year='2024',season_first='2026',season_last='2026')
        archive=self.window.archive;archive.destination_root=self.root;archive.folder.setCurrentText('Dizi ve sezon');archive.series_folder.setChecked(False)
        archive.add_imported([source],{str(source):dict(data=data,single=False)}, {}, [])
        self.assertEqual(archive.rows[0]['target'].parent,self.root/'Show S01 (2026)')
    def test_global_worker_chaining_and_stop(self):
        results=[]
        def first_done(value):
            results.append(value);self.window.run_task(lambda cancel,progress:'second',results.append)
        self.window.run_task(lambda cancel,progress:'first',first_done);self.drain();self.assertEqual(results,['first','second']);self.assertTrue(self.window.stack.isEnabled())
        def cancellable(cancel,progress):
            cancel.wait(2);return cancel.is_set()
        self.window.run_task(cancellable,results.append);self.window.stop_task();self.drain();self.assertIs(results[-1],True)
    def test_drop_routes_to_correct_modern_menu(self):
        video=self.root/'Show.S01E01.mkv';video.write_bytes(b'video')
        sub=self.root/'example.srt';sub.write_text('1\n00:00:01,000 --> 00:00:02,000\nMerhaba.\n',encoding='utf8')
        self.window.navigate('Arşiv Düzenleyici')
        with patch('IceriAktarmaEkrani.enrich',return_value={}):
            self.window.handle_dropped_paths([video]);self.drain()
        self.assertEqual(len(self.window.archive.rows),1);self.assertEqual(len(self.window.naming.rows),0)
        self.window.navigate('Altyazı Stüdyosu');self.window.studio_tabs.setCurrentWidget(self.window.studio)
        self.window.handle_dropped_paths([sub]);self.drain()
        self.assertEqual(self.window.studio.inputs,[sub]);self.assertEqual(self.window.studio.path,sub)

    def test_analyze_starts_immediately_with_visible_commands(self):
        page=self.window.naming;source=self.root/'Show.S01E01.720p.mkv';source.write_bytes(b'video');page.add_paths([source])
        self.window.navigate('İsimlendirme');self.app.processEvents()
        for control in page.command_buttons.values():self.assertTrue(control.isVisible());self.assertIsNone(control.menu())
        with patch.object(UI.W.QDialog,'exec',side_effect=AssertionError('Unexpected intermediate dialog')),patch('KolayAdlandirici.analyze',return_value=('PSA','Show.S01E01.Pilot.720p.8bit.x265-PSA.mkv')) as analyze:
            page.command_buttons['Analiz et'].click();self.drain();analyze.assert_called_once_with(source,read_media=True,rip_source=None)
        self.assertEqual(page.rows[0]['data']['episode_title'],'Pilot');self.assertTrue(source.is_file())
    def test_ambiguous_show_keeps_titles_and_reads_technical_fields(self):
        from KolayAdlandirici import EpisodeLookupError
        page=self.window.naming
        paths=[]
        for number in (1,2):
            path=self.root/f'The.Diplomat.S04E{number:02}.720p.mkv';path.write_bytes(b'video');paths.append(path)
        page.add_paths(paths)
        for row in page.rows:row['data']['episode_title']='Korunan ad'
        with patch('KolayAdlandirici.analyze',side_effect=EpisodeLookupError('Aynı adlı birden fazla dizi bulundu.')),patch('VideoBilgisi.technical_fields',return_value=['1080p','10bit','WEBRip','6CH','x265','HEVC']),patch.object(UI.W.QMessageBox,'exec',return_value=0) as notice:
            page.command_buttons['Analiz et'].click();self.drain()
        self.assertEqual(notice.call_count,1)
        for row in page.rows:
            self.assertEqual(row['data']['episode_title'],'Korunan ad')
            self.assertEqual(row['data']['resolution'],'1080p')
            self.assertNotIn('override_filename',row)
        self.assertTrue(all(path.read_bytes()==b'video' for path in paths))

    def test_overview_removed_and_startup_is_naming(self):
        self.assertNotIn('Genel Bakış',self.window.nav)
        self.assertNotIn('Genel Bakış',self.window.pages)
        self.assertEqual(self.window.current_menu,'İsimlendirme')

    def test_saved_archive_root_auto_scans_once_per_session(self):
        self.window.preferences['archive_root']=str(self.root)
        with patch.object(self.window.archive,'start_analysis') as start:
            self.window.navigate('Arşiv Düzenleyici');self.app.processEvents()
            self.window.navigate('İsimlendirme');self.app.processEvents()
            self.window.navigate('Arşiv Düzenleyici');self.app.processEvents()
        start.assert_called_once_with(str(self.root))

    def test_same_year_candidates_choose_once_for_all_episodes(self):
        from KolayAdlandirici import EpisodeLookupError
        page=self.window.naming
        for number in (1,2):
            source=self.root/f'The.Diplomat.S04E{number:02}.720p.mkv';source.write_bytes(b'video');page.add_paths([source])
        for row in page.rows:row['data']['year']='2023'
        choices=[dict(id=49116,name='The Diplomat',premiered='2023-02-28',network={'name':'Alibi'}),dict(id=60213,name='The Diplomat',premiered='2023-04-20',webChannel={'name':'Netflix'})]
        def analyze(path,**kwargs):
            if not kwargs.get('show_id'):raise EpisodeLookupError('Aynı adlı diziler',choices)
            self.assertEqual(kwargs['show_id'],60213)
            return 'PSA',path.stem.replace('.720p','.Correct.1080p')+'.mkv'
        with patch('KolayAdlandirici.analyze',side_effect=analyze),patch('VideoBilgisi.technical_fields',return_value=['720p','10bit','HEVC']),patch.object(Modules,'choose_series_match',return_value=choices[1]) as choose,patch.object(UI.W.QMessageBox,'exec',side_effect=AssertionError('Unexpected warning')):
            page.command_buttons['Analiz et'].click();self.drain()
        choose.assert_called_once()
        self.assertEqual(page.extras['series_matches'][Modules.series_key(page.rows[0]['data'])]['id'],60213)
        self.assertIn('series_matches',page.current())
        self.assertTrue(all('Correct' in row['data']['episode_title'] for row in page.rows))

    def test_same_year_lookup_exposes_candidates_and_selected_id_skips_search(self):
        import io,json
        from KolayAdlandirici import episode_title,EpisodeLookupError
        choices=[{'show':dict(id=49116,name='The Diplomat',premiered='2023-02-28')},{'show':dict(id=60213,name='The Diplomat',premiered='2023-04-20')}]
        def fetch(request,timeout):
            return io.BytesIO(json.dumps(choices if '/search/' in request.full_url else {'name':'Windsor'}).encode())
        with patch('urllib.request.urlopen',side_effect=fetch) as remote:
            with self.assertRaises(EpisodeLookupError) as caught:episode_title('The Diplomat',4,1,year='2023')
            self.assertEqual(len(caught.exception.candidates),2)
            self.assertEqual(episode_title('The Diplomat',4,1,year='2023',show_id=60213),'Windsor')
            self.assertIn('/shows/60213/',remote.call_args.args[0].full_url)
        with patch.object(UI.W.QDialog,'exec',return_value=UI.W.QDialog.DialogCode.Rejected):
            self.assertIsNone(Modules.choose_series_match(self.window.naming,[item['show'] for item in choices]))

    def test_analysis_uses_edited_year_and_prefers_series_start(self):
        page=self.window.naming;source=self.root/'The.Diplomat.S04E01.720p.mkv';source.write_bytes(b'video');page.add_paths([source])
        for year,start,expected in [('2023','','2023'),('2025','2023','2023')]:
            page.rows[0]['data'].update(year=year,start_year=start)
            with patch('KolayAdlandirici.analyze',return_value=('PSA','The.Diplomat.S04E01.Pilot.720p.mkv')) as analyze:
                page.command_buttons['Analiz et'].click();self.drain()
                analyze.assert_called_once_with(source,read_media=True,rip_source=None,show_year=expected,show_name='The Diplomat')

    def test_explicit_year_selects_correct_show_and_never_ignores_year(self):
        import io,json
        from KolayAdlandirici import episode_title,EpisodeLookupError
        urls=[]
        def fetch(request,timeout):
            url=request.full_url;urls.append(url)
            data=[{'show':{'id':1,'name':'The Diplomat','premiered':'2023-04-20'}},{'show':{'id':2,'name':'The Diplomat','premiered':'2024-01-01'}}] if '/search/' in url else {'name':'Correct episode'}
            return io.BytesIO(json.dumps(data).encode())
        with patch('urllib.request.urlopen',side_effect=fetch):
            self.assertEqual(episode_title('The Diplomat',4,1,year='2023'),'Correct episode')
            self.assertIn('/shows/1/episodebynumber',urls[-1])
            with self.assertRaises(EpisodeLookupError):episode_title('The Diplomat',4,1,year='2025')
        self.assertEqual(sum('/episodebynumber' in url for url in urls),1)

    def test_analysis_uses_saved_optional_preferences(self):
        page=self.window.naming;source=self.root/'Show.S01E01.720p.mkv';source.write_bytes(b'video');page.add_paths([source]);page.extras.update(analysis_exact=True,analysis_source='WEB-DL')
        filename='Show.S01E01.Pilot.720p.8bit.WEB-DL.x265-PSA.mkv'
        with patch.object(UI.W.QDialog,'exec',side_effect=AssertionError('Unexpected intermediate dialog')),patch('KolayAdlandirici.analyze',return_value=('PSA',filename)) as analyze:
            page.command_buttons['Analiz et'].click();self.drain();analyze.assert_called_once_with(source,read_media=True,rip_source='WEB-DL')
        self.assertEqual(page.rows[0]['target'].name,filename)
    def test_review_native_decision_and_progress(self):
        from OnarmaOnizleme import Review,Proposal
        from IncelemeOturumu import load_session
        path=self.root/'example.srt';path.write_text('1\n00:00:01,000 --> 00:00:03,000\nbu merhba dünya.\n',encoding='utf8')
        review=Review.load(path);review.proposals.append(Proposal(0,'WORD YAZIM','merhba',['merhaba'],3,9))
        page=self.window.review;self.window.open_review();page.replace([review]);self.assertGreaterEqual(len(page.entries),1)
        index=next(i for i,(ri,pi) in enumerate(page.entries) if review.proposals[pi].phrase=='merhba');page.grid.setCurrentCell(index,1);page.select(index)
        page.decide('Kabul');self.assertIn('merhaba',review.cue_text(0));self.assertTrue(page.session.is_file())
        loaded=load_session(page.session);self.assertIn('merhaba',loaded.reviews[0].cue_text(0));self.assertFalse(hasattr(self.window,'open_legacy'))
    def test_mkv_controls_run_existing_engine(self):
        path=self.root/'video.mkv';path.write_bytes(b'video')
        job=dict(path=path,state='Hazır',data={'tracks':[]},kept=[],removed=[{}],default_id=None)
        with patch.object(Modules,'mkv_scan',return_value=[job]) as scan:
            self.window.mkv.scan_path(self.root);self.drain();scan.assert_called_once();self.assertEqual(self.window.mkv.grid.rowCount(),1)
        with patch.object(self.window,'show_plan',return_value=True),patch.object(self.window,'confirm',return_value=True),patch.object(UI.W.QMessageBox,'exec',return_value=UI.W.QMessageBox.StandardButton.Yes),patch.object(Modules,'mkv_clean',return_value=[(str(path),'Tamamlandı')]) as clean:
            self.window.mkv.clean();clean.assert_not_called();self.assertIsNotNone(self.window.mkv.confirmation.pending)
            self.window.mkv.confirmation.commit();self.drain();clean.assert_called_once();self.assertEqual(self.window.mkv.jobs[0]['state'],'Tamamlandı')
    def test_recovery_native_preview_restore(self):
        import KurtarmaGuvenli as recovery
        backup=self.root/'.video.mkv.012345abcdef.backup';backup.write_bytes(b'video')
        finding=dict(file=str(backup),kind='backup',size=5,status='candidate',mkv_durumu='YAPI_OKUNDU',video_izi=1,ses_izi=1,altyazi_izi=1,aciklama='ok')
        page=self.window.recovery;page.show_findings([finding]);page.grid.setCurrentCell(0,0)
        with patch.object(recovery,'find_mkvmerge',return_value='mkvmerge'),patch.object(recovery,'inspect_mkv',return_value=('YAPI_OKUNDU',(1,1,1),'ok')),patch.object(recovery.os,'link',simulated_exclusive_publish),patch.object(self.window,'confirm',return_value=True),patch.object(UI.W.QMessageBox,'information',return_value=None):
            page.restore();self.drain();self.assertTrue((self.root/'video.mkv').is_file());self.assertTrue(backup.is_file())

if __name__=='__main__':unittest.main(verbosity=2)
