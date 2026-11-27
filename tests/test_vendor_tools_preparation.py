"""Vendor inputs stay limited to reviewed hosts, members and exact file hashes."""
import hashlib
import importlib.util
from pathlib import Path
import unittest

SOURCE=Path(__file__).resolve().parents[1]/'packaging/prepare_vendor_tools.py'
spec=importlib.util.spec_from_file_location('vendor_preparation',SOURCE)
vendor=importlib.util.module_from_spec(spec);spec.loader.exec_module(vendor)

class VendorPreparationTests(unittest.TestCase):
    def test_only_official_https_hosts_without_credentials(self):
        self.assertTrue(vendor.approved_url('https://www.gyan.dev/ffmpeg/builds/archive.7z'))
        self.assertTrue(vendor.approved_url('https://pilotfiber.dl.sourceforge.net/project/sevenzip/archive.exe'))
        for url in ('http://www.gyan.dev/archive','https://www.gyan.dev.evil.example/archive','https://user:password@www.gyan.dev/archive','file:///C:/private','https://localhost/archive'):
            with self.subTest(url=url):self.assertFalse(vendor.approved_url(url))
    def test_known_member_layouts(self):
        self.assertEqual(vendor.select_entry(['ffmpeg-9.0.2-full_build/bin/ffmpeg.exe'],'ffmpeg','ffmpeg/ffmpeg.exe'),'ffmpeg-9.0.2-full_build/bin/ffmpeg.exe')
        self.assertEqual(vendor.select_entry(['mkvtoolnix/doc/licenses/Boost-1.0.txt'],'mkvtoolnix','mkvtoolnix/licenses/Boost-1.0.txt'),'mkvtoolnix/doc/licenses/Boost-1.0.txt')
    def test_ambiguous_and_traversal_members_rejected(self):
        for names in (['a/7z.exe','b/7z.exe'],['../7z.exe'],['C:/7z.exe'],[]):
            with self.subTest(names=names),self.assertRaises(ValueError):vendor.select_entry(names,'7zip','7zip/7z.exe')
    def test_only_matching_text_bytes_are_accepted(self):
        expected=b'first\r\nsecond\r\n'
        value=vendor.matching_text('first\nsecond\n',hashlib.sha256(expected).hexdigest())
        self.assertEqual(value,expected)
        with self.assertRaises(ValueError):vendor.matching_text('changed\n',hashlib.sha256(expected).hexdigest())

if __name__=='__main__':unittest.main()
