"""User-reported naming and archive regressions, without network access."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / '_runtime'), str(ROOT / 'uygulama')]
import _isolation
import ModernArayuz as UI
import ModernModuller as Modules
import UygulamaAyarlari as Settings
from Profiller import metadata, target_for, DEFAULTS, SINGLE_FOLDER, release_group
from KolayAdlandirici import series_years


class NamingRegressions(unittest.TestCase):
    def test_frozen_resources_and_user_state_are_separate(self):
        import runpy
        executable=ROOT/'test-portable'/'MediAsist.exe'
        resources=executable.parent/'_internal'
        with patch.dict(os.environ,{'MEDIASIST_DATA_DIR':''}),patch.object(sys,'frozen',True,create=True), patch.object(sys,'_MEIPASS',str(resources),create=True), patch.object(sys,'executable',str(executable)):
            paths=runpy.run_path(str(ROOT/'uygulama'/'Yollar.py'))
        self.assertEqual(paths['ANA_KLASOR'],executable.parent.resolve())
        self.assertEqual(paths['KAYNAK_KLASORU'],resources)
        self.assertEqual(paths['RAPOR_KLASORU'],executable.parent.resolve()/'Raporlar')

    def test_episode_without_season_and_explicit_season(self):
        data = metadata(Path('Africa.2013.E01.Kalahari.720p.10bit.BluRay.x265-budgetbits.mkv'), 'Dizi')
        self.assertEqual((data['title'], data['year'], data['season'], data['number'], data['episode_title']),
                         ('Africa', '2013', '01', '01', 'Kalahari'))
        self.assertEqual(metadata(Path('Show.S00E02.720p.mkv'), 'Dizi')['season'], '00')
        self.assertEqual(metadata(Path('Show.S04E02.720p.mkv'), 'Dizi')['season'], '04')
        self.assertEqual(metadata(Path('Show.E01-E02.720p.mkv'), 'Dizi')['number_last'], '2')

    def test_codec_channels_and_publisher_roundtrip(self):
        for codec, pair in [('x265', 'x265.HEVC'), ('x264', 'x264.AVC')]:
            path = Path(f'Show.S01E01.Pilot.720p.10bit.WEBRip.2CH.{codec}.PSA.mkv')
            data = metadata(path, 'Dizi')
            profile = dict(DEFAULTS['Dizi'], folder='Klasörleme yok')
            target = target_for(path, data, profile, 'Dizi')
            self.assertTrue(target.name.endswith(f'.2CH.{pair}-PSA.mkv'), target)
            self.assertEqual(metadata(target, 'Dizi')['group'], 'PSA')
            dotted = target_for(path, data, dict(profile, group_separator='.'), 'Dizi')
            self.assertTrue(dotted.name.endswith('.PSA.mkv'))
        self.assertEqual(release_group(Path('Show.S01E01.720p.x265-[i_c].mkv')), '[i_c]')
        self.assertFalse(release_group(Path('Show.S01E01.720p.x265.HEVC.mkv')))

    def test_single_year_folder_needs_no_season_dates(self):
        path = Path('Africa.E01.Kalahari.720p.mkv')
        data = metadata(path, 'Dizi'); data['start_year'] = '2013'
        profile = dict(DEFAULTS['Dizi'], folder=SINGLE_FOLDER)
        target = target_for(path, data, profile, 'Dizi')
        self.assertEqual(target.parent, Path('Africa (2013)'))
        self.assertEqual(data['season_first'], '')

    def test_dates_do_not_invent_missing_or_ongoing_end(self):
        show = dict(id=1, premiered='2023-04-20', ended=None)
        seasons = [dict(number=1, premiereDate='2023-04-20', endDate='2023-04-20'),
                   dict(number=0, premiereDate=None, endDate=None)]
        with patch('KolayAdlandirici.fetch_tvmaze', side_effect=[show, seasons]):
            result = series_years(1)
        self.assertEqual(result['series']['start_year'], '2023')
        self.assertEqual(result['series']['end_year'], '')
        self.assertEqual(result['seasons'][1]['season_last'], '2023')
        self.assertEqual(result['seasons'][0]['season_first'], '')


class ArchiveRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = UI.W.QApplication.instance() or UI.W.QApplication([])

    def test_missing_media_tools_have_actionable_status(self):
        with patch('shutil.which', return_value=None), patch('pathlib.Path.is_file', return_value=False):
            rows={row[0]:row for row in Modules.installation_checks()}
        for name in ('ffprobe','mkvmerge','mkvpropedit'):
            self.assertEqual(rows[name][1],'Paket eksik')
            self.assertIn('yeniden açın',rows[name][3])
        self.assertNotEqual(rows['Microsoft Word / Türkçe sözlük'][1],'Hazır')

    def test_installation_page_is_accessible_without_starting_word(self):
        window=UI.MainWindow()
        try:
            with patch.object(UI.W.QDialog,'exec',side_effect=AssertionError('Unexpected dialog')),patch('win32com.client.Dispatch',side_effect=AssertionError('Word must not start')):
                window.install_button.click()
                self.assertEqual(window.current_menu,'Bileşenler')
                self.assertIs(window.stack.currentWidget(),window.aux_wrappers['Bileşenler'])
        finally:
            window.close();window.deleteLater();self.app.processEvents()

    def test_saved_archive_root_is_cleaned_and_preserved(self):
        root=str(ROOT/'library')
        cleaned=Settings.clean({'archive_root':root})
        self.assertEqual(cleaned['archive_root'],root)
        self.assertEqual(Settings.clean({'archive_root':None})['archive_root'],'')
        self.assertFalse(Settings.clean({})['mkv_log'])
        self.assertTrue(Settings.clean({'mkv_log':True})['mkv_log'])

    def test_sibling_target_cancel_collision_and_success_cleanup(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'tests') as directory:
            base = Path(directory).resolve(); source_folder = base / 'Africa.eski'
            source_folder.mkdir()
            source = source_folder / 'Africa.2013.E01.Kalahari.720p.mkv'
            source.write_bytes(b'video')
            window = UI.MainWindow(); page = window.archive
            try:
                page.add_paths([source], input_folders=[source_folder]); page.folder.setCurrentText(SINGLE_FOLDER)
                target = base / 'Africa (2013)' / source.name
                self.assertEqual(page.rows[0]['target'], target)
                with patch.object(window, 'show_plan', return_value=False): page.apply();_isolation.drain(window)
                self.assertEqual(len(page.rows), 1); self.assertTrue(source.is_file())
                target.parent.mkdir(); target.write_bytes(b'existing')
                with patch.object(UI.W.QMessageBox, 'warning'): page.apply();_isolation.drain(window)
                self.assertEqual(target.read_bytes(), b'existing'); self.assertEqual(len(page.rows), 1)
                target.unlink()
                with patch.object(window, 'show_plan', return_value=True), patch.object(Modules, 'BASE', base):
                    page.apply();_isolation.drain(window)
                self.assertEqual(page.rows, []); self.assertFalse(source.exists())
                self.assertEqual(target.read_bytes(), b'video'); self.assertTrue(source_folder.exists())
            finally:
                window.close(); window.deleteLater(); self.app.processEvents()


if __name__ == '__main__':
    unittest.main(verbosity=2)
