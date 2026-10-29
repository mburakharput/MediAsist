"""Only a complete exact helper manifest can replace private archive retrieval."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'packaging'/'build_windows.py'
spec=importlib.util.spec_from_file_location('candidate_build_windows',SOURCE)
build=importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

class PreparedToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.dest=self.root/'helpers'
        self.dest.mkdir()
        self.files={'tool.exe':b'synthetic executable fixture','LICENSE':b'synthetic notice'}
        for name,data in self.files.items():(self.dest/name).write_bytes(data)
        self.config={'destination':'helpers','files':{name:hashlib.sha256(data).hexdigest() for name,data in self.files.items()}}
        self.save()
    def save(self):
        (self.root/'build-dependency.json').write_text(json.dumps(self.config))
    def run_dependency(self):
        with patch.object(build,'ROOT',self.root),patch.dict(os.environ,{},clear=True),patch.object(build.urllib.request,'build_opener',side_effect=AssertionError('Unexpected network')):
            build.dependency()
    def test_complete_exact_manifest_needs_no_archive_or_network(self):
        self.run_dependency()
        self.assertFalse((self.root/'build-tools.zip').exists())
    def test_missing_notice_cannot_bypass_preparation(self):
        (self.dest/'LICENSE').unlink()
        with self.assertRaisesRegex(SystemExit,'scoped read-only'):self.run_dependency()
    def test_tampered_binary_cannot_bypass_preparation(self):
        (self.dest/'tool.exe').write_bytes(b'tampered')
        with self.assertRaisesRegex(SystemExit,'scoped read-only'):self.run_dependency()
    def test_unsafe_manifest_path_is_rejected(self):
        self.config['files']['../outside']=hashlib.sha256(b'x').hexdigest();self.save()
        with self.assertRaisesRegex(SystemExit,'Unsafe tool path'):self.run_dependency()
    def test_unsafe_destination_is_rejected_before_file_reads(self):
        self.config['destination']='../outside';self.save()
        with self.assertRaisesRegex(SystemExit,'Unsafe tool destination'):self.run_dependency()

if __name__=='__main__':unittest.main()
