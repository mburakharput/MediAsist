import sys
import errno
import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / 'uygulama'
tempfile.tempdir = str(Path(__file__).resolve().parent)
sys.path.insert(0, str(APP))
from Profiller import *

class ProfilesTest(unittest.TestCase):
    def test_series_special_and_years(self):
        p = Path('Example.S00E01.Special.1080p.10bit.WEBRip.x265-PSA.mkv')
        d = metadata(p, 'Dizi')
        d.update(start_year='2019', end_year='2024', season_first='2020', season_last='2021')
        t = target_for(p, d, DEFAULTS['Dizi'], 'Dizi')
        self.assertEqual(t.parts[-3:-1], ('Example (2019–2024)', 'Example S00 (2020–2021)'))
        self.assertIn('S00E01', t.name)
        d['season_first'] = ''
        with self.assertRaises(ValueError): target_for(p, d, DEFAULTS['Dizi'], 'Dizi')

    def test_movie_order_omission(self):
        p = Path('Example.Movie.2024.1080p.10bit.x265.mkv')
        d = metadata(p, 'Film')
        profile = dict(fields=['year', 'title'], separator=' - ', folder='Klasörleme yok')
        self.assertEqual(target_for(p, d, profile, 'Film').name, '2024 - Example Movie.mkv')

    def test_invalid_components(self):
        for name in ['../x', 'CON', 'AUX.txt', 'thing.', 'x:y', '..', '']:
            with self.assertRaises(ValueError): component(name)
        with self.assertRaises(ValueError): metadata(Path('Show.S01E01E03.mkv'), 'Dizi')

    def test_multi_episode_and_separate_codes(self):
        for name in ['Show.S00E01-E03.1080p.mkv', 'Show.S00E01E02E03.1080p.mkv']:
            p=Path(name); d=metadata(p,'Dizi')
            profile=dict(fields=['title','season_code','episode_code'], separator=' - ',folder='Klasörleme yok')
            self.assertEqual(target_for(p,d,profile,'Dizi').name,'Show - S00 - E01-E03.mkv')
        with self.assertRaises(ValueError):
            target_for(p,d,dict(profile,fields=['episode','season_code']),'Dizi')

    def test_folder_templates(self):
        p=Path('Show.S00E01.mkv'); d=metadata(p,'Dizi')
        profile=dict(fields=['title','episode'],separator=' - ',folder='Standart Sezon Düzeni')
        self.assertEqual(target_for(p,d,profile,'Dizi').parts,('Show','Season 00','Show - S00E01.mkv'))
        profile.update(folder='Özel şablon',root_template='{title}',season_template='{season}',special_template='Özel Bölümler')
        self.assertEqual(target_for(p,d,profile,'Dizi').parent.parts,('Show','Özel Bölümler'))
        for template in ['../{title}', '{title.__class__}', '{title!r}', '{missing}', 'C:\\{title}']:
            with self.assertRaises(ValueError): target_for(p,d,dict(profile,root_template=template),'Dizi')

    def test_folder_layers_can_be_selected_independently(self):
        p=Path('Show.S01E01.mkv');d=metadata(p,'Dizi')
        d.update(start_year='2021',end_year='2024',season_first='2026',season_last='2026')
        profile=dict(fields=['title','episode'],separator='.',folder='Dizi ve sezon',include_series_folder=False,include_season_folder=True)
        target=target_for(Path('Archive')/p.name,d,profile,'Dizi')
        self.assertEqual(target.parent,Path('Archive')/'Show S01 (2026)')
        self.assertEqual(target.name,p.name)
        profile.update(include_series_folder=True,include_season_folder=False)
        self.assertEqual(target_for(Path('Archive')/p.name,d,profile,'Dizi').parent,Path('Archive')/'Show (2021–2024)')
        special=Path('Show.S00E01.mkv');special_data=metadata(special,'Dizi')
        profile=dict(fields=['title','episode'],separator='.',folder='Standart Sezon Düzeni',special_template='Special Episodes',include_series_folder=True,include_season_folder=False)
        self.assertEqual(target_for(Path('Archive')/special.name,special_data,profile,'Dizi').parent,Path('Archive')/'Show')

    def test_technical_fields_and_year(self):
        p=Path('Film.2024.1080p.10bit.HDR10.AAC.5.1.x265.mkv'); d=metadata(p,'Film')
        self.assertEqual(d['audio'],'AAC'); self.assertEqual(d['channels'],'5.1')
        profile=dict(fields=['title','year','audio','channels','hdr'],separator=' - ',folder='Klasörleme yok',year_parentheses=True)
        self.assertEqual(target_for(p,d,profile,'Film').name,'Film - (2024) - AAC - 5.1 - HDR10.mkv')

    def test_collision_no_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); a=base/'a.mkv'; b=base/'b.mkv'; c=base/'c.mkv'
            a.write_bytes(b'A'); b.write_bytes(b'B')
            self.assertTrue(validate([(a,c),(b,c)]))
            with self.assertRaises(ValueError): execute([(a,b)], base/'logs')
            self.assertEqual(a.read_bytes(), b'A'); self.assertEqual(b.read_bytes(), b'B')
            folder=base/'blocked'; folder.write_bytes(b'x')
            self.assertTrue(validate([(a,folder/'file.mkv')]))

    def test_move_and_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); a=base/'a.mkv'; a.write_bytes(b'original')
            b=base/'nested'/'b.mkv'
            journal=execute([(a,b)], base/'logs')
            self.assertEqual(b.read_bytes(),b'original'); self.assertFalse(a.exists())
            self.assertEqual([json.loads(s)['state'] for s in journal.read_text(encoding='utf8').splitlines()], ['planned','done'])

    def test_cross_volume_move_copies_verifies_and_removes_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); source=base/'source'/'a.mkv'; target=base/'archive'/'a.mkv'
            source.parent.mkdir(); source.write_bytes(b'large media payload')
            original=Path.rename
            def cross_volume(self,destination):
                if self==source and Path(destination)==target:raise OSError(errno.EXDEV,'different volume')
                return original(self,destination)
            with patch.object(Path,'rename',cross_volume):
                journal=execute([(source,target)],base/'logs')
            self.assertFalse(source.exists());self.assertEqual(target.read_bytes(),b'large media payload')
            self.assertEqual([json.loads(line)['state'] for line in journal.read_text(encoding='utf8').splitlines()],['planned','done'])
            self.assertEqual(list(target.parent.iterdir()),[target])

    def test_cross_volume_move_rolls_back_if_later_job_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); first=base/'source'/'a.mkv'; moved=base/'archive'/'a.mkv'
            second=base/'source'/'b.mkv'; blocked=base/'archive'/'b.mkv'
            first.parent.mkdir();first.write_bytes(b'A');second.write_bytes(b'B')
            original=Path.rename
            def fail_operations(self,destination):
                destination=Path(destination)
                if (self==first and destination==moved) or (self==moved and destination==first):
                    raise OSError(errno.EXDEV,'different volume')
                if self==second and destination==blocked:raise OSError('simulated failure')
                return original(self,destination)
            with patch.object(Path,'rename',fail_operations):
                with self.assertRaisesRegex(OSError,'simulated failure'):
                    execute([(first,moved),(second,blocked)],base/'logs')
            self.assertEqual(first.read_bytes(),b'A');self.assertEqual(second.read_bytes(),b'B')
            self.assertFalse(moved.exists());self.assertFalse(blocked.exists())
            self.assertEqual(list(moved.parent.iterdir()),[])

    def test_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); a=base/'a'; b=base/'b'; c=base/'c'; d=base/'d'
            a.write_bytes(b'A'); b.write_bytes(b'B')
            original=Path.rename
            def fail_second(self, target):
                if self == b: raise OSError('simulated failure')
                return original(self,target)
            with patch.object(Path, 'rename', fail_second):
                with self.assertRaises(OSError): execute([(a,c),(b,d)],base/'logs')
            self.assertEqual(a.read_bytes(),b'A'); self.assertEqual(b.read_bytes(),b'B')
            self.assertFalse(c.exists())

    def test_profile_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'settings'/'profiles.json'; save_profiles(p,DEFAULTS)
            self.assertEqual(json.loads(p.read_text(encoding='utf8')),DEFAULTS)

    def test_companions_preserve_tags(self):
        from EsAltyazi import companion_jobs
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); video=base/'Show.S01E01.mkv'; video.write_bytes(b'video')
            for name in ['Show.S01E01.tr.forced.srt', 'Show.S01E01.en.srt','Show.S01E02.tr.srt']:
                (base/name).write_text('subtitle',encoding='utf8')
            target=base/'archive'/'New.S01E01.mkv'
            subs=companion_jobs([(video,target)])
            self.assertEqual(len(subs),2)
            self.assertEqual({t.name for s,t in subs},{'New.S01E01.tr.forced.srt','New.S01E01.en.srt'})
            execute([(video,target)]+subs,base/'logs')
            self.assertTrue((base/'archive'/'New.S01E01.tr.forced.srt').is_file())
            self.assertTrue((base/'Show.S01E02.tr.srt').is_file())

    def test_archive_audit_reports_missing_orphan_and_matched_subtitles(self):
        from AltyaziEsleme import audit_archive
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);matched=base/'Show.S01E01.Pilot.mkv';missing=base/'Show.S01E02.Next.mkv'
            matched.write_bytes(b'video');missing.write_bytes(b'video')
            (base/'Show.S01E01.Pilot.tr.srt').write_text('subtitle',encoding='utf8')
            (base/'Stray.tr.srt').write_text('subtitle',encoding='utf8')
            result=audit_archive(base)
            self.assertEqual(result['video_count'],2);self.assertEqual(result['subtitle_count'],2)
            self.assertEqual({row['category'] for row in result['findings']},{'Altyazı eksik','Eşleşmeyen altyazı'})
            self.assertEqual({row['path'].name for row in result['findings']},{missing.name,'Stray.tr.srt'})
            self.assertEqual(matched.read_bytes(),b'video')

    def test_archive_analysis_finds_missing_aired_episode_and_uses_cache(self):
        from ArsivAnalizi import analyze_archive
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);cache=base/'settings'/'cache.json'
            for name in ['Example.Show.S01E01.Pilot.1080p.mkv','Example.Show.S01E03.Final.1080p.mkv']:
                (base/name).write_bytes(b'video')
            show=dict(match_status='Eşleşti',show_id=1,imdb_id='tt1234567',matched_title='Example Show',
                      country='United States',genres=['Drama'],tvmaze_rating=8.0,
                      episodes=[dict(season=1,number=number,airdate=f'2020-01-0{number}') for number in (1,2,3)]+
                               [dict(season=1,number=4,airdate='2999-01-01')])
            with patch('ArsivAnalizi._tvmaze_record',return_value=show) as tvmaze, \
                 patch('ArsivAnalizi._omdb_record',return_value=dict(imdb_status='Hazır',imdb_rating='8.4',imdb_votes='10,000')) as omdb:
                first=analyze_archive(base,cache_path=cache,omdb_key='test-key')
                second=analyze_archive(base,cache_path=cache,omdb_key='test-key')
            self.assertEqual(tvmaze.call_count,1);self.assertEqual(omdb.call_count,1)
            self.assertEqual(first['rows'][0]['missing_text'],'S01E02')
            self.assertEqual(first['rows'][0]['imdb_rating'],'8.4')
            self.assertEqual(second['rows'][0]['missing_text'],'S01E02')

    def test_archive_analysis_requires_and_remembers_ambiguous_show_choice(self):
        import ArsivAnalizi as analysis
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);cache=base/'settings'/'cache.json'
            (base/'Same.Show.S01E01.Pilot.mkv').write_bytes(b'video')
            candidates=[dict(id=11,name='Same Show',premiered='2010-01-01'),dict(id=22,name='Same Show',premiered='2020-01-01')]
            with patch('ArsivAnalizi._request_json',return_value=[dict(show=item) for item in candidates]):
                unresolved=analysis._tvmaze_record('Same Show','')
            self.assertEqual(unresolved['match_status'],'Eşleşme gerekli')
            self.assertEqual([item['id'] for item in unresolved['candidates']],[11,22])
            key='Dizi|sameshow|';analysis.select_show(cache,key,22)
            chosen=dict(id=22,name='Same Show',premiered='2020-01-01',externals={'imdb':'tt1234567'},
                        network={'country':{'name':'United States'}},rating={'average':8.2})
            with patch('ArsivAnalizi._request_json',side_effect=[chosen,[dict(season=1,number=1,airdate='2020-01-01')]]) as request:
                result=analysis.analyze_archive(base,cache_path=cache)
            self.assertIn('/shows/22',request.call_args_list[0].args[0])
            self.assertIn('/shows/22/episodes?',request.call_args_list[1].args[0])
            self.assertEqual(result['rows'][0]['country'],'United States')
            self.assertEqual(result['rows'][0]['completeness'],'1/1 bölüm')

if __name__=='__main__': unittest.main(verbosity=2)
