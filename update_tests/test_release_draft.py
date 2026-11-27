import importlib.util,unittest,tempfile,json,hashlib,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
SPEC=importlib.util.spec_from_file_location('release_draft',Path(__file__).resolve().parents[1]/'packaging/draft_release.py')
m=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(m)
class ReleaseDraft(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.patches=[]
        for p in [patch.object(m,'ROOT',self.root),patch.dict(os.environ,{'GITHUB_SHA':'abc123','GITHUB_REPOSITORY':'owner/source','BUILD_RUN_ID':'123'})]:
            p.start();self.addCleanup(p.stop)
        c=dict(version='1.2.3',asset_prefix='App',tag_prefix='App-v');(self.root/'release-config.json').write_text(json.dumps(c))
        self.artifact=self.root/'review-artifact';self.artifact.mkdir();self.name='App-1.2.3-Setup-x64.exe'
        self.installer=self.artifact/self.name;self.installer.write_bytes(b'fake-test-installer-not-executable')
        digest=hashlib.sha256(self.installer.read_bytes()).hexdigest()
        self.provenance=self.artifact/'build-provenance.json';self.provenance.write_text(json.dumps(dict(app='App',version='1.2.3',commit='abc123',sha256=digest)))
        (self.artifact/(self.name+'.sha256')).write_text(digest+'  '+self.name+'\n')
    def test_valid_build_creates_only_an_unpublished_draft(self):
        calls=[]
        def gh(*args,**kwargs):calls.append(args);return SimpleNamespace(returncode=1 if args[:2]==('release','view') else 0,stdout='')
        with patch.object(m,'gh',side_effect=gh):m.create_draft()
        created=next(a for a in calls if a[:2]==('release','create'))
        self.assertIn('--draft',created);self.assertIn(str(self.installer),created)
        self.assertEqual(len([x for x in created if x.startswith(str(self.artifact))]),3)
    def test_custom_single_setup_name_is_taken_from_the_artifact(self):
        custom=self.artifact/'MediAsist-Reviewed-Setup.exe'
        self.installer.rename(custom);self.name=custom.name;self.installer=custom
        digest=hashlib.sha256(custom.read_bytes()).hexdigest()
        self.provenance.write_text(json.dumps(dict(app='App',version='1.2.3',commit='abc123',sha256=digest)))
        (self.artifact/(self.name+'.sha256')).write_text(digest+'  '+self.name+'\n')
        calls=[]
        def gh(*args,**kwargs):calls.append(args);return SimpleNamespace(returncode=1 if args[:2]==('release','view') else 0,stdout='')
        with patch.object(m,'gh',side_effect=gh):m.create_draft()
        created=next(a for a in calls if a[:2]==('release','create'))
        self.assertIn(str(custom),created)
    def test_multiple_setup_executables_are_rejected(self):
        (self.artifact/'Other.exe').write_bytes(b'MZ-other')
        with patch.object(m,'gh') as gh,self.assertRaises(SystemExit):m.create_draft()
        gh.assert_not_called()
    def test_tampered_installer_rejected(self):
        self.installer.write_bytes(b'tampered')
        with patch.object(m,'gh') as gh,self.assertRaises(SystemExit):m.create_draft()
        gh.assert_not_called()
    def test_wrong_commit_rejected(self):
        d=json.loads(self.provenance.read_text());d['commit']='other';self.provenance.write_text(json.dumps(d))
        with patch.object(m,'gh') as gh,self.assertRaises(SystemExit):m.create_draft()
        gh.assert_not_called()
    def test_existing_release_not_overwritten(self):
        with patch.object(m,'gh',return_value=SimpleNamespace(returncode=0)) as gh,self.assertRaises(SystemExit):m.create_draft()
        self.assertEqual(gh.call_count,1)
    def test_run_id_is_numeric(self):
        with patch.dict(os.environ,BUILD_RUN_ID='1;anything'),patch.object(m,'gh') as gh,self.assertRaises(SystemExit):m.download()
        gh.assert_not_called()
    def test_failed_or_other_commit_run_rejected(self):
        base=dict(status='completed',conclusion='success',head_sha='abc123',event='push',head_branch='main')
        for key,value in [('conclusion','failure'),('head_sha','wrong'),('event','pull_request'),('head_branch','feature')]:
            run=dict(base);run[key]=value
            with self.subTest(key=key),patch.object(m,'gh',return_value=SimpleNamespace(stdout=json.dumps(run))) as gh,self.assertRaises(SystemExit):m.download()
            self.assertEqual(gh.call_count,1)
    def test_exact_successful_main_build_downloaded(self):
        run=dict(status='completed',conclusion='success',head_sha='abc123',event='push',head_branch='main')
        with patch.object(m,'gh',return_value=SimpleNamespace(stdout=json.dumps(run))) as gh:m.download()
        self.assertEqual(gh.call_args.args[:3],('run','download','123'))
