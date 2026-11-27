"""Faz 1 adım 7: mevcut kalite algoritmalarının salt okunur adaptörü."""
import sys, unittest, copy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from AltyaziKaliteRaporu import kalite_bulgulari
from OrtakInceleme import birlestir


def cue(start, end, text='Merhaba'):
    return {'start':start, 'end':end, 'text':text}


class QualityBridgeTests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(kalite_bulgulari([cue(1000,3000)]), [])

    def test_overlap_preserves_both_rows(self):
        rows=kalite_bulgulari([cue(1000,3000),cue(2000,4000,'Nasılsın')])
        overlaps=[r for r in rows if r.tur=='Zaman çakışması']
        self.assertEqual({r.hedef_satirlari for r in overlaps},{(0,),(1,)})
        self.assertTrue(all(r.onem=='Yüksek' for r in overlaps))

    def test_long_and_fast_are_existing_rules(self):
        rows=kalite_bulgulari([cue(1000,1100,'A'*45)])
        self.assertTrue({'Uzun satır','Hızlı okuma','Çok kısa gösterim'}.issubset({r.tur for r in rows}))

    def test_duplicate_warning(self):
        rows=kalite_bulgulari([cue(0,1000,'Tekrar'),cue(1400,2300,'Tekrar')])
        self.assertTrue(any(x.tur=='Tekrarlanan metin' for x in rows))

    def test_readonly(self):
        source=[cue(1000,2500),cue(2000,3000,'Test')]
        before=copy.deepcopy(source)
        kalite_bulgulari(source)
        self.assertEqual(source,before)

    def test_invalid_cue(self):
        with self.assertRaises(ValueError): kalite_bulgulari([cue(-1,1000)])

    def test_combined_record_type(self):
        quality=kalite_bulgulari([cue(1000,1100,'A'*50)])
        combined=birlestir(kalite=quality)
        self.assertEqual(len(combined),3)
        self.assertTrue(all(x.kaynak=='Mevcut kalite denetimi' for x in combined))
        self.assertTrue(all(not x.baglantili for x in combined))

    def test_no_auto_correction(self):
        quality=kalite_bulgulari([cue(1000,3000),cue(2000,4000,'İkinci satır')])
        self.assertTrue(all(not hasattr(x,'uygula') for x in quality))

if __name__=='__main__': unittest.main()
