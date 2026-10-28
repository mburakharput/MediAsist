"""Saved preview accessibility preferences affect rendering, never subtitle bytes."""
import os,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
import UygulamaAyarlari as S
from SubtitleRendu import SubtitlePainter

class PreferencesTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
 def tearDown(self):
  self.app.setProperty('subtitle_preview_size',None);self.app.setProperty('subtitle_preview_contrast',None)
  self.app.setProperty('ui_font_size',None);self.app.setProperty('mediasist_theme',None)
 def test_roundtrip_and_invalid_values(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder:
   p=Path(folder)/'settings.json';values=dict(S.DEFAULTS,ui_font_size='Büyük',subtitle_preview_size='Çok büyük',subtitle_preview_contrast=False,start_page='İşlem Merkezi')
   S.save(values,p);self.assertEqual(S.load(p),values)
  self.assertEqual(S.clean(dict(ui_font_size='wrong'))['ui_font_size'],'Normal')
 def test_apply_updates_preview_size_and_disables_outline(self):
  owner=SimpleNamespace(archive=SimpleNamespace(poster_auto=Mock()),pairing=SimpleNamespace(tags=Mock()))
  S.apply_preferences(owner,dict(S.DEFAULTS,subtitle_preview_size='Normal',subtitle_preview_contrast=True))
  painter=SubtitlePainter();rect=C.QRectF(0,0,440,240)
  doc,_,normal=painter.document('Hello',{},rect,2)
  S.apply_preferences(owner,dict(S.DEFAULTS,subtitle_preview_size='Çok büyük',subtitle_preview_contrast=False,ui_font_size='Büyük'))
  doc,_,large=painter.document('Hello',{},rect,2)
  self.assertGreater(large,normal);self.assertEqual(self.app.property('ui_font_size'),'Büyük')
  cursor=G.QTextCursor(doc);cursor.setPosition(1)
  self.assertEqual(cursor.charFormat().textOutline().style(),C.Qt.PenStyle.NoPen)

if __name__=='__main__':unittest.main()
