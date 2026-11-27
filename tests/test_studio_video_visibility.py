"""Video preview stays hidden when only a subtitle file is loaded."""
import os,sys,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
from PySide6 import QtWidgets as W
import ModernArayuz as UI

class VideoVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def test_video_is_hidden_until_video_loaded(self):
        owner=W.QMainWindow();owner.open_review=lambda:None
        page=UI.StudioPage(owner);owner.setCentralWidget(page);owner.resize(1100,800);owner.show()
        try:
            page.workbench.fit_preview(False);self.app.processEvents()
            self.assertTrue(page.video_panel.isHidden())
            self.assertTrue(page.lines.isVisible())
            page.workbench.fit_preview(True)
            self.assertEqual(page.lines.columnWidth(1),page.lines.fontMetrics().horizontalAdvance('00:00:00,000')+14)
            self.assertIn(page.preview_icon_button,page.file_bar.controls)
            self.assertIn(page.remove_video_button,page.file_bar.controls)
            self.assertIs(page.remove_video_button.parentWidget(),page.file_bar)
            self.assertEqual(page.preview_icon_button.text(),'Video önizleme')
            self.assertEqual(page.remove_video_button.text(),'Videoyu kaldır')
            self.assertFalse(page.remove_video_button.isEnabled())
            self.assertLess(page.input_toolbar.indexOf(page.remove_input_button),page.input_toolbar.indexOf(page.remove_video_button))
            for width, height in ((800,600),(1024,768),(1280,850),(1920,1080)):
                owner.resize(width,height);self.app.processEvents()
                self.assertGreater(page.workbench_host.height(),0,(width,height))
                self.assertGreater(page.text.height(),0,(width,height))
                self.assertLessEqual(page.text.height(),140)
                self.assertEqual(page.workbench.maximumHeight(),16777215)
        finally:owner.close();owner.deleteLater()

if __name__=='__main__':unittest.main()
