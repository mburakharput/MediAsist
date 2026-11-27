import importlib.util,unittest,hashlib,tempfile,io,copy,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'packaging')]
import release_signing as sign
MODULE=ROOT/'uygulama/release_updater.py'
spec=importlib.util.spec_from_file_location('candidate_updater',MODULE);u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
class Updates(unittest.TestCase):
    def setUp(self):
        self.seed=bytes(range(32))
        self.config={'version':'1.2.0','repository':'owner/releases','asset_prefix':'App','tag_prefix':'App-v','signing_public_key':sign.public_key(self.seed).hex()}
        self.body=b'MZ-test';base='https://github.com/owner/releases/releases/download/App-v1.3.0/'
        self.manifest=self.record(sha256=hashlib.sha256(self.body).hexdigest())
        def asset(name,data):return {'name':name,'state':'uploaded','digest':'sha256:'+hashlib.sha256(data).hexdigest(),'size':len(data),'browser_download_url':base+name}
        self.release={'tag_name':'App-v1.3.0','assets':[asset('App-1.3.0-Setup-x64.exe',self.body),asset('App-1.3.0-manifest.json',self.manifest),asset('App-1.3.0-manifest.json.sig',b'x')]}
    def record(self,**changes):
        data={'schema':1,'app':'App','version':'1.3.0','tag':'App-v1.3.0','name':'App-1.3.0-Setup-x64.exe','size':len(self.body),'sha256':hashlib.sha256(self.body).hexdigest()};data.update(changes)
        return json.dumps(data,sort_keys=True).encode('ascii')
    def signed(self,manifest=None,seed=None):
        manifest=manifest or self.manifest;item=u.candidate(self.config,self.release)
        with patch.object(u,'_read_small',side_effect=[manifest.decode('ascii'),sign.sign(seed or self.seed,manifest).hex()]):return u.signed_item(self.config,item)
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
        with self.assertRaises(u.UpdateError):self.signed()
    def test_wrong_repository_rejected(self):
        self.release['assets'][0]['browser_download_url']=self.release['assets'][0]['browser_download_url'].replace('owner/releases','attacker/releases')
        with self.assertRaises(u.UpdateError):self.signed()
    def test_redirect_restrictions(self):
        for url in ['http://github.com/a','https://github.com.evil.test/a','file:///tmp/a','https://user:secret@github.com/a','https://github.com:444/a']:
            with self.assertRaises(u.UpdateError):u.allowed_url(url)
    def test_truncated_download_cleans_up(self):
        item=self.signed()
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'unique';target.mkdir()
            with patch.object(u.tempfile,'mkdtemp',return_value=str(target)),patch.object(u,'open_url',return_value=io.BytesIO(b'bad')):
                with self.assertRaises(u.UpdateError):u.download(self.config,item)
            self.assertFalse(target.exists())
    def test_same_size_tampering_rejected(self):
        item=self.signed()
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'unique';target.mkdir()
            with patch.object(u.tempfile,'mkdtemp',return_value=str(target)),patch.object(u,'open_url',return_value=io.BytesIO(b'XX-test')):
                with self.assertRaises(u.UpdateError):u.download(self.config,item)
            self.assertFalse(target.exists())
    def test_missing_signed_record_rejected(self):
        del self.release['assets'][2]
        with self.assertRaises(u.UpdateError):u.candidate(self.config,self.release)
    def test_signed_record_accepted(self):self.assertEqual(self.signed()['sha256'],hashlib.sha256(self.body).hexdigest())
    def test_wrong_signing_key_rejected(self):
        with self.assertRaises(u.UpdateError):self.signed(seed=bytes(reversed(range(32))))
    def test_modified_record_rejected(self):
        item=self.signed();item['manifest']=self.record(sha256='0'*64).decode('ascii')
        with self.assertRaises(u.UpdateError):u.authenticate(self.config,item)
    def test_validly_signed_record_must_match_release_metadata(self):
        with self.assertRaises(u.UpdateError):self.signed(manifest=self.record(sha256='0'*64))
    def test_signed_for_other_version_or_app_rejected(self):
        for change in ({'version':'1.4.0'},{'app':'Other'},{'name':'Evil-Setup-x64.exe'}):
            with self.subTest(change=change),self.assertRaises(u.UpdateError):self.signed(manifest=self.record(**change))
    def test_signed_manifest_selects_the_actual_setup_name(self):
        name='MediAsist-Custom-Installer.exe'
        asset=self.release['assets'][0];asset['name']=name
        asset['browser_download_url']=asset['browser_download_url'].rsplit('/',1)[0]+'/'+name
        item=self.signed(manifest=self.record(name=name))
        self.assertEqual(item['name'],name)
        self.assertEqual(item['url'],asset['browser_download_url'])
    def test_signed_manifest_rejects_path_like_or_duplicate_setup_names(self):
        for name in ('../outside.exe','folder\\setup.exe','not-an-exe.zip'):
            with self.subTest(name=name),self.assertRaises(u.UpdateError):
                self.signed(manifest=self.record(name=name))
        name='App-1.3.0-Setup-x64.exe';self.release['assets'].append(copy.deepcopy(self.release['assets'][0]))
        with self.assertRaises(u.UpdateError):self.signed()
    def test_malformed_signature_rejected(self):
        item=self.signed();item['signature']='zz'
        with self.assertRaises(u.UpdateError):u.authenticate(self.config,item)
    def test_unsigned_item_never_downloads(self):
        item=u.candidate(self.config,self.release)
        with patch.object(u,'open_url') as opened:
            with self.assertRaises(u.UpdateError):u.download(self.config,item)
        opened.assert_not_called()
    def test_valid_download_is_authenticated(self):
        item=self.signed()
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'unique';target.mkdir()
            with patch.object(u.tempfile,'mkdtemp',return_value=str(target)),patch.object(u,'open_url',return_value=io.BytesIO(self.body)):
                result=u.download(self.config,item);self.assertEqual(result.read_bytes(),self.body)
    def test_highest_release_from_mixed_list(self):
        body=__import__('json').dumps([{'tag_name':'Other-v20.0','assets':[]},self.release]).encode()
        with patch.object(u,'open_url',return_value=io.BytesIO(body)),patch.object(u,'_read_small',side_effect=[self.manifest.decode('ascii'),sign.sign(self.seed,self.manifest).hex()]):
            self.assertEqual(u.check(self.config)['version'],'1.3.0')
