import os,sys,copy,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
from AltyaziCakisma import suggest,open_preview
import ModernArayuz as UI

def cue(start,end,text='Kısa metin'):return dict(start=start,end=end,text=text)
class OverlapTests(unittest.TestCase):
    def test_example_trims_end_and_preserves_text_order_and_input(self):
        cues=[cue(84700,85900),cue(85700,87600)];before=copy.deepcopy(cues)
        after,remaining=suggest(cues)
        self.assertEqual(after[0]['end'],85690);self.assertEqual(after[1],cues[1]);self.assertEqual(cues,before);self.assertEqual(remaining,[])
    def test_delays_second_when_first_would_be_unreadable(self):
        cues=[cue(1000,1800,'a'*20),cue(1700,3200)]
        after,remaining=suggest(cues);self.assertEqual(after[0],cues[0]);self.assertEqual(after[1]['start'],1810);self.assertFalse(remaining)
    def test_both_unreadable_or_nested_simultaneous_and_large_need_manual_review(self):
        cases=[[cue(1000,1800,'a'*20),cue(1700,2300,'b'*20)],
               [cue(1000,4000),cue(1500,3000)],
               [cue(1000,3000),cue(1000,4000)],
               [cue(1000,3000),cue(2000,4000)]]
        for cues in cases:
            with self.subTest(cues=cues):
                after,remaining=suggest(cues);self.assertEqual(after,cues);self.assertTrue(remaining)
    def test_does_not_introduce_new_overlap_or_reorder_unsorted_input(self):
        cues=[cue(3000,5000,'C'),cue(1000,2100,'A'),cue(2000,3100,'B')]
        after,remaining=suggest(cues);self.assertEqual([c['text'] for c in after],['C','A','B']);self.assertFalse(remaining)
        ordered=sorted(after,key=lambda c:c['start'])
        self.assertTrue(all(a['end']+10<=b['start'] for a,b in zip(ordered,ordered[1:])))
    def test_non_overlapping_times_are_unchanged(self):
        cues=[cue(1000,1700),cue(1710,2500)];self.assertEqual(suggest(cues),(cues,[]))

class OverlapUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'overlap.srt'
        self.raw='1\n00:01:24,700 --> 00:01:25,900\nKısa metin\n\n2\n00:01:25,700 --> 00:01:27,600\nKısa metin\n'.encode('utf-8');self.source.write_bytes(self.raw)
        self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater);self.page=self.window.studio;self.page.add_paths([self.source])
    def test_cancel_preview_keeps_source_and_draft(self):
        self.page.text.setPlainText('Taslak')
        with patch.object(UI.W.QDialog,'exec',return_value=UI.W.QDialog.DialogCode.Rejected):self.assertFalse(open_preview(self.page))
        self.assertEqual(self.source.read_bytes(),self.raw);self.assertEqual(self.page.text.toPlainText(),'Taslak')
    def test_apply_and_undo_restores_original_times(self):
        with patch.object(UI.W.QDialog,'exec',return_value=UI.W.QDialog.DialogCode.Accepted):self.assertTrue(open_preview(self.page))
        self.assertEqual(self.page.cues[0]['end'],85690);self.assertNotEqual(self.source.read_bytes(),self.raw)
        self.page.undo();self.assertEqual(self.page.cues[0]['end'],85900);self.assertEqual(self.source.read_bytes(),self.raw)
