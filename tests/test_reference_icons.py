"""Theme changes must keep reference icons legible under application stylesheets."""
import os,sys,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'uygulama'),str(Path(__file__).resolve().parent)]
import _isolation
from PySide6 import QtGui as G,QtWidgets as W
from ReferansSimgeleri import icon

class ReferenceIconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def test_explicit_theme_wins_over_stylesheet_palette(self):
        app=self.app;old=app.property('mediasist_theme');palette=app.palette()
        self.addCleanup(app.setProperty,'mediasist_theme',old);self.addCleanup(app.setPalette,palette)
        for theme,opposite,expected in [('Koyu','white','#dbe6f0'),('Açık','black','#102e49')]:
            with self.subTest(theme=theme):
                p=G.QPalette();p.setColor(G.QPalette.ColorRole.Window,G.QColor(opposite));app.setPalette(p);app.setProperty('mediasist_theme',theme)
                img=icon('archive').pixmap(24,24).toImage()
                colors={img.pixelColor(x,y).name() for x in range(img.width()) for y in range(img.height()) if img.pixelColor(x,y).alpha()>240}
                self.assertIn(expected,colors)

if __name__=='__main__':unittest.main()
