"""Video preview usability: readable captions, click-to-play, HH:MM:SS clock."""
import os,sys,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
from PySide6 import QtCore as C,QtWidgets as W,QtTest as T
from VideoOnizleme import VideoSurface
from SubtitleRendu import SubtitlePainter

class PreviewUsabilityTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
 def test_surface_emits_click_on_left_release(self):
  surface=VideoSurface();surface.resize(440,240);surface.show();self.app.processEvents()
  received=[];surface.clicked.connect(lambda:received.append(1))
  T.QTest.mouseClick(surface,C.Qt.MouseButton.LeftButton)
  self.assertEqual(received,[1]);surface.close()
 def test_caption_has_minimum_scale_for_small_preview(self):
  painter=SubtitlePainter()
  doc,shadow,scale=painter.document('Merhaba',{},C.QRectF(0,0,440,240),2)
  self.assertGreaterEqual(scale,0.42)
 def test_clicked_cue_autoplays(self):
  source=(ROOT/'uygulama'/'VideoOnizleme.py').read_text(encoding='utf8')
  body=source.split('    def jump_to_cue(self):',1)[1].split('    def play_cue(self):',1)[0]
  self.assertIn('self.player.play()',body)
  self.assertNotIn('self.player.pause()',body)

 def test_transport_clock_uses_hours_minutes_seconds(self):
  source=(ROOT/'uygulama'/'ReferansYerlesim.py').read_text(encoding='utf8')
  self.assertIn("seconds//3600:02",source)
  self.assertIn("seconds//60%60:02",source)
if __name__=='__main__':unittest.main()
