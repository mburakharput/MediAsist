import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
import update_signature as ed

class SignatureVectors(unittest.TestCase):
    def test_rfc8032_vector(self):
        key=bytes.fromhex('d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a')
        signature=bytes.fromhex('e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b')
        self.assertTrue(ed.verify(key,b'',signature))
        self.assertFalse(ed.verify(key,b'modified',signature))
    def test_identity_and_noncanonical_signature_rejected(self):
        self.assertFalse(ed.verify(b'\x01'+b'\x00'*31,b'message',b'\x01'+b'\x00'*63))
        self.assertFalse(ed.verify(b'\x00'*32,b'message',b'\xff'*64))
