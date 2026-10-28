"""The closed scope picker must not overwrite action scope."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6 import QtWidgets as W
from ScopeCombo import ScopeCombo

class ScopeComboTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=W.QApplication.instance() or W.QApplication([])
    def test_caption_does_not_replace_selected_scope(self):
        box=ScopeCombo();box.addItems(['Seçili tablo satırları','Seçili metin','Satırın tamamı'])
        box.setCurrentText('Seçili metin')
        box.resize(180,34)
        box.show()
        self.app.processEvents()
        self.assertEqual(box.currentText(),'Seçili metin')
        self.assertEqual(box.itemText(0),'Seçili tablo satırları')
        self.assertEqual(box.itemText(2),'Satırın tamamı')
        box.hide()
if __name__=='__main__':unittest.main()
