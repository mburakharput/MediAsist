import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtWidgets as W
from ModernModuller import ArchivePage

class ArchiveButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def setUp(self):
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'.test-temp');self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.owner=SimpleNamespace(preferences={},_task=None,show_notice=Mock(),statusBar=Mock(return_value=Mock()),run_task=Mock(return_value=True))
        self.page=SimpleNamespace(owner=self.owner,rows=[],start_analysis=Mock(return_value=True),choose_analysis_root=Mock(),archive_check_button=W.QPushButton(),show_analysis=Mock())
    def test_uses_saved_archive_without_opening_picker(self):
        self.owner.preferences['archive_root']=str(self.root)
        self.assertTrue(ArchivePage.check_archive(self.page));self.page.start_analysis.assert_called_once_with(str(self.root));self.page.choose_analysis_root.assert_not_called()
    def test_added_series_folder_is_used_when_no_root_saved(self):
        self.page.rows=[{'path':self.root/'Show.S01E01.mkv'}]
        ArchivePage.check_archive(self.page);self.page.start_analysis.assert_called_once_with(str(self.root))
    def test_busy_state_has_visible_feedback(self):
        self.owner._task=object();self.assertFalse(ArchivePage.check_archive(self.page));self.owner.show_notice.assert_called_once();self.page.start_analysis.assert_not_called()
    def test_no_known_folder_requests_a_folder(self):
        ArchivePage.check_archive(self.page);self.page.choose_analysis_root.assert_called_once()
    def test_start_failure_is_reported_instead_of_swallowed_by_signal(self):
        self.owner.run_task.side_effect=OSError('synthetic scan error')
        self.assertFalse(ArchivePage.start_analysis(self.page,self.root))
        self.owner.show_notice.assert_called_once();self.assertEqual(self.page.archive_check_button.text(),'Arşivi kontrol et')

if __name__=='__main__':unittest.main()
