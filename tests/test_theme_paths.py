import os,sys,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtWidgets as W,QtCore as C,QtGui as G
import ModernArayuz as UI,UygulamaAyarlari as S

class ThemePathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def test_theme_keeps_later_rules_and_icons_in_spaced_turkish_path(self):
        with tempfile.TemporaryDirectory(prefix='Tema boşluk çığ ',dir=ROOT/'tests') as temp:
            assets=Path(temp);(assets/'tasarim').mkdir()
            for name in ['check.svg','down.svg']:shutil.copyfile(ROOT/'tasarim'/name,assets/'tasarim'/name)
            messages=[];previous=C.qInstallMessageHandler(lambda kind,ctx,text:messages.append(text))
            try:
                for theme in ['Açık','Koyu']:
                    with self.subTest(theme=theme),patch.object(S,'KAYNAK_KLASORU',assets):
                        self.app.setProperty('mediasist_theme',None);S.apply_theme(theme)
                        view=UI.table(['DOSYA','DURUM']);view.resize(500,200);view.show();self.app.processEvents()
                        self.assertGreaterEqual(view.horizontalHeader().height(),38)
                        self.assertEqual(view.frameWidth(),0)
                        self.assertIn('url("'+(assets/'tasarim/down.svg').as_posix()+'")',self.app.styleSheet())
                        self.assertFalse(G.QPixmap(str(assets/'tasarim/down.svg')).isNull())
                        view.close();view.deleteLater()
                self.assertFalse([m for m in messages if 'parse' in m.lower() or 'stylesheet' in m.lower()])
            finally:
                C.qInstallMessageHandler(previous);self.app.setProperty('mediasist_theme',None);S.apply_theme('Açık')
if __name__=='__main__':unittest.main()
