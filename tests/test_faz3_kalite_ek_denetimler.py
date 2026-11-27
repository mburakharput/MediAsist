"""Faz 3 supplementary quality checks: read only, no duplicate legacy rules."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from AltyaziKaliteRaporu import kalite_bulgulari
from OrtakInceleme import birlestir

def cue(start, end, text='Kısa deneme metni'):
    return dict(start=start, end=end, text=text)

class Phase3AdditionalQualityTests(unittest.TestCase):
    def test_short_duration(self):
        warnings=kalite_bulgulari([cue(1000, 1499)])
        self.assertIn('Çok kısa gösterim', {w.tur for w in warnings})

    def test_exact_threshold_no_short_warning(self):
        warnings=kalite_bulgulari([cue(1000, 1500)])
        self.assertNotIn('Çok kısa gösterim', {w.tur for w in warnings})

    def test_small_positive_gap(self):
        warnings=kalite_bulgulari([cue(1000, 2000), cue(2040, 3040)])
        gap=[w for w in warnings if w.tur=='Yetersiz boşluk']
        self.assertEqual([w.hedef_satirlari for w in gap], [(1,)])

    def test_gap_threshold_and_overlap_not_gap(self):
        for start in (2080, 1900):
            with self.subTest(start=start):
                warnings=kalite_bulgulari([cue(1000, 2000), cue(start, start+1000)])
                self.assertNotIn('Yetersiz boşluk', {w.tur for w in warnings})

    def test_open_tag(self):
        warnings=kalite_bulgulari([cue(1000, 4000, '<i>Merhaba')])
        self.assertIn('Biçimlendirme etiketi', {w.tur for w in warnings})

    def test_mismatched_nested_tag(self):
        warnings=kalite_bulgulari([cue(1000, 4000, '<i><b>Deneme</i></b>')])
        self.assertIn('Biçimlendirme etiketi', {w.tur for w in warnings})

    def test_balanced_tags(self):
        warnings=kalite_bulgulari([cue(1000, 4000, '<i>Merhaba</i>')])
        self.assertNotIn('Biçimlendirme etiketi', {w.tur for w in warnings})

    def test_unknown_markup_not_assumed_broken(self):
        warnings=kalite_bulgulari([cue(1000, 4000, '<ses>Deneme')])
        self.assertNotIn('Biçimlendirme etiketi', {w.tur for w in warnings})

    def test_unchanged_and_combined(self):
        source=[cue(1000, 1300, '<i>Merhaba'), cue(1330, 3000, 'Normal metin')]
        before=copy.deepcopy(source)
        warnings=kalite_bulgulari(source)
        self.assertEqual(source, before)
        self.assertEqual(len([w for w in warnings if w.tur=='Çok kısa gösterim']), 1)
        combined=birlestir(kalite=warnings)
        self.assertTrue(all(w.tur=='kalite_uyarisi' for w in combined))
        self.assertTrue(all(w.onem in ('Düşük','Orta','Yüksek','Bilgi') for w in combined))

if __name__=='__main__': unittest.main()
