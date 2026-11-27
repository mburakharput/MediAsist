"""Faz 1 eşleştirme, aktarım önizlemesi ve yönlendirme regresyonu."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from AltyaziKarsilastirma import karsilastir
from KarsilastirmaAktarim import aktarim_onizle
from IncelemeGezinme import kayit_hedefi, video_zamani
from OrtakInceleme import IncelemeKaydi


def cue(s, e, t='a'):
    return {'start':s,'end':e,'text':t}

class PhaseOneCompletion(unittest.TestCase):
    def test_manual_anchor_nonoverlap(self):
        result = karsilastir([cue(1000,2000),cue(4000,5000)],
                             [cue(9000,10000),cue(12000,13000)],
                             manuel_noktalar=[(0,0)])
        self.assertEqual(result[0].kaynak,(0,))
        self.assertEqual(result[0].hedef,(0,))
        self.assertEqual(result[0].durum,'eslesti')
        self.assertEqual(result[0].guven,'orta')
    def test_manual_anchor_multiple(self):
        result = karsilastir([cue(i*2000,i*2000+1000) for i in range(5)],
                             [cue(i*2000+10000,i*2000+11000) for i in range(5)],
                             manuel_noktalar=[(1,1),(3,3)])
        self.assertEqual(sum(r.durum == 'eslesti' for r in result),2)
        self.assertEqual(len(result),8)
    def test_anchor_crossing_rejected(self):
        with self.assertRaises(ValueError):
            karsilastir([cue(0,100),cue(200,300)],
                        [cue(0,100),cue(200,300)],manuel_noktalar=[(0,1),(1,0)])
    def test_anchor_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            karsilastir([cue(0,100),cue(200,300)],
                        [cue(0,100),cue(200,300)],manuel_noktalar=[(0,0),(0,1)])
    def test_anchor_out_of_range(self):
        with self.assertRaises(ValueError):
            karsilastir([cue(0,100)],[cue(0,100)],manuel_noktalar=[(0,4)])
    def test_text_transfer_source_unchanged(self):
        a, b = cue(1000,2000,'Hello'),cue(1100,2100,'Merhaba')
        before=copy.deepcopy((a,b))
        result=aktarim_onizle(a,b,tur='metin')
        self.assertEqual(result, cue(1100,2100,'Hello'))
        self.assertEqual((a,b),before)
    def test_time_transfer_inverse_scale(self):
        result=aktarim_onizle(cue(2400,4800),cue(2500,5000,'TR'),tur='zaman',olcek=.96)
        self.assertEqual(result,cue(2500,5000,'TR'))
    def test_time_transfer_offset(self):
        result=aktarim_onizle(cue(5000,7000),cue(1000,3000,'TR'),tur='zaman',kayma_ms=3000)
        self.assertEqual(result,cue(2000,4000,'TR'))
    def test_negative_transfer_rejected(self):
        with self.assertRaises(ValueError):
            aktarim_onizle(cue(1000,2000),cue(5000,6000),tur='zaman',kayma_ms=3000)
    def test_navigation_match_prefers_target(self):
        row=IncelemeKaydi('olasi_eksik_ceviri','x',1000,2000,'', (3,), (1,))
        self.assertEqual(kayit_hedefi(row,kaynak_sayisi=4,hedef_sayisi=2,aktif_sayisi=0),('hedef',1,1000))
    def test_navigation_missing_target_prefers_source(self):
        row=IncelemeKaydi('olasi_eksik_ceviri','x',1000,2000,'', (3,), ())
        self.assertEqual(kayit_hedefi(row,kaynak_sayisi=4,hedef_sayisi=2,aktif_sayisi=0),('kaynak',3,1000))
    def test_navigation_vad_time(self):
        row=IncelemeKaydi('altyazisiz_konusma_adayi','x',1300,3000,'')
        self.assertEqual(kayit_hedefi(row,kaynak_sayisi=0,hedef_sayisi=0,aktif_sayisi=1),('aktif',None,1300))
        self.assertEqual(video_zamani(row),1300)
    def test_video_seeks_to_real_cue_not_scaled_match(self):
        row=IncelemeKaydi('eslesme_belirsiz','x',5000,7000,'',(0,),(0,))
        self.assertEqual(video_zamani(row,cue(2000,3000)),2000)
    def test_interval_sweep_large(self):
        a=[cue(i*3000, i*3000+1000) for i in range(4000)]
        b=[cue(i*3000+100,i*3000+1100) for i in range(4000)]
        out=karsilastir(a,b)
        self.assertEqual(len(out),4000)
        self.assertTrue(all(r.durum=='eslesti' for r in out))

if __name__=='__main__':unittest.main()
