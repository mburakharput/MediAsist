"""Archive file selection sits in a consistent left-aligned actions row."""
from pathlib import Path
import unittest
SOURCE=(Path(__file__).resolve().parents[1]/'uygulama'/'ModernModuller.py').read_text(encoding='utf8')
class ArchiveToolbarTests(unittest.TestCase):
    def test_archive_selection_precedes_integrity_action(self):
        section=SOURCE.split('class ArchivePage(',1)[1].split('body=W.QHBoxLayout()',1)[0]
        self.assertIn("self.archive_select_button=button('Arşiv seç'",section)
        self.assertLess(section.index('integrity_bar.addWidget(self.archive_select_button)'),section.index('integrity_bar.addWidget(self.integrity_button)'))
        self.assertNotIn("head.addWidget(button('Arşiv seç'",section)
if __name__=='__main__':unittest.main()
