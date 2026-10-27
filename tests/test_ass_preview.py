import copy,os,sys,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import _isolation
from AssDisAktarim import ass_text,render_ass
from SubtitleRendu import SubtitlePainter,rich_text,placement,cue_alignment
from VideoOnizleme import VideoSurface
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W

class AssExportTests(unittest.TestCase):
    def setUp(self):self.cues=[dict(start=1000,end=3000,text=r'{\an8}<i>Merhaba</i>'),dict(start=4000,end=6000,text='<font color="#ff0000">Kırmızı</font>')]
    def test_rich_text_and_alignment_export_without_mutating_srt(self):
        before=copy.deepcopy(self.cues);result=render_ass(self.cues)
        self.assertIn('[V4+ Styles]',result);self.assertIn(r'{\an8}{\i1}Merhaba{\i0}',result)
        self.assertIn(r'\c&H0000ff&',result);self.assertEqual(self.cues,before)
        self.assertIn('0:00:01.00,0:00:03.00',result)
    def test_explicit_alignment_replaces_existing_and_motion_uses_ass_coordinates(self):
        result=render_ass(self.cues,dict(alignment=2,placement='move',x=100,y=200,x2=300,y2=400,fade_in=100,fade_out=200,rotation=30))
        self.assertNotIn(r'\an8',result);self.assertIn(r'\an2',result);self.assertIn(r'\move(100,200,300,400)',result)
        self.assertIn(r'\fad(100,200)',result);self.assertIn(r'\frz30',result)
    def test_selected_row_effects_do_not_change_other_rows(self):
        result=render_ass(self.cues,dict(placement='fixed',x=100,y=200),{0})
        lines=[line for line in result.splitlines() if line.startswith('Dialogue')]
        self.assertIn(r'\pos(100,200)',lines[0]);self.assertNotIn(r'\pos',lines[1])
    def test_nested_colors_restore_the_outer_color(self):
        result=ass_text('<font color="#ff0000">A<font color="#0000ff">B</font>C</font>')
        self.assertEqual(result,r'{\c&H0000ff&}A{\c&Hff0000&}B{\c&H0000ff&}C{\c}')
    def test_invalid_geometry_fade_and_font_injection_are_rejected(self):
        for settings in [dict(width=0),dict(placement='fixed',x=2000),dict(fade_in=1500,fade_out=1000),dict(font='Arial\n[Events]'),dict(color='red'),dict(rotation=float('nan'))]:
            with self.subTest(settings=settings),self.assertRaises(ValueError):render_ass(self.cues,settings)
    def test_unsupported_text_never_silently_disappears(self):
        for text in ['<img src="file:///private">','{unrecognized}',r'path\name','<i>unclosed']:
            with self.subTest(text=text),self.assertRaises(ValueError):ass_text(text)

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


class LiveStudioIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def setUp(self):
        import tempfile
        import ModernArayuz as UI
        self.UI=UI
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'.test-temp');self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'sample.srt'
        self.original=b'1\r\n00:00:01,000 --> 00:00:03,000\r\nMerhaba\r\n'
        self.source.write_bytes(self.original)
        self.owner=W.QMainWindow();self.owner.open_review=lambda:None
        self.page=UI.StudioPage(self.owner);self.page.load_path(self.source)
        self.addCleanup(self.page.deleteLater);self.addCleanup(self.owner.deleteLater)
    def test_advanced_controls_update_loaded_video_even_while_paused(self):
        from unittest.mock import Mock
        from VideoOnizleme import VideoPanel
        from types import SimpleNamespace
        panel=VideoPanel(self.page);self.page.video_panel=panel
        panel.path=self.source
        panel.player=SimpleNamespace(position=lambda:1500,pause=Mock(),duration=lambda:10000)
        panel.surface.frame=G.QImage(1920,1080,G.QImage.Format.Format_RGB32);panel.surface.frame.fill(G.QColor('black'))
        controls=self.page.ass_controls;controls['toggle'].setChecked(True)
        controls['fields']['alignment'].setCurrentText('Üste al');controls['fields']['size'].setValue(72)
        self.assertEqual(panel.surface.entries[0][1]['alignment'],8)
        self.assertEqual(panel.surface.entries[0][1]['size'],72)
        controls['fields']['color'].setCurrentText('Sarı')
        self.assertEqual(panel.surface.entries[0][1]['color'],'#ffff00')
        self.assertEqual(self.source.read_bytes(),self.original)
        panel.timer.stop();panel.deleteLater()
    def test_ass_export_uses_editor_draft_without_writing_source_srt(self):
        from unittest.mock import patch
        target=Path(self.tmp.name)/'sample.ass'
        self.page.text.setPlainText('<i>Yeni metin</i>')
        with patch.object(self.UI.W.QFileDialog,'getSaveFileName',return_value=(str(target),'')),patch.object(self.UI.W.QMessageBox,'warning') as warning:
            self.page.ass_controls['export_button'].click();warning.assert_not_called()
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertIn(r'{\i1}Yeni metin{\i0}',target.read_text('utf-8-sig'))

class LibassRenderTests(unittest.TestCase):
    @unittest.skipUnless((ROOT/'paketleme/araclar/ffmpeg/ffmpeg.exe').is_file(),'Pinned FFmpeg is prepared on Windows CI')
    def test_exported_ass_really_renders_above_and_below_in_libass(self):
        import subprocess,tempfile
        exe=ROOT/'paketleme/araclar/ffmpeg/ffmpeg.exe'
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'.test-temp') as name:
            folder=Path(name)
            bounds=[]
            for alignment in (8,2):
                text=render_ass([dict(start=0,end=1000,text='<i>Merhaba</i>')],dict(width=640,height=360,size=32,alignment=alignment,shadow=0))
                (folder/'sample.ass').write_text(text,encoding='utf-8-sig')
                run=subprocess.run([str(exe),'-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=640x360:d=0.1','-vf','ass=sample.ass','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1'],cwd=folder,capture_output=True,timeout=30,check=True)
                self.assertEqual(len(run.stdout),640*360*3)
                ys=[index//(640*3) for index in range(0,len(run.stdout),3) if min(run.stdout[index:index+3])>120]
                self.assertTrue(ys);bounds.append((min(ys),max(ys)))
            self.assertLess(bounds[0][1],100);self.assertGreater(bounds[1][0],250)

if __name__=='__main__':unittest.main()
