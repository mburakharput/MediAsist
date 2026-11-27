"""Naming regressions: season dates, unsafe title punctuation and shared controls."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys,copy,unittest,tempfile,threading
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
import _isolation
from Profiller import metadata,target_for,DEFAULTS,component
from KolayAdlandirici import season_dates,series_years
import ModernArayuz as UI
import ModernModuller as M

class DateTests(unittest.TestCase):
    def test_seasons_have_individual_years_and_specials(self):
        seasons=[dict(number=n,premiereDate=None,endDate=None) for n in (0,1,2,3)]
        episodes=[dict(season=1,airdate='2018-12-01'),dict(season=1,airdate='2019-01-01'),
                  dict(season=2,airdate='2021-01-01'),dict(season=2,airdate='2021-06-01'),
                  dict(season=3,airdate='2022-01-01'),dict(season=3,airdate=None)]
        dates=season_dates(seasons,episodes)
        self.assertEqual(dates[1],dict(season_first='2018',season_last='2019'))
        self.assertEqual(dates[2],dict(season_first='2021',season_last='2021'))
        self.assertEqual(dates[3],dict(season_first='2022',season_last=''))
        self.assertEqual(dates[0],dict(season_first='',season_last=''))
    def test_show_span_never_used_for_seasons(self):
        with patch('KolayAdlandirici.fetch_tvmaze',side_effect=[
            dict(premiered='2000-01-01',ended='2024-01-01'),
            [dict(number=2,premiereDate=None,endDate=None)],
            [dict(season=2,airdate='2002-01-01'),dict(season=2,airdate='2003-01-01')]]):
            dates=series_years(1)
        self.assertEqual(dates['series']['end_year'],'2024')
        self.assertEqual(dates['seasons'][2]['season_last'],'2003')
    def test_episode_service_failure_preserves_valid_dates(self):
        with patch('KolayAdlandirici.fetch_tvmaze',side_effect=[
            dict(premiered='2020-01-01',ended=None),
            [dict(number=1,premiereDate='2020-01-01',endDate=None)],OSError('offline')]):
            dates=series_years(1)
        self.assertEqual(dates['seasons'][1],dict(season_first='2020',season_last=''))

class TitleTests(unittest.TestCase):
    def test_metadata_is_cleaned_without_mutating_lookup_title(self):
        path=Path('Show.S01E01.mkv');data=metadata(path,'Dizi')
        data.update(title='Law / Order?',episode_title='Why? / Now:',start_year='2010',end_year='2020',season_first='2012',season_last='2013')
        before=copy.deepcopy(data)
        for folder in ('Klasörleme yok','Dizi ve sezon','Özel Arşiv Formatım'):
            target=target_for(path,data,dict(DEFAULTS['Dizi'],folder=folder),'Dizi')
            for part in target.parts:component(part)
            self.assertNotIn('?',str(target));self.assertIn('Law',str(target))
        self.assertEqual(data,before)
    def test_path_templates_remain_strict(self):
        data=metadata(Path('Show.S01E01.mkv'),'Dizi')
        with self.assertRaises(ValueError):
            target_for(Path('Show.mkv'),data,dict(DEFAULTS['Dizi'],folder='Özel şablon',root_template='../{title}',season_template=''),'Dizi')
        with self.assertRaises(ValueError):component('../unsafe')
        for title in ('CON','NUL','???'):
            data['title']=title
            if title=='???':
                with self.assertRaises(ValueError):target_for(Path('Show.mkv'),data,dict(DEFAULTS['Dizi'],folder='Klasörleme yok'),'Dizi')
            else:component(target_for(Path('Show.mkv'),data,dict(DEFAULTS['Dizi'],folder='Klasörleme yok'),'Dizi').name)

class ToolbarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.profile=patch.object(UI,'PROFILE_FILE',Path(self.temp.name)/'profiles.json');self.profile.start()
        self.window=UI.MainWindow()
    def tearDown(self):
        self.window.close();self.window.deleteLater();self.app.processEvents();self.profile.stop();self.temp.cleanup()
    def test_shared_toolbar_and_single_mkv_import(self):
        buttons=self.window.naming.command_buttons
        self.assertIn('Analiz ve yayıncı ayarları',buttons)
        self.assertNotIn('Eksik yayıncı / kaynak',buttons)
        mkv=self.window.pages['MKV Merkezi']
        texts=[b.text() for b in mkv.findChildren(UI.W.QPushButton)]
        self.assertIn('Dosya / klasör / ZIP / RAR ekle',texts)
        self.assertNotIn('Klasör seç ve tara',texts)
    def test_filling_is_selected_missing_only(self):
        page=self.window.naming
        page.rows=[dict(checked=True,data=dict(group='',source=''),override_filename='Show.S01E01.1080p.10bit.6CH.x265.HEVC.mkv'),
                   dict(checked=True,data=dict(group='KEEP',source='HDTV')),
                   dict(checked=False,data=dict(group='',source=''))]
        with patch.object(page,'refresh'):
            M.fill_missing_source(page,'PSA','WEB-DL')
        self.assertEqual(page.rows[0]['data'],dict(group='PSA',source='WEB-DL'))
        self.assertEqual(page.rows[1]['data'],dict(group='KEEP',source='HDTV'))
        self.assertEqual(page.rows[2]['data'],dict(group='',source=''))
        page.rows=[]

    def test_year_lookup_corrects_each_existing_season_without_changing_series_span(self):
        page=self.window.archive
        page.folder.setCurrentText('Dizi ve sezon')
        page.rows=[dict(checked=True,data=dict(title='Show',season=str(n),start_year='2000',end_year='2024',season_first='2000',season_last='2024')) for n in (1,2)]
        details=dict(show=dict(id=1,url='https://www.tvmaze.com/shows/1'),
                     series=dict(start_year='2000',end_year='2024'),
                     seasons={1:dict(season_first='2001',season_last='2002'),2:dict(season_first='2004',season_last='2004')})
        def synchronous(work,done):done(work(threading.Event(),lambda message:None))
        with patch.object(self.window,'run_task',side_effect=synchronous),patch.object(page,'refresh'),patch('KolayAdlandirici.search_series',return_value=[dict(id=1,premiered='2000-01-01')]),patch('KolayAdlandirici.series_years',return_value=details):
            M.find_archive_years(page)
        self.assertEqual(page.rows[0]['data']['season_last'],'2002')
        self.assertEqual(page.rows[1]['data']['season_first'],'2004')
        self.assertEqual(page.rows[1]['data']['end_year'],'2024')
        page.rows=[]
    def test_invalid_override_does_not_partially_change_rows(self):
        page=self.window.naming
        page.rows=[dict(checked=True,data=dict(group='',source='')),
                   dict(checked=True,data=dict(group='',source=''),override_filename='invalid.mkv')]
        before=copy.deepcopy(page.rows)
        with self.assertRaises(ValueError):M.fill_missing_source(page,'PSA','WEB-DL')
        self.assertEqual(page.rows,before)
        page.rows=[]
