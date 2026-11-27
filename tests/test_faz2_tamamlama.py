"""Faz 2: VAD belirsizliği, yanlış pozitif önlemi, karar ve kaynak güvenliği."""
import os
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
import numpy as np
from KonusmaBoslukAnalizi import adaylari_bul
from EksikCeviriAnalizi import IncelemeAdayi, belirsizlikle_isaretle
from OrtakInceleme import birlestir


class Phase2CompletionTests(unittest.TestCase):
    def test_clear_audio_review_has_only_medium_confidence(self):
        audio=np.zeros(1500,dtype=bool);audio[200:500]=True
        result=adaylari_bul(audio,[])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].guven,'orta')
        self.assertEqual(result[0].riskler,())

    def test_music_like_continuous_audio_low_confidence(self):
        audio=np.ones(4500,dtype=bool)
        result=adaylari_bul(audio,[])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].guven,'dusuk')
        self.assertTrue(any('müzik' in r for r in result[0].riskler))

    def test_fragmented_audio_low_confidence(self):
        audio=np.zeros(2000,dtype=bool)
        audio[200:260]=True;audio[285:345]=True;audio[370:440]=True
        result=adaylari_bul(audio,[],en_fazla_sessizlik_ms=250)
        self.assertEqual(len(result),1)
        self.assertLess(result[0].konusma_orani,.8)
        self.assertEqual(result[0].guven,'dusuk')

    def test_near_subtitles_remain_suppressed(self):
        audio=np.zeros(2000,dtype=bool);audio[100:400]=True
        self.assertEqual(adaylari_bul(audio,[dict(start=1800,end=2300)]),[])

    def test_invalid_long_audio_threshold(self):
        with self.assertRaises(ValueError):
            adaylari_bul(np.zeros(500,dtype=bool),[],uzun_sure_uyarisi_ms=10)

    def test_inference_never_declares_translation_correctness(self):
        audio=np.zeros(2000,dtype=bool);audio[100:400]=True
        result=adaylari_bul(audio,[])[0]
        self.assertEqual(result.tur,'altyazisiz_konusma_adayi')
        self.assertNotEqual(result.guven,'yuksek')

    def test_timing_suspicion_downgrades_missing_translation(self):
        a=IncelemeAdayi(0,'olasi_eksik_ceviri','Eski açıklama',(0,),(),1000,3000)
        rows=belirsizlikle_isaretle([a],zaman_tabani_suphesi=True)
        self.assertEqual(rows[0].tur,'eslesme_belirsiz')
        self.assertEqual(a.tur,'olasi_eksik_ceviri')
        self.assertIn('FPS',rows[0].aciklama)

    def test_constant_offset_downgrades_missing_translation(self):
        a=IncelemeAdayi(0,'olasi_eksik_ceviri','x',(0,),(),1000,3000)
        rows=belirsizlikle_isaretle([a],sabit_kayma_suphesi=True)
        self.assertEqual(rows[0].tur,'eslesme_belirsiz')
        self.assertIn('Sabit kayma',rows[0].aciklama)

    def test_no_suspicion_keeps_missing_translation(self):
        a=IncelemeAdayi(0,'olasi_eksik_ceviri','x',(0,),(),1000,3000)
        self.assertEqual(belirsizlikle_isaretle([a]),[a])

    def test_existing_ambiguous_remains_ambiguous(self):
        a=IncelemeAdayi(0,'eslesme_belirsiz','x',(0,),(0,),1000,3000)
        self.assertEqual(belirsizlikle_isaretle([a],zaman_tabani_suphesi=True),[a])

    def test_review_status_is_only_metadata(self):
        gap={'baslangic_ms':1000,'bitis_ms':3000,'inceleme_durumu':'yok_sayildi',
             'riskler':['Arka plan konuşması olabilir.']}
        rows=birlestir([], [gap])
        self.assertEqual(rows[0].inceleme_durumu,'yok_sayildi')
        self.assertIn('Arka plan',rows[0].aciklama)
        self.assertEqual(gap['inceleme_durumu'],'yok_sayildi')

    def test_bad_suspicion_boolean_rejected(self):
        with self.assertRaises(ValueError):
            belirsizlikle_isaretle([],sabit_kayma_suphesi='yes')


if __name__=='__main__':unittest.main()
