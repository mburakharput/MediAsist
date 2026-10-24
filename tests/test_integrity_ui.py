import sys,tempfile,unittest,threading,os
from pathlib import Path
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM']='offscreen'
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtWidgets as W
from DosyaButunluguEkrani import IntegrityPage
class Owner:
 def return_to_workspace(self):pass
 def run_task(self,work,done):done(work(threading.Event(),lambda text:None))
class IntegrityUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
 def test_duplicates_snapshot_and_inline_error(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'tests') as td:
   root=Path(td);media=root/'media';media.mkdir();(media/'one.mkv').write_bytes(b'data');(media/'two.mkv').write_bytes(b'data')
   page=IntegrityPage(Owner());page.set_folder(media);page.start('duplicates');self.assertEqual(page.grid.rowCount(),2);self.assertFalse(page.save_button.isEnabled())
   page.start('snapshot');self.assertTrue(page.save_button.isEnabled());record=root/'control.json'
   with patch.object(W.QFileDialog,'getSaveFileName',return_value=(str(record),'')):page.save()
   self.assertTrue(record.exists());(media/'one.mkv').write_bytes(b'changed')
   with patch.object(W.QFileDialog,'getOpenFileName',return_value=(str(record),'')):page.start('compare')
   self.assertIn('Değişmiş',page.status.text());record.write_text('{}')
   with patch.object(W.QFileDialog,'getOpenFileName',return_value=(str(record),'')),patch.object(W.QMessageBox,'warning') as warning:
    page.start('compare');self.assertIn('Kontrol başlatılamadı',page.status.text());warning.assert_not_called()
   page.close();page.deleteLater()
if __name__=='__main__':unittest.main()
