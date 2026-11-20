
import importlib.util,sys,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
MODULE=Path(__file__).resolve().parents[1]/'uygulama/Yollar.py'
class UserDataPaths(unittest.TestCase):
    def test_installed_app_creates_per_user_data_and_preserves_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);program=base/'Program Files'/'MediAsist';program.mkdir(parents=True)
            (program/'unins000.exe').write_bytes(b'synthetic')
            local=base/'profile';legacy=local/'Programs/MediAsist/Ayarlar';legacy.mkdir(parents=True)
            (legacy/'profil.json').write_text('synthetic')
            with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(program/'MediAsist.exe')),patch.object(sys,'_MEIPASS',str(program/'_internal'),create=True),patch.dict(os.environ,{'LOCALAPPDATA':str(local),'MEDIASIST_DATA_DIR':''},clear=False):
                spec=importlib.util.spec_from_file_location('isolated_paths',MODULE);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
                self.assertEqual(m.ANA_KLASOR,local/'MediAsist')
                self.assertEqual((m.ANA_KLASOR/'Ayarlar/profil.json').read_text(),'synthetic')
                self.assertTrue(m.OTURUM_KLASORU.is_dir());self.assertTrue(m.RAPOR_KLASORU.is_dir())
                (m.ANA_KLASOR/'Ayarlar/profil.json').write_text('current')
                m.data_directory()
                self.assertEqual((m.ANA_KLASOR/'Ayarlar/profil.json').read_text(),'current')
                self.assertEqual((legacy/'profil.json').read_text(),'synthetic')
                self.assertFalse((program/'Ayarlar').exists())
