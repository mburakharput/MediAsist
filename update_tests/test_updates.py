import importlib.util,unittest,hashlib,tempfile,io,copy
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
MODULE=ROOT/'uygulama/release_updater.py'
spec=importlib.util.spec_from_file_location('candidate_updater',MODULE);u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
class Updates(unittest.TestCase):
    def setUp(self):
        self.config={'version':'1.2.0','repository':'owner/releases','asset_prefix':'App','tag_prefix':'App-v','publisher_thumbprints':[]}
        self.body=b'MZ-test';self.release={'tag_name':'App-v1.3.0','assets':[{'name':'App-1.3.0-Setup-x64.exe','state':'uploaded','digest':'sha256:'+hashlib.sha256(self.body).hexdigest(),'size':len(self.body),'browser_download_url':'https://github.com/owner/releases/releases/download/App-v1.3.0/App-1.3.0-Setup-x64.exe'}]}
    def test_numeric_versions(self):self.assertGreater(u.version('1.10.0'),u.version('1.9.9'))
    def test_bad_versions(self):
        for value in ['1.2-beta','../1.2','1','1.2.3.4.5','']:
            with self.assertRaises(u.UpdateError):u.version(value)
    def test_selects_exact_architecture_and_version(self):self.assertEqual(u.candidate(self.config,self.release)['version'],'1.3.0')
    def test_other_app_ignored(self):
        self.release['tag_name']='Other-v9.0';self.assertIsNone(u.candidate(self.config,self.release))
    def test_draft_and_prerelease_ignored(self):
        for key in ['draft','prerelease']:
            release=copy.deepcopy(self.release);release[key]=True;self.assertIsNone(u.candidate(self.config,release))
    def test_no_downgrade(self):
        self.config['version']='2.0';self.assertIsNone(u.candidate(self.config,self.release))
    def test_missing_digest_rejected(self):
        del self.release['assets'][0]['digest']
        with self.assertRaises(u.UpdateError):u.candidate(self.config,self.release)
    def test_wrong_repository_rejected(self):
        self.release['assets'][0]['browser_download_url']=self.release['assets'][0]['browser_download_url'].replace('owner/releases','attacker/releases')
        with self.assertRaises(u.UpdateError):u.candidate(self.config,self.release)
    def test_redirect_restrictions(self):
        for url in ['http://github.com/a','https://github.com.evil.test/a','file:///tmp/a','https://user:secret@github.com/a','https://github.com:444/a']:
            with self.assertRaises(u.UpdateError):u.allowed_url(url)
    def test_truncated_download_cleans_up(self):
        item=u.candidate(self.config,self.release)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'unique';target.mkdir()
            with patch.object(u.tempfile,'mkdtemp',return_value=str(target)),patch.object(u,'open_url',return_value=io.BytesIO(b'bad')):
                with self.assertRaises(u.UpdateError):u.download(self.config,item)
            self.assertFalse(target.exists())
    def test_same_size_tampering_rejected(self):
        item=u.candidate(self.config,self.release)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'unique';target.mkdir()
            with patch.object(u.tempfile,'mkdtemp',return_value=str(target)),patch.object(u,'open_url',return_value=io.BytesIO(b'XX-test')):
                with self.assertRaises(u.UpdateError):u.download(self.config,item)
            self.assertFalse(target.exists())
    def test_unconfigured_publisher_fails_closed(self):
        with self.assertRaises(u.UpdateError):u.verify_publisher(Path('unused'),[])
    def test_valid_download_requires_publisher_check(self):
        item=u.candidate(self.config,self.release)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'unique';target.mkdir()
            with patch.object(u.tempfile,'mkdtemp',return_value=str(target)),patch.object(u,'open_url',return_value=io.BytesIO(self.body)),patch.object(u,'verify_publisher') as verify:
                result=u.download(self.config,item)
                verify.assert_called_once();self.assertEqual(result.read_bytes(),self.body)
    def test_highest_release_from_mixed_list(self):
        body=__import__('json').dumps([{'tag_name':'Other-v20.0','assets':[]},self.release]).encode()
        with patch.object(u,'open_url',return_value=io.BytesIO(body)):
            self.assertEqual(u.check(self.config)['version'],'1.3.0')
