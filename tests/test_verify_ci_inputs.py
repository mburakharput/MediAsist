import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
spec = importlib.util.spec_from_file_location('verify_ci_inputs', Path(__file__).resolve().parents[1] / 'packaging/verify_ci_inputs.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def manifest(data, path='input.txt'):
    return {'commit': 'a' * 40, 'tree': 'b' * 40, 'files': {path: hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()}}

class InputVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
    def test_checkout_newlines(self):
        (self.root / 'input.txt').write_bytes(b'hello\r\n')
        self.assertFalse(module.verify(self.root, manifest(b'hello\n'))['failures'])
    def test_changed_and_missing_inputs(self):
        expected = manifest(b'hello\n')
        self.assertTrue(module.verify(self.root, expected)['failures'])
        (self.root / 'input.txt').write_bytes(b'wrong\n')
        self.assertTrue(module.verify(self.root, expected)['failures'])
    def test_binary_newlines(self):
        (self.root / 'input.txt').write_bytes(b'\0\r\n')
        self.assertTrue(module.verify(self.root, manifest(b'\0\n'))['failures'])
    def test_path_escape(self):
        self.assertTrue(module.verify(self.root, manifest(b'x', '../outside.txt'))['failures'])
