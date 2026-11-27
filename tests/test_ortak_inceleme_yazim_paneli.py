"""Windows Qt test: existing proofing proposals are read-only in shared panel."""
import os,sys,unittest,tempfile
from pathlib import Path
from types import SimpleNamespace as NS
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from OrtakIncelemePaneli import OrtakIncelemePaneli
except ImportError:
    W=None
    OrtakIncelemePaneli=None
@unittest.skipUnless(W is not None,'PySide6 gerekli')
class PanelWritingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=W.QApplication.instance() or W.QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        path=Path(self.tmp.name)/'sample.srt'; path.write_text('1\n00:00:01,000 --> 00:00:03,000\nMerhaba\n',encoding='utf-8')
        self.proposal=NS(cue=0,category='Yazım',phrase='Merhaba',decision='Beklet')
        self.review=NS(path=path,raw=path.read_bytes(),cues=[NS(time='00:00:01,000 --> 00:00:03,000')],proposals=[self.proposal])
        self.review.requires_review=lambda p: p.decision=='Beklet'
        self.page=NS(path=path,cues=[],active_row=-1,is_dirty=lambda:False,
                     review_panel=NS(reviews=[self.review]))
        self.ws=NS(primary=self.page,secondary=None,active=self.page,compare_panel=None,speech_panel=None)
        self.panel=OrtakIncelemePaneli(self.ws)
    def tearDown(self): self.panel.close();self.tmp.cleanup()
    def test_proposal_visible(self):
        self.panel.refresh();self.assertEqual(self.panel.table.rowCount(),1)
        self.assertEqual(self.panel.rows[0].tur,'yazim_uyarisi')
        self.assertTrue(self.panel.details.isReadOnly())
    def test_changed_file_hides_stale_proposal(self):
        self.page.path.write_text('değişti',encoding='utf-8')
        self.panel.refresh();self.assertEqual(self.panel.table.rowCount(),0)
    def test_dirty_editor_hides_proposal(self):
        self.page.is_dirty=lambda: True
        self.panel.refresh();self.assertEqual(self.panel.table.rowCount(),0)
    def test_filter(self):
        self.panel.refresh();self.panel.filter.setCurrentIndex(self.panel.filter.findData('yazim_uyarisi'))
        self.assertFalse(self.panel.table.isRowHidden(0))
if __name__=='__main__': unittest.main()
