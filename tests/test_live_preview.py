import os,sys,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import _isolation
from SubtitleRendu import SubtitlePainter,rich_text,placement,cue_alignment
from VideoOnizleme import VideoSurface
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W

class LiveDrawingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def setUp(self):self.renderer=SubtitlePainter()
    def test_position_codes_are_not_visible_and_html_cannot_load_images(self):
        self.assertNotIn('img',rich_text('<img src="file:///private">Merhaba'))
        doc,_,_=self.renderer.document(r'{\an8}<i><font color="#ffff00">Merhaba</font></i>',{},C.QRectF(0,0,640,360),8)
        self.assertEqual(doc.toPlainText(),'Merhaba')
        cursor=G.QTextCursor(doc);cursor.setPosition(0);cursor.setPosition(1,G.QTextCursor.MoveMode.KeepAnchor)
        self.assertTrue(cursor.charFormat().fontItalic());self.assertEqual(cursor.charFormat().foreground().color().name(),'#ffff00')
    def test_nine_positions_anchor_inside_video_not_letterbox(self):
        video=C.QRectF(100,50,640,360)
        for align in range(1,10):
            box,anchor,alpha=placement(video,100,30,align,{},0,1000)
            self.assertTrue(video.contains(box));self.assertEqual(alpha,1)
            row=(align-1)//3
            if row==2:self.assertLess(box.top(),100)
            elif row==0:self.assertGreater(box.top(),300)
    def test_motion_and_fades_follow_media_time(self):
        options=dict(width=1920,height=1080,placement='move',x=0,y=540,x2=1000,y2=540,fade_in=200,fade_out=200)
        rect=C.QRectF(0,0,1920,1080)
        early,_,alpha=placement(rect,200,50,2,options,100,2000)
        middle,_,_=placement(rect,200,50,2,options,1000,2000)
        self.assertAlmostEqual(alpha,.5);self.assertAlmostEqual(middle.x(),400);self.assertGreater(middle.x(),early.x())
    def test_paused_surface_repaints_top_and_bottom_immediately(self):
        surface=VideoSurface();surface.resize(640,500);surface.frame=G.QImage(1920,1080,G.QImage.Format.Format_RGB32);surface.frame.fill(G.QColor('#141414'))
        def bounds(text):
            surface.set_entries([(dict(text=text,start=0,end=2000),{})],1000)
            image=G.QImage(surface.size(),G.QImage.Format.Format_ARGB32);image.fill(G.QColor('black'))
            surface.render(image)
            points=[y for y in range(image.height()) for x in range(0,image.width(),2) if image.pixelColor(x,y).red()>150 and image.pixelColor(x,y).green()>150]
            self.assertTrue(points);return min(points),max(points)
        top=bounds(r'{\an8}<i>Merhaba</i>');bottom=bounds(r'{\an2}<i>Merhaba</i>')
        self.assertLess(top[1],200);self.assertGreater(bottom[0],350)
        surface.deleteLater()
    def test_unformatted_text_uses_bottom_center(self):self.assertEqual(cue_alignment('Merhaba',{}),2)


