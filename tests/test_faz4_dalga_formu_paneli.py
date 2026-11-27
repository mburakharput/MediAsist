"""Faz 4 timeline controls and approval-only updates (Windows Qt acceptance)."""
import os,sys,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
from qt_test_lifecycle import dispose_widget,dispose_app
try:
    from PySide6 import QtCore as C,QtWidgets as W,QtTest as T
    from VideoOnizleme import WaveformTimeline, VideoPanel
    from SesDalgaFormu import Waveform
except ImportError:
    W=None

@unittest.skipUnless(W is not None,'PySide6 gerekli')
class WaveformQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old=W.QApplication.instance();cls._owns_app=old is None
        cls.app=old or W.QApplication([])
    @classmethod
    def tearDownClass(cls):dispose_app(cls)
    def setUp(self):
        self.timeline=WaveformTimeline()
        self.timeline.resize(600,100);self.timeline.set_wave(Waveform(10000,(.4,)*200,(.2,)*200))
        self.timeline.set_cue({'start':2000,'end':4000,'text':'Cümle'})
        self.timeline.show();self.app.processEvents()
    def tearDown(self):dispose_widget(self.timeline);self.timeline=None
    def test_zoom_and_pan(self):
        self.timeline.set_view(4,3000)
        self.assertEqual(self.timeline._range(),(3000,5500))
    def test_mouse_seek(self):
        hits=[];self.timeline.seekRequested.connect(hits.append)
        T.QTest.mouseClick(self.timeline,C.Qt.MouseButton.LeftButton,pos=C.QPoint(350,50))
        self.assertEqual(len(hits),1)
        self.assertGreater(hits[0],5000)
    def test_drag_emits_proposal_not_modifies_cue(self):
        hits=[];self.timeline.boundaryRequested.connect(lambda k,v:hits.append((k,v)))
        start=self.timeline._to_x(2000)
        T.QTest.mousePress(self.timeline,C.Qt.MouseButton.LeftButton,pos=C.QPoint(start,45))
        T.QTest.mouseRelease(self.timeline,C.Qt.MouseButton.LeftButton,pos=C.QPoint(start+18,45))
        self.assertEqual(hits[0][0],'start')
        self.assertEqual(self.timeline.cue['start'],2000)
    def test_stale_out_of_window_markers_do_not_crash(self):
        self.timeline.set_view(16,9000)
        self.timeline.update();self.app.processEvents()
        # set_view offset is a requested viewport start, not an end-alignment command.
        self.assertEqual(self.timeline._range(),(9000,9625))
    def test_rejected_change_does_not_mutate_editor(self):
        class Field:
            def __init__(self,v):self.v=v
            def setText(self,v):self.v=v
        studio=NS(active_row=0,start=Field('00:00:01,000'),end=Field('00:00:04,000'),
                  editor_value=lambda:{'start':1000,'end':4000,'text':'Cümle'})
        dummy=NS(path=Path('video.mkv'),studio=studio,waveform=self.timeline,message=NS(setText=lambda text:None))
        # VideoPanel uses the PanelWidgets message-box adapter, not QtWidgets directly.
        with patch('VideoOnizleme.W.QMessageBox.question',return_value=W.QMessageBox.StandardButton.No):
            VideoPanel._wave_boundary(dummy,'start',1800)
        self.assertEqual(studio.start.v,'00:00:01,000')
    def test_confirmed_change_only_updates_editor_field(self):
        class Field:
            def __init__(self,v):self.v=v
            def setText(self,v):self.v=v
        studio=NS(active_row=0,start=Field('00:00:01,000'),end=Field('00:00:04,000'),
                  editor_value=lambda:{'start':1000,'end':4000,'text':'Cümle'})
        dummy=NS(path=Path('video.mkv'),studio=studio,waveform=self.timeline,message=NS(setText=lambda text:None))
        with patch('VideoOnizleme.W.QMessageBox.question',return_value=W.QMessageBox.StandardButton.Yes):
            VideoPanel._wave_boundary(dummy,'start',1800)
        self.assertEqual(studio.start.v,'00:00:01,800')

if __name__=='__main__':unittest.main()
