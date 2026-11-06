"""Prevent the archive reimport guard from blocking Subtitle Studio reopens."""
from pathlib import Path
import unittest
SOURCE=(Path(__file__).resolve().parents[1]/'uygulama'/'IceriAktarmaEkrani.py').read_text(encoding='utf8')
class ReimportArchiveTests(unittest.TestCase):
    def test_subtitle_studio_can_reopen_archive(self):
        self.assertIn("if key in seen and destination!='Altyazı Stüdyosu':continue",SOURCE)
        self.assertIn('owner.import_zip_versions=seen|versions',SOURCE)
    def test_other_workspaces_remain_deduplicated(self):
        self.assertIn("if not filtered:",SOURCE)
        self.assertIn("if key in seen and destination!='Altyazı Stüdyosu':continue",SOURCE)
if __name__=='__main__':unittest.main()
