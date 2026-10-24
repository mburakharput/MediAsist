import json,sys,tempfile,unittest,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'packaging')]
import release_signing as sign,update_signature as ed

class OfflineSigning(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.key=self.root/'release.key';self.key.write_text(bytes(range(32)).hex()+'\n',encoding='ascii')
        self.installer=self.root/'App-1.4.0-Setup-x64.exe';self.installer.write_bytes(b'MZ-installer')
    def test_signed_record_verifies_and_describes_installer(self):
        manifest,signature=sign.sign_release(self.key,self.installer,'App','App-v')
        data=json.loads(manifest.read_bytes())
        self.assertEqual((data['version'],data['tag'],data['size'],data['sha256']),('1.4.0','App-v1.4.0',12,hashlib.sha256(b'MZ-installer').hexdigest()))
        public=sign.public_key(bytes(range(32)))
        self.assertTrue(ed.verify(public,manifest.read_bytes(),bytes.fromhex(signature.read_text().strip())))
    def test_any_manifest_change_breaks_signature(self):
        manifest,signature=sign.sign_release(self.key,self.installer,'App','App-v')
        changed=manifest.read_bytes().replace(b'1.4.0',b'1.4.1')
        self.assertFalse(ed.verify(sign.public_key(bytes(range(32))),changed,bytes.fromhex(signature.read_text().strip())))
    def test_unexpected_installer_name_is_refused(self):
        other=self.root/'Evil.exe';other.write_bytes(b'x')
        with self.assertRaises(SystemExit):sign.sign_release(self.key,other,'App','App-v')
    def test_private_key_cannot_be_created_in_repository(self):
        with self.assertRaises(SystemExit):sign.keygen(ROOT/'release.key')
        self.assertFalse((ROOT/'release.key').exists())
    def test_existing_key_is_never_overwritten(self):
        with self.assertRaises(FileExistsError):sign.keygen(self.key)

if __name__=='__main__':unittest.main()
