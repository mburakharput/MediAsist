"""Synthetic preview paths and profile folding must never mutate user files."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys,copy,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI

class PreviewUXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'Uzun Klasör Adı'/'Show.S01E01.mkv'
        self.source.parent.mkdir();self.source.write_bytes(b'synthetic media')
        self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater)
    def test_archive_shows_full_source_and_full_target_without_writing(self):
        page=self.window.archive
        before=self.source.read_bytes()
        page.folder.setCurrentText('Dizi ve sezon')
        page.add_paths([self.source])
        page.rows[0]['data'].update(start_year='2020',end_year='2024',season_first='2020',season_last='2020')
        page.refresh()
        row=page.rows[0]
        self.assertIsNotNone(row['target'],row['error'])
        self.assertEqual(page.grid.item(0,1).text(),str(self.source))
        self.assertEqual(page.grid.item(0,2).text(),str(row['target']))
        self.assertIn(str(self.source),page.grid.item(0,1).toolTip())
        self.assertIn(str(row['target']),page.grid.item(0,2).toolTip())
        self.assertEqual(self.source.read_bytes(),before)
        self.assertEqual(list(Path(self.tmp.name).rglob('*.mkv')),[self.source])
