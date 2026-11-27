"""Faz 1 adım 6: kaynakları ayrı tutan ortak inceleme kayıtları."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'uygulama'))
from EksikCeviriAnalizi import IncelemeAdayi
from OrtakInceleme import birlestir


class CommonReviewTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(birlestir(), [])

    def test_source_only(self):
        a=IncelemeAdayi(0,'olasi_eksik_ceviri','Kontrol et',(1,),(),1000,2000)
        rows=birlestir([a],[])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0].kaynak_satirlari,(1,))
        self.assertFalse(rows[0].baglantili)

    def test_speech_only(self):
        rows=birlestir([], [{'baslangic_ms':1000,'bitis_ms':2000}])
        self.assertEqual(rows[0].tur,'altyazisiz_konusma_adayi')
        self.assertFalse(rows[0].baglantili)

    def test_nearby_keeps_two_independent_findings(self):
        a=IncelemeAdayi(0,'olasi_eksik_ceviri','SRT boşluğu',(0,),(),1000,2000)
        rows=birlestir([a],[{'baslangic_ms':2200,'bitis_ms':3500}])
        self.assertEqual(len(rows),2)
        self.assertTrue(all(x.baglantili for x in rows))
        self.assertEqual(len({x.kaynak for x in rows}),2)

    def test_distant_findings_unlinked(self):
        a=IncelemeAdayi(0,'eslesme_belirsiz','Belirsiz',(0,),(0,),1000,2000)
        rows=birlestir([a],[{'baslangic_ms':4000,'bitis_ms':5000}])
        self.assertFalse(any(x.baglantili for x in rows))

    def test_chronological_sort(self):
        a=IncelemeAdayi(0,'olasi_eksik_ceviri','SRT',(0,),(),4000,5000)
        rows=birlestir([a],[{'baslangic_ms':1000,'bitis_ms':2000}])
        self.assertEqual(rows[0].baslangic_ms,1000)

    def test_input_does_not_change(self):
        gap={'baslangic_ms':1000,'bitis_ms':3000}
        birlestir([], [gap])
        self.assertEqual(gap,{'baslangic_ms':1000,'bitis_ms':3000})

    def test_invalid_time_rejected(self):
        with self.assertRaises(ValueError):
            birlestir([], [{'baslangic_ms':3,'bitis_ms':3}])

    def test_unknown_kind_rejected(self):
        with self.assertRaises(ValueError):
            birlestir([], [{'baslangic_ms':0,'bitis_ms':2000,'tur':'auto_fix'}])

    def test_invalid_proximity_rejected(self):
        with self.assertRaises(ValueError):
            birlestir(yakinlik_ms=-1)

if __name__=='__main__': unittest.main()
