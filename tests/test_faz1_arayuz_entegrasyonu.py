"""Faz 1 final Qt tests; Windows offscreen, no installed app changes."""
import copy
import os
import sys
import unittest
from qt_test_lifecycle import dispose_widget, dispose_app
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
try:
    from PySide6 import QtWidgets as W
    from AltyaziKarsilastirmaPaneli import KarsilastirmaPaneli
    from OrtakIncelemePaneli import OrtakIncelemePaneli
except ImportError:
    W = None
    KarsilastirmaPaneli = OrtakIncelemePaneli = None
from OrtakInceleme import IncelemeKaydi


class FakePage:
    def __init__(self, path, cues):
        self.path = Path(path)
        self.cues = cues
        self.active_row = 0
        self.history = []
        self.writes = 0
        self.video_panel = None
        self.lines = W.QTableWidget(len(cues),4) if W is not None else None
    def editor_dirty(self): return False
    def snapshot(self): self.history.append(copy.deepcopy(self.cues))
    def render(self): pass
    def autosave(self): self.writes += 1
    def select(self, index): self.active_row = index

@unittest.skipUnless(W is not None,'PySide6 gerekli')
class Phase1QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        existing = W.QApplication.instance()
        cls._owns_app = existing is None
        cls.app = existing or W.QApplication([])

    @classmethod
    def tearDownClass(cls):
        dispose_app(cls)
    def setUp(self):
        self.a = FakePage('source.srt',[dict(start=1000,end=2000,text='Hello')])
        self.b = FakePage('target.srt',[dict(start=1100,end=2100,text='Merhaba')])
        self.panel = KarsilastirmaPaneli(self.a,self.b)
        self.panel.refresh()
    def tearDown(self):
        dispose_widget(self.panel)
        dispose_widget(self.a.lines)
        dispose_widget(self.b.lines)
        self.panel = None
        self.a.lines = None
        self.b.lines = None
    def test_manual_anchor_refresh(self):
        self.panel.manual_source.setValue(1)
        self.panel.manual_target.setValue(1)
        self.panel.add_anchor()
        self.assertEqual(self.panel.manual_anchors,[(0,0)])
        self.assertEqual(self.panel.results[0].guven,'orta')
        self.panel.clear_anchors()
        self.assertEqual(self.panel.manual_anchors,[])
    def test_transfer_rejection_does_not_modify(self):
        before=copy.deepcopy(self.b.cues)
        with patch.object(W.QMessageBox,'question',return_value=W.QMessageBox.StandardButton.No):
            self.panel.transfer('metin')
        self.assertEqual(self.b.cues,before)
        self.assertEqual(self.b.history,[])
    def test_transfer_confirmation_is_memory_only_and_undoable(self):
        before=copy.deepcopy(self.b.cues)
        with patch.object(W.QMessageBox,'question',return_value=W.QMessageBox.StandardButton.Yes):
            self.panel.transfer('metin')
        self.assertEqual(self.b.cues[0]['text'],'Hello')
        self.assertEqual(self.b.history,[before])
        self.assertEqual(self.b.writes,0)
        self.assertEqual(self.a.cues[0]['text'],'Hello')
        self.assertEqual(self.panel.results,[])
    def test_dirty_editor_blocks_transfer(self):
        self.b.editor_dirty=lambda:True
        before=copy.deepcopy(self.b.cues)
        with patch.object(W.QMessageBox,'warning') as warning:
            self.panel.transfer('metin')
        self.assertTrue(warning.called)
        self.assertEqual(self.b.cues,before)
    def test_stale_pair_blocks_transfer(self):
        self.a.cues[0]['text']='Changed'
        with patch.object(W.QMessageBox,'question') as ask:
            self.panel.transfer('metin')
        ask.assert_not_called()
        self.assertEqual(self.b.history,[])
    def test_jump_to_both_rows(self):
        self.panel.jump_to_row()
        self.assertEqual(self.a.lines.currentRow(),0)
        self.assertEqual(self.b.lines.currentRow(),0)
    def test_unified_navigation(self):
        self.b.video_panel = NS(path=Path('video.mkv'),seek=lambda ms:setattr(self,'seek_ms',ms))
        ws=NS(primary=self.a,secondary=self.b,active=self.b,
              compare_panel=None,speech_panel=None)
        panel=OrtakIncelemePaneli(ws)
        try:
            panel.rows=[IncelemeKaydi('kalite_uyarisi','x',900,2100,'warn',(),(0,))]
            panel.table.setRowCount(1)
            panel.table.setItem(0,0,W.QTableWidgetItem('x'))
            panel.table.setCurrentCell(0,0)
            panel.jump_to_row()
            self.assertEqual(self.b.active_row,0)
            panel.jump_to_video()
            self.assertEqual(self.seek_ms,1100)
        finally:
            dispose_widget(panel)

if __name__=='__main__': unittest.main()
