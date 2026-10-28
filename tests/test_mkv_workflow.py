"""MKV task tabs keep selection explicit and never process files on tab changes."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
import MKVDisAktarimEkrani as MKV

class MKVWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.window=UI.MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.page=self.window.pages['MKV Merkezi']
    def test_switching_tasks_does_not_start_processing(self):
        with patch.object(self.window,'run_task') as run:
            for index,title in enumerate(('Ayıkla','Birleştir','Kesit al')):
                self.assertEqual(self.page.operation_tabs.tabText(index),title)
                self.page.operation_tabs.setCurrentIndex(index)
            run.assert_not_called()
    def test_empty_selection_reports_problem_without_probe(self):
        with patch.object(MKV.W.QMessageBox,'information') as message, patch.object(self.window,'run_task') as run:
            MKV.inspect_then(self.page,Mock())
        message.assert_called_once()
        run.assert_not_called()
    def test_missing_queue_selection_cannot_silently_use_last_file(self):
        self.page.jobs=[{'path':ROOT/'tests'/'synthetic.mkv'}]
        self.page.grid.setRowCount(1)
        self.page.grid.clearSelection()
        self.page.grid.setCurrentCell(-1,-1)
        with self.assertRaises(ValueError): MKV.selected_path(self.page)
    def test_extraction_keeps_cleaning_and_export_actions_separate(self):
        self.assertIsNot(self.page.clean_tracks_button,self.page.extract_menu_button)
        with patch.object(MKV,'cleaning_plan') as clean,patch.object(MKV,'inspect_then') as inspect:
            self.page.clean_tracks_button.click();clean.assert_called_once_with(self.page);inspect.assert_not_called()
            self.page.extract_menu_button.click();inspect.assert_called_once_with(self.page,MKV.extraction_dialog)
