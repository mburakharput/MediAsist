import sys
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

if __name__=='__main__': unittest.main(verbosity=2)
