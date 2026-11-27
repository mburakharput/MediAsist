"""Faz 1 dar/genis pencere regresyonu; gercek Qt testi Windows'ta."""
import os
from pathlib import Path
import sys
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'uygulama'))
try:
    from PySide6 import QtCore as C, QtWidgets as W
    from DualStudio import DualStudioWorkspace
except ImportError:
    C = W = DualStudioWorkspace = None


class ResponsiveSourceChecks(unittest.TestCase):
    def test_review_buttons_are_not_discarded_by_reference_layout(self):
        source = (ROOT / 'uygulama' / 'ReferansYerlesim.py').read_text(encoding='utf-8')
        for name in ('compare_button', 'speech_button', 'review_summary_button'):
            self.assertIn('workspace.' + name, source)
        self.assertIn('toolbar_grid.addWidget(widget', source)

    def test_original_save_and_editor_layouts_are_preserved(self):
        source = (ROOT / 'uygulama' / 'DualStudio.py').read_text(encoding='utf-8')
        self.assertIn('def save_editors(', source)
        self.assertIn('def adapt_columns(', source)
        self.assertIn('C.Qt.Orientation.Vertical if narrow', source)
        self.assertIn('def adapt_header(', source)


@unittest.skipUnless(W is not None, 'PySide6 gerekli (Windows Qt testi)')
class ResponsiveQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def test_header_reflow_preserves_buttons(self):
        primary, review = W.QWidget(), W.QWidget()
        workspace = DualStudioWorkspace(object(), primary, review)
        try:
            buttons = (workspace.compare_button, workspace.speech_button,
                       workspace.review_summary_button, workspace.save_all_button)
            workspace.resize(650, 700)
            workspace.show()
            self.app.processEvents()
            self.assertTrue(workspace._header_compact)
            self.assertEqual(workspace.header_grid.itemAtPosition(2, 0).widget(), buttons[0])
            self.assertEqual(workspace.header_grid.itemAtPosition(3, 0).widget(), buttons[2])
            workspace.resize(1400, 700)
            self.app.processEvents()
            self.assertFalse(workspace._header_compact)
            self.assertEqual(workspace.header_grid.itemAtPosition(1, 0).widget(), buttons[0])
            self.assertEqual(workspace.header_grid.itemAtPosition(1, 2).widget(), buttons[2])
            self.assertEqual((workspace.compare_button, workspace.speech_button,
                              workspace.review_summary_button, workspace.save_all_button), buttons)
        finally:
            workspace.close()

    def test_resize_switches_orientation_without_replacing_editors(self):
        primary, review = W.QWidget(), W.QWidget()
        workspace = DualStudioWorkspace(object(), primary, review)
        try:
            workspace.resize(1400, 700)
            workspace.show()
            self.app.processEvents()
            self.assertEqual(workspace.columns.orientation(), C.Qt.Orientation.Horizontal)
            self.assertIs(workspace.primary, primary)
            workspace.resize(900, 700)
            self.app.processEvents()
            self.assertEqual(workspace.columns.orientation(), C.Qt.Orientation.Vertical)
            self.assertIs(workspace.primary, primary)
            workspace.resize(1400, 700)
            self.app.processEvents()
            self.assertEqual(workspace.columns.orientation(), C.Qt.Orientation.Horizontal)
            self.assertIs(workspace.primary, primary)
        finally:
            workspace.close()


if __name__ == '__main__':
    unittest.main()
