import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from nacl.signing import SigningKey
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
from patch_runtime import Store, Overlay
from signed_patch import PatchError
import release_updater as updater

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key=SigningKey.generate()  # Ephemeral test key only.
        self.config=dict(asset_prefix='MediAsist',version='2026.10.26.3',signing_public_key=self.key.verify_key.encode().hex())
        self.store=Store(Path(self.temp.name)/'patches',self.config)

    def package(self,version='2026.10.26.4',name='Example',content=b'VALUE=42'):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:z.writestr('uygulama/'+name+'.py',content)
        archive=out.getvalue()
        manifest=json.dumps(dict(schema=1,app='MediAsist',base_version='2026.10.26.3',version=version,archive_sha256=hashlib.sha256(archive).hexdigest(),files={'uygulama/'+name+'.py':hashlib.sha256(content).hexdigest()})).encode('ascii')
        return manifest,self.key.sign(manifest).signature.hex(),archive

    def test_signed_activation_health_and_overlay(self):
        self.store.activate(*self.package())
        info,files,token=self.store.begin()
        overlay=Overlay(files);spec=overlay.find_spec('Example')
        import importlib.util
        module=importlib.util.module_from_spec(spec);overlay.exec_module(module)
        self.assertEqual(module.VALUE,42)
        self.store.healthy(token)
        self.assertEqual(self.store.begin()[0]['version'],'2026.10.26.4')
        self.assertFalse(self.store.read()['pending'])

    def test_crash_rolls_back_to_previous_verified_patch(self):
        self.store.activate(*self.package());_,_,token=self.store.begin();self.store.healthy(token)
        self.store.activate(*self.package('2026.10.26.5',content=b'VALUE=99'))
        self.store.begin()  # No health acknowledgement: next launch is recovery.
        info,files,_=self.store.begin()
        self.assertEqual(info['version'],'2026.10.26.4')
        self.assertIn(b'42',next(iter(files.values())))

    def test_first_patch_crash_returns_to_installer(self):
        self.store.activate(*self.package());self.store.begin()
        self.assertIsNone(self.store.begin())

    def test_bad_signature_and_tampering_never_activate(self):
        m,s,a=self.package()
        with self.assertRaises(PatchError):self.store.activate(m,'00'*64,a)
        self.assertFalse((self.store.root/'state.json').exists())
        self.store.activate(m,s,a)
        identity=self.store.read()['current']
        (self.store.root/identity/'archive.zip').write_bytes(a+b'X')
        self.assertIsNone(self.store.begin())

    def test_trust_modules_and_downgrades_rejected(self):
        with self.assertRaises(PatchError):self.store.activate(*self.package(name='update_signature'))
        self.store.activate(*self.package());_,_,token=self.store.begin();self.store.healthy(token)
        with self.assertRaises(PatchError):self.store.activate(*self.package())

    def test_interrupted_pointer_write_keeps_previous(self):
        self.store.activate(*self.package());_,_,token=self.store.begin();self.store.healthy(token)
        old=(self.store.root/'state.json').read_bytes()
        with patch('patch_runtime.os.replace',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):self.store.activate(*self.package('2026.10.26.5'))
        self.assertEqual((self.store.root/'state.json').read_bytes(),old)
        self.assertEqual(self.store.begin()[0]['version'],'2026.10.26.4')

    def test_prepare_does_not_activate_or_start_process(self):
        m,s,a=self.package()
        item=dict(kind='patch',version='2026.10.26.4',manifest=m.decode(),signature=s,url='https://github.com/owner/repo')
        with patch.object(sys,'frozen',True,create=True),patch.object(updater,'open_url',return_value=io.BytesIO(a)),patch('patch_runtime.root_for',return_value=self.store.root),patch.object(updater.subprocess,'Popen') as launch:
            prepared=updater.download_for_install(self.config,item)
            self.assertIsInstance(prepared,updater.PreparedPatch)
            self.assertFalse((self.store.root/'state.json').exists())
            launch.assert_not_called()

    def test_stale_health_ack_cannot_confirm_new_trial(self):
        self.store.activate(*self.package());_,_,token=self.store.begin();self.store.healthy(token)
        self.store.activate(*self.package('2026.10.26.5'));self.store.begin()
        self.store.healthy(token)
        self.assertTrue(self.store.read()['pending'])

    def test_corrupt_trial_restores_previous(self):
        self.store.activate(*self.package());_,_,token=self.store.begin();self.store.healthy(token)
        self.store.activate(*self.package('2026.10.26.5'))
        identity=self.store.read()['current']
        (self.store.root/identity/'signature').write_text('00'*64)
        self.assertEqual(self.store.begin()[0]['version'],'2026.10.26.4')

    def test_duplicate_signed_fields_are_rejected(self):
        m,_,a=self.package()
        m=m.replace(b'{',b'{"schema": 1,',1)
        with self.assertRaises(PatchError):
            self.store.activate(m,self.key.sign(m).signature.hex(),a)

    def test_lock_rejects_concurrent_writer(self):
        with self.store.locked():
            with self.assertRaises(OSError):
                self.store.activate(*self.package())

    def test_authenticated_incompatible_base_requests_installer(self):
        m,s,a=self.package()
        config=dict(self.config,version='2026.10.25.1')
        item=dict(version='2026.10.26.4',manifest=m.decode(),signature=s)
        with self.assertRaises(updater.PatchIncompatible):updater.authenticate_patch(config,item)
        item['signature']='00'*64
        with self.assertRaises(updater.UpdateError) as error:updater.authenticate_patch(config,item)
        self.assertNotIsInstance(error.exception,updater.PatchIncompatible)

    def test_repair_and_source_clients_ignore_optional_patches(self):
        release=dict(tag_name='MediAsist-v2026.10.26.4',assets=[dict(name='MediAsist-2026.10.26.4-patch.zip')])
        config=dict(self.config,repository='owner/repo',patches_disabled=True)
        with patch.object(sys,'frozen',True,create=True):
            self.assertIsNone(updater.patch_candidate(config,release,'2026.10.26.4'))

if __name__=='__main__':unittest.main()
